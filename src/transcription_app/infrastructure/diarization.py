"""Diarisation locale et alignement mot à mot des tours de parole.

La détection de voix est indépendante de la segmentation Whisper. Les fenêtres
vocales sont d'abord regroupées, puis chaque mot est affecté à la voix qui
occupe le plus sa durée. Cela évite d'imposer une seule voix à un segment
Whisper contenant plusieurs intervenants.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
import re
import shutil
import subprocess
import warnings

from transcription_app.domain.models import Segment, WordToken


@dataclass(frozen=True)
class SpeakerTurn:
    start: float
    end: float
    speaker_id: str
    confidence: float = 0.8
    uncertain: bool = False


class LocalSpeakerDiarizer:
    """Diarisation Resemblyzer avec fenêtres fines et clustering contrôlé."""

    def available(self) -> tuple[bool, str]:
        try:
            import librosa  # noqa: F401
            import resemblyzer  # noqa: F401
            import sklearn  # noqa: F401

            return True, "Diarisation locale avancée disponible"
        except ImportError:
            return False, "Installez librosa, resemblyzer et scikit-learn"

    def assign(
        self,
        source: Path,
        segments: list[Segment],
        speaker_count: str,
        profiles: dict[str, list[float]] | None = None,
        log: Callable[[str], None] | None = None,
        progress: Callable[[float], None] | None = None,
        cancel: Callable[[], bool] | None = None,
    ) -> list[Segment]:
        if not segments:
            return segments
        log = log or (lambda _message: None)
        progress = progress or (lambda _value: None)
        cancel = cancel or (lambda: False)
        if cancel():
            raise InterruptedError("Diarisation interrompue")

        progress(0.04)
        log("Chargement audio pour la détection des tours de parole…")
        waveform, sample_rate = self._load_audio(source)
        progress(0.14)

        log("Calcul des empreintes vocales par fenêtres de 250 ms…")
        embeddings, slices = self._embed_windows(waveform, sample_rate, log, progress, cancel)
        if cancel():
            raise InterruptedError("Diarisation interrompue pendant les empreintes vocales")
        if len(embeddings) == 0:
            log("Aucune empreinte vocale exploitable ; attribution des voix ignorée.")
            return segments
        progress(0.48)

        requested = None if speaker_count == "Auto" else max(1, int(speaker_count))
        labels = self._cluster_embeddings(embeddings, requested)
        labels = self._smooth_labels(labels, slices, sample_rate, embeddings)
        profile_names = self._match_profiles(embeddings, labels, profiles or {})
        turns = self._build_turns(slices, labels, sample_rate, profile_names)
        progress(0.70)

        detected_count = len({turn.speaker_id for turn in turns})
        log(f"{detected_count} voix détectée(s), {len(turns)} tour(s) de parole.")
        if requested and detected_count < requested:
            log(
                f"Attention : {requested} voix demandées mais seulement "
                f"{detected_count} groupes exploitables ont été produits."
            )

        aligned = align_segments_to_speaker_turns(segments, turns)
        if not any(segment.words for segment in segments):
            log(
                "Les timestamps de mots sont absents : les changements de voix "
                "à l'intérieur d'un segment ne peuvent pas être découpés précisément."
            )
        progress(1.0)
        return aligned

    @staticmethod
    def _load_audio(source: Path):
        import numpy as np
        from resemblyzer.audio import normalize_volume

        sample_rate = 16000
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg:
            result = subprocess.run(
                [
                    ffmpeg,
                    "-v",
                    "error",
                    "-i",
                    str(source),
                    "-f",
                    "f32le",
                    "-acodec",
                    "pcm_f32le",
                    "-ac",
                    "1",
                    "-ar",
                    str(sample_rate),
                    "pipe:1",
                ],
                capture_output=True,
                check=False,
            )
            if result.returncode != 0:
                detail = result.stderr.decode("utf-8", errors="replace").strip()
                raise RuntimeError(f"FFmpeg ne peut pas décoder l'audio : {detail}")
            waveform = np.frombuffer(result.stdout, dtype="<f4").copy()
        else:
            import librosa

            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                waveform, sample_rate = librosa.load(str(source), sr=sample_rate, mono=True)
            waveform = np.asarray(waveform, dtype=np.float32)
        if waveform.size == 0:
            raise RuntimeError("Le fichier audio est vide")
        try:
            waveform = normalize_volume(waveform, -30, increase_only=True)
        except ValueError:
            pass
        return waveform, sample_rate

    @staticmethod
    def _embed_windows(
        waveform,
        sample_rate: int,
        log: Callable[[str], None],
        progress: Callable[[float], None],
        cancel: Callable[[], bool],
    ):
        import numpy as np
        from resemblyzer import VoiceEncoder

        # Resemblyzer alloue des tenseurs proportionnels à toute la durée audio.
        # Le CPU est volontairement utilisé pour ne pas entrer en concurrence
        # avec le modèle Whisper qui occupe déjà la VRAM.
        log("Empreintes vocales sur CPU pour préserver la mémoire CUDA.")
        encoder = VoiceEncoder(device="cpu")
        chunk_samples = 300 * sample_rate
        overlap_samples = 2 * sample_rate
        total_samples = len(waveform)
        start = 0
        all_embeddings: list[object] = []
        all_slices: list[slice] = []
        chunk_index = 0

        while start < total_samples:
            if cancel():
                raise InterruptedError("Diarisation interrompue pendant les empreintes vocales")
            end = min(total_samples, start + chunk_samples)
            chunk = waveform[start:end]
            _, chunk_embeddings, chunk_slices = encoder.embed_utterance(
                chunk,
                return_partials=True,
                rate=4.0,
                min_coverage=0.5,
            )
            for embedding, local_slice in zip(chunk_embeddings, chunk_slices):
                global_start = start + int(local_slice.start or 0)
                global_stop = start + int(local_slice.stop or 0)
                center = (global_start + global_stop) / 2
                if chunk_index > 0 and center < start + overlap_samples:
                    continue
                all_embeddings.append(embedding)
                all_slices.append(slice(global_start, global_stop))

            progress(0.14 + 0.34 * (end / max(1, total_samples)))
            if end >= total_samples:
                break
            start = end - overlap_samples
            chunk_index += 1

        embeddings = np.asarray(all_embeddings, dtype=np.float32)
        slices = all_slices

        # Écarte les fenêtres quasi silencieuses afin qu'elles ne deviennent pas
        # de faux intervenants. Un simple seuil RMS global est fragile sur les
        # enregistrements avec bruit de fond ; on mesure donc aussi la proportion
        # de petites trames réellement au-dessus du bruit de fond.
        frame_length = max(1, int(0.025 * sample_rate))
        vad_flags = LocalSpeakerDiarizer._vad_flags(waveform, sample_rate)
        frame_rms = np.asarray(
            [
                float(np.sqrt(np.mean(np.square(waveform[index : index + frame_length]))))
                for index in range(0, max(1, len(waveform) - frame_length + 1), frame_length)
            ],
            dtype=np.float32,
        )
        if len(frame_rms):
            noise_floor = float(np.percentile(frame_rms, 10))
            speech_threshold = max(0.002, noise_floor * 2.2, float(np.percentile(frame_rms, 35)) * 0.55)
        else:
            speech_threshold = 0.002
        rms = []
        voiced_ratios = []
        for window in slices:
            start = int(window.start or 0)
            stop = min(len(waveform), int(window.stop or 0))
            samples = waveform[start:stop]
            rms.append(float(np.sqrt(np.mean(np.square(samples)))) if len(samples) else 0.0)
            if vad_flags is not None:
                first_frame = max(0, int(start / (0.03 * sample_rate)))
                last_frame = min(len(vad_flags), int(np.ceil(stop / (0.03 * sample_rate))))
                voiced_ratios.append(
                    float(np.mean(vad_flags[first_frame:last_frame]))
                    if last_frame > first_frame
                    else 0.0
                )
            elif len(samples) < frame_length:
                voiced_ratios.append(float(rms[-1] >= speech_threshold))
            else:
                local_rms = np.asarray(
                    [
                        np.sqrt(np.mean(np.square(samples[index : index + frame_length])))
                        for index in range(0, len(samples) - frame_length + 1, frame_length)
                    ]
                )
                voiced_ratios.append(float(np.mean(local_rms >= speech_threshold)))
        rms = np.asarray(rms, dtype=np.float32)
        voiced_ratios = np.asarray(voiced_ratios, dtype=np.float32)
        if len(rms):
            threshold = max(0.0015, speech_threshold * 0.75, float(np.percentile(rms, 20)) * 1.35)
            keep = (rms >= threshold) & (voiced_ratios >= 0.35)
            if int(np.sum(keep)) >= 4:
                embeddings = embeddings[keep]
                slices = [window for window, selected in zip(slices, keep) if selected]
        return embeddings, slices

    @staticmethod
    def _vad_flags(waveform, sample_rate: int):
        """Retourne les trames parlées WebRTC, ou None si le module est absent."""
        import numpy as np

        if sample_rate not in {8000, 16000, 32000, 48000}:
            return None
        try:
            import webrtcvad
        except ImportError:
            return None
        frame_samples = int(0.03 * sample_rate)
        if len(waveform) < frame_samples:
            return None
        vad = webrtcvad.Vad(2)
        pcm = np.clip(waveform * 32767.0, -32768, 32767).astype("<i2").tobytes()
        flags = []
        for start in range(0, len(waveform) - frame_samples + 1, frame_samples):
            frame = pcm[start * 2 : (start + frame_samples) * 2]
            flags.append(vad.is_speech(frame, sample_rate))
        return np.asarray(flags, dtype=bool)

    @staticmethod
    def _cluster_embeddings(embeddings, requested_count: int | None):
        import numpy as np
        from sklearn.cluster import AgglomerativeClustering
        from sklearn.metrics import silhouette_score

        count = len(embeddings)
        if count < 2:
            return np.zeros(count, dtype=int)

        normalized = embeddings / np.maximum(
            np.linalg.norm(embeddings, axis=1, keepdims=True), 1e-8
        )
        sample_size = min(3000, count)
        sample_indices = np.linspace(0, count - 1, sample_size, dtype=int)
        sample = normalized[sample_indices]

        def cluster(number: int):
            return AgglomerativeClustering(
                n_clusters=max(1, min(number, sample_size)),
                metric="cosine",
                linkage="average",
            ).fit_predict(sample)

        def expand(sample_labels):
            clusters = sorted(set(int(label) for label in sample_labels))
            centroids = np.asarray(
                [np.mean(sample[sample_labels == label], axis=0) for label in clusters]
            )
            centroids /= np.maximum(np.linalg.norm(centroids, axis=1, keepdims=True), 1e-8)
            return np.argmax(normalized @ centroids.T, axis=1)

        if requested_count is not None:
            return expand(cluster(requested_count))
        if count < 8:
            return np.zeros(count, dtype=int)

        max_speakers = min(10, max(2, sample_size // 5))
        best_labels = np.zeros(count, dtype=int)
        best_score = 0.08
        for number in range(2, max_speakers + 1):
            sample_labels = cluster(number)
            if len(set(sample_labels)) < 2:
                continue
            score = float(
                silhouette_score(
                    sample,
                    sample_labels,
                    metric="cosine",
                    sample_size=min(2000, sample_size),
                    random_state=42,
                )
            )
            # Évite de sur-segmenter pour gagner quelques millièmes de score.
            adjusted_score = score - 0.012 * (number - 2)
            if adjusted_score > best_score:
                best_score = adjusted_score
                best_labels = expand(sample_labels)
        return best_labels

    @staticmethod
    def _smooth_labels(labels, slices, sample_rate: int, embeddings=None):
        import numpy as np

        smoothed = np.asarray(labels, dtype=int).copy()
        if embeddings is None or len(smoothed) < 3:
            return smoothed
        normalized = np.asarray(embeddings, dtype=np.float32)
        normalized /= np.maximum(np.linalg.norm(normalized, axis=1, keepdims=True), 1e-8)
        centroids: dict[int, object] = {}
        for label in set(int(value) for value in smoothed):
            centroid = np.mean(normalized[smoothed == label], axis=0)
            centroid /= max(float(np.linalg.norm(centroid)), 1e-8)
            centroids[label] = centroid

        # Corrige uniquement un îlot A-B-A dont l'empreinte ressemble davantage
        # à A. Une réponse courte réellement différente reste donc conservée.
        index = 1
        while index < len(smoothed) - 1:
            end = index + 1
            while end < len(smoothed) and smoothed[end] == smoothed[index]:
                end += 1
            duration = float(slices[end - 1].stop - slices[index].start) / sample_rate
            previous = int(smoothed[index - 1])
            following = int(smoothed[end]) if end < len(smoothed) else None
            current = int(smoothed[index])
            if duration < 0.65 and previous == following and previous != current:
                embedding = np.mean(normalized[index:end], axis=0)
                own_similarity = float(embedding @ centroids[current])
                neighbor_similarity = float(embedding @ centroids[previous])
                if own_similarity - neighbor_similarity < 0.06:
                    smoothed[index:end] = previous
            index = end
        return smoothed

    @staticmethod
    def _match_profiles(embeddings, labels, profiles: dict[str, list[float]]) -> dict[int, str]:
        """Associe les clusters aux profils connus par similarité cosinus."""
        import numpy as np

        if not profiles:
            return {}
        names, vectors = [], []
        for name, vector in profiles.items():
            values = np.asarray(vector, dtype=np.float32)
            if values.ndim != 1 or values.size != embeddings.shape[1]:
                continue
            values /= max(float(np.linalg.norm(values)), 1e-8)
            names.append(name)
            vectors.append(values)
        if not vectors:
            return {}
        normalized = embeddings / np.maximum(np.linalg.norm(embeddings, axis=1, keepdims=True), 1e-8)
        matches: dict[int, str] = {}
        used: set[str] = set()
        for label in sorted(set(int(value) for value in labels)):
            centroid = np.mean(normalized[np.asarray(labels) == label], axis=0)
            centroid /= max(float(np.linalg.norm(centroid)), 1e-8)
            ranking = np.argsort(np.asarray(vectors) @ centroid)[::-1]
            for index in ranking:
                if names[int(index)] not in used:
                    matches[label] = names[int(index)]
                    used.add(names[int(index)])
                    break
        return matches

    @staticmethod
    def _build_turns(
        slices, labels, sample_rate: int, profile_names: dict[int, str] | None = None
    ) -> list[SpeakerTurn]:
        if not slices:
            return []
        centers = [
            ((float(item.start or 0) + float(item.stop or 0)) / 2.0) / sample_rate
            for item in slices
        ]
        boundaries = [float(slices[0].start or 0) / sample_rate]
        boundaries.extend((left + right) / 2.0 for left, right in zip(centers, centers[1:]))
        boundaries.append(float(slices[-1].stop or 0) / sample_rate)

        raw_turns: list[tuple[float, float, int]] = []
        for index, label in enumerate(labels):
            start, end = boundaries[index], boundaries[index + 1]
            # Ne propage pas l'identité d'une voix à travers une longue pause.
            # La parole suivante sera alors réévaluée avec une couverture réelle.
            if index and (float(slices[index].start) - float(slices[index - 1].stop)) / sample_rate > 0.8:
                if raw_turns:
                    previous = raw_turns[-1]
                    raw_turns[-1] = (previous[0], float(slices[index - 1].stop) / sample_rate, previous[2])
                start = float(slices[index].start) / sample_rate
            if raw_turns and raw_turns[-1][2] == int(label):
                previous = raw_turns[-1]
                raw_turns[-1] = (previous[0], end, previous[2])
            else:
                raw_turns.append((start, end, int(label)))

        duration_by_cluster: dict[int, float] = {}
        for start, end, label in raw_turns:
            duration_by_cluster[label] = duration_by_cluster.get(label, 0.0) + end - start
        ordered = sorted(duration_by_cluster, key=duration_by_cluster.get, reverse=True)
        names = {
            label: (profile_names or {}).get(label, f"SPEAKER_{rank:02d}")
            for rank, label in enumerate(ordered)
        }
        turns: list[SpeakerTurn] = []
        for start, end, label in raw_turns:
            duration = end - start
            uncertain = duration < 0.65
            turns.append(
                SpeakerTurn(
                    start,
                    end,
                    names[label],
                    confidence=0.48 if uncertain else 0.8,
                    uncertain=uncertain,
                )
            )
        return turns


def align_segments_to_speaker_turns(
    segments: Sequence[Segment], turns: Sequence[SpeakerTurn]
) -> list[Segment]:
    """Découpe la transcription aux changements de voix grâce aux mots horodatés."""
    if not turns:
        return list(segments)
    aligned: list[Segment] = []
    for segment in segments:
        if "boucle de répétition inter-segments détectée" in segment.confidence_reasons:
            aligned.append(type(segment).from_dict(segment.to_dict()))
            continue
        if not segment.words:
            speaker_id, speaker_confidence, speaker_uncertain = _speaker_match(
                segment.start, segment.end, turns
            )
            aligned.append(
                Segment(
                    start=segment.start,
                    end=segment.end,
                    text=segment.text,
                    speaker=speaker_id,
                    speaker_id=speaker_id,
                    confidence=segment.confidence,
                    confidence_reasons=list(segment.confidence_reasons),
                    uncertain=segment.uncertain,
                    alternatives=list(segment.alternatives),
                    speaker_confidence=speaker_confidence,
                    speaker_uncertain=speaker_uncertain,
                    source_channel=segment.source_channel,
                    manually_edited=segment.manually_edited,
                )
            )
            continue

        groups: list[tuple[str | None, float, bool, list[WordToken]]] = []
        for word in segment.words:
            speaker_id, speaker_confidence, speaker_uncertain = _speaker_match(
                word.start, word.end, turns
            )
            if groups and groups[-1][0] == speaker_id:
                groups[-1][3].append(word)
                groups[-1] = (
                    speaker_id,
                    min(groups[-1][1], speaker_confidence),
                    groups[-1][2] or speaker_uncertain,
                    groups[-1][3],
                )
            else:
                groups.append((speaker_id, speaker_confidence, speaker_uncertain, [word]))
        for speaker_id, speaker_confidence, speaker_uncertain, words in groups:
            probabilities = [word.probability for word in words if word.probability is not None]
            confidence = (
                sum(probabilities) / len(probabilities) if probabilities else segment.confidence
            )
            aligned.append(
                Segment(
                    start=words[0].start,
                    end=words[-1].end,
                    text=_join_word_tokens(words),
                    speaker=speaker_id,
                    speaker_id=speaker_id,
                    confidence=confidence,
                    confidence_reasons=list(segment.confidence_reasons),
                    uncertain=segment.uncertain,
                    alternatives=list(segment.alternatives),
                    speaker_confidence=speaker_confidence,
                    speaker_uncertain=speaker_uncertain,
                    source_channel=segment.source_channel,
                    words=[WordToken.from_dict(word) for word in words],
                )
            )
    return _merge_adjacent_segments(aligned)


def _speaker_match(
    start: float, end: float, turns: Sequence[SpeakerTurn]
) -> tuple[str | None, float, bool]:
    best_turn: SpeakerTurn | None = None
    best_overlap = -1.0
    midpoint = (start + end) / 2.0
    nearest_distance = float("inf")
    for turn in turns:
        overlap = max(0.0, min(end, turn.end) - max(start, turn.start))
        turn_midpoint = (turn.start + turn.end) / 2.0
        distance = abs(midpoint - turn_midpoint)
        if overlap > best_overlap or (overlap == best_overlap and distance < nearest_distance):
            best_overlap = overlap
            nearest_distance = distance
            best_turn = turn
    if best_turn is None or best_overlap <= 0.0:
        return None, 0.0, True
    coverage = best_overlap / max(0.05, end - start)
    confidence = min(best_turn.confidence, coverage)
    return best_turn.speaker_id, round(confidence, 3), best_turn.uncertain or coverage < 0.55


def _speaker_for_interval(start: float, end: float, turns: Sequence[SpeakerTurn]) -> str | None:
    return _speaker_match(start, end, turns)[0]


def _join_word_tokens(words: Sequence[WordToken]) -> str:
    text = ""
    for word in words:
        token = word.text
        if text and not token.startswith((" ", ".", ",", ";", ":", "!", "?", "’", "'")):
            text += " "
        text += token
    return re.sub(r"\s+([,.;:!?])", r"\1", text).strip()


def _merge_adjacent_segments(segments: Sequence[Segment]) -> list[Segment]:
    merged: list[Segment] = []
    for segment in segments:
        if (
            merged
            and merged[-1].speaker_id == segment.speaker_id
            and segment.start - merged[-1].end <= 0.45
            and segment.end - merged[-1].start <= 30.0
        ):
            previous = merged[-1]
            previous.end = segment.end
            previous.text = _join_text(previous.text, segment.text)
            previous.words.extend(segment.words)
            previous.uncertain = previous.uncertain or segment.uncertain
            previous.speaker_uncertain = previous.speaker_uncertain or segment.speaker_uncertain
            previous.confidence_reasons = list(
                dict.fromkeys(previous.confidence_reasons + segment.confidence_reasons)
            )
            if previous.confidence is not None and segment.confidence is not None:
                previous.confidence = (previous.confidence + segment.confidence) / 2.0
            if previous.speaker_confidence is not None and segment.speaker_confidence is not None:
                previous.speaker_confidence = min(
                    previous.speaker_confidence, segment.speaker_confidence
                )
        else:
            merged.append(segment)
    return merged


def _join_text(left: str, right: str) -> str:
    if not left:
        return right
    if not right:
        return left
    return (
        left.rstrip()
        + (" " if not right.startswith((" ", ".", ",", ";", ":", "!", "?")) else "")
        + right.lstrip()
    )
