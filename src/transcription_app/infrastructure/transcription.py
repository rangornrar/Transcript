"""Contrat des moteurs et adaptateurs Whisper locaux."""

from collections.abc import Callable
from dataclasses import replace
import importlib.util
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import warnings
from typing import Protocol
from transcription_app.domain.models import Segment, WordToken
from transcription_app.domain.segments import merge_segments
from transcription_app.infrastructure.quality import AccuracyProfile, profile_for


ALTERNATIVE_MODELS = {
    "parakeet-tdt-0.6b-v3": "nvidia/parakeet-tdt-0.6b-v3",
    "canary-1b-v2": "nvidia/canary-1b-v2",
    "voxtral-mini-3b": "mistralai/Voxtral-Mini-3B-2507",
}


class TranscriptionEngine(Protocol):
    name: str

    def available(self) -> tuple[bool, str]: ...
    def transcribe(
        self,
        source: Path,
        language: str,
        model: str,
        progress: Callable[[float], None],
        cancel: Callable[[], bool],
        profile: AccuracyProfile | None = None,
    ) -> list[Segment]: ...


class WhisperEngine:
    """Moteur local OpenAI Whisper ou Faster-Whisper, selon le choix explicite.

    Les paramètres sont volontairement explicites : beam search, VAD, prompt
    de vocabulaire, timestamps et continuité inter-segments sont réglés par le
    profil qualité plutôt que laissés aux valeurs par défaut du fournisseur.
    """

    name = "Whisper local"

    def __init__(self, engine_kind: str = "auto") -> None:
        self.engine_kind = "openai-whisper" if engine_kind == "whisper" else engine_kind
        self._models: dict[tuple[str, str, str], object] = {}

    def available(self) -> tuple[bool, str]:
        if self.engine_kind in {"auto", "faster-whisper"}:
            try:
                import faster_whisper  # noqa: F401

                return True, f"Faster-Whisper disponible · {self.runtime_device()}"
            except ImportError:
                if self.engine_kind == "faster-whisper":
                    return False, "Faster-Whisper n'est pas installé"
        try:
            import whisper  # noqa: F401

            timestamp_mode = (
                "Triton actif"
                if self._triton_available()
                else "timestamps mots en mode compatible"
            )
            return (
                True,
                f"OpenAI Whisper disponible · {self.runtime_device()} · {timestamp_mode}",
            )
        except ImportError:
            return False, "Installez Faster-Whisper ou l'extra whisper pour activer un moteur local"

    def available_for(self, model: str) -> tuple[bool, str]:
        if model in ALTERNATIVE_MODELS:
            if self.engine_kind not in {"auto", "transformers"}:
                return False, f"Le modèle {model} nécessite le moteur Transformers ou Auto"
            return TransformersEngine(self.engine_kind).available_for(model)
        if self.engine_kind == "transformers":
            return False, "Le moteur Transformers nécessite Parakeet, Canary ou Voxtral"
        return self.available()

    @staticmethod
    def runtime_device() -> str:
        try:
            import torch

            if torch.cuda.is_available():
                return f"CUDA · {torch.cuda.get_device_name(0)}"
        except (ImportError, RuntimeError):
            pass
        return "CPU"

    @staticmethod
    def _triton_available() -> bool:
        """Indique si les kernels optionnels d'alignement mot à mot sont présents."""

        return importlib.util.find_spec("triton") is not None

    def transcribe(
        self,
        source: Path,
        language: str,
        model: str,
        progress: Callable[[float], None],
        cancel: Callable[[], bool],
        profile: AccuracyProfile | None = None,
    ) -> list[Segment]:
        profile = profile or profile_for("Precision")
        if cancel():
            raise InterruptedError("Transcription interrompue avant démarrage")
        duration = self._duration_seconds(source)
        # OpenAI Whisper decoupe deja l'audio en fenetres de 30 secondes dans
        # `transcribe`. Le redecouper ici en blocs de plusieurs minutes force
        # plusieurs lectures/encodages FFmpeg et perd le contexte interne du
        # decodeur, ce qui est particulierement penalisant pour large-v3.
        # Le decoupage externe reste utile pour Faster-Whisper, notamment sur
        # des fichiers tres longs ou des machines a memoire limitee.
        should_chunk = (
            self.engine_kind != "openai-whisper"
            and duration > profile.chunk_seconds + profile.overlap_seconds
            and shutil.which("ffmpeg")
        )
        if should_chunk:
            return self._transcribe_chunked(
                source, language, model, progress, cancel, profile, duration
            )
        return self._transcribe_single(source, language, model, progress, cancel, profile)

    def _transcribe_single(
        self,
        source: Path,
        language: str,
        model: str,
        progress: Callable[[float], None],
        cancel: Callable[[], bool],
        profile: AccuracyProfile,
    ) -> list[Segment]:
        if model in ALTERNATIVE_MODELS:
            if self.engine_kind not in {"auto", "transformers"}:
                raise ValueError(f"Le modèle {model} nécessite le moteur Transformers ou Auto")
            return TransformersEngine(self.engine_kind, self._models).transcribe(
                source, language, model, progress, cancel, profile
            )
        if self.engine_kind in {"auto", "faster-whisper"}:
            try:
                return self._transcribe_faster(source, language, model, progress, cancel, profile)
            except ImportError:
                if self.engine_kind == "faster-whisper":
                    raise
        return self._transcribe_openai(source, language, model, progress, cancel, profile)

    def _transcribe_chunked(
        self,
        source: Path,
        language: str,
        model: str,
        progress: Callable[[float], None],
        cancel: Callable[[], bool],
        profile: AccuracyProfile,
        duration: float,
    ) -> list[Segment]:
        chunk_seconds = max(30.0, float(profile.chunk_seconds))
        overlap = max(0.0, min(float(profile.overlap_seconds), chunk_seconds / 4))
        step = chunk_seconds - overlap
        starts: list[float] = []
        cursor = 0.0
        while cursor < duration:
            starts.append(cursor)
            if cursor + chunk_seconds >= duration:
                break
            cursor += step

        chunks: list[list[Segment]] = []
        previous_tail = ""
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            return self._transcribe_single(source, language, model, progress, cancel, profile)
        with tempfile.TemporaryDirectory(prefix="transcript_chunks_") as directory:
            for index, start in enumerate(starts):
                if cancel():
                    raise InterruptedError("Transcription interrompue entre deux blocs")
                chunk_path = Path(directory) / f"chunk_{index:04d}.wav"
                chunk_duration = min(chunk_seconds, duration - start)
                conversion = subprocess.run(
                    [
                        ffmpeg,
                        "-y",
                        "-v",
                        "error",
                        "-ss",
                        f"{start:.3f}",
                        "-i",
                        str(source),
                        "-t",
                        f"{chunk_duration:.3f}",
                        "-ac",
                        "1",
                        "-ar",
                        "16000",
                        str(chunk_path),
                    ],
                    capture_output=True,
                    check=False,
                )
                if conversion.returncode != 0:
                    return self._transcribe_single(
                        source, language, model, progress, cancel, profile
                    )
                chunk_profile = (
                    replace(
                        profile,
                        context=(
                            f"{profile.context} Continuité précédente : {previous_tail}"
                        ).strip(),
                    )
                    if previous_tail
                    else profile
                )
                chunk = self._transcribe_single(
                    chunk_path,
                    language,
                    model,
                    lambda value, i=index: progress((i + value) / len(starts)),
                    cancel,
                    chunk_profile,
                )
                for segment in chunk:
                    segment.start += start
                    segment.end += start
                    for word in segment.words:
                        word.start += start
                        word.end += start
                chunks.append(chunk)
                previous_tail = " ".join(item.text for item in chunk)[-240:]
        progress(1.0)
        return merge_segments(chunks, overlap=overlap)

    @staticmethod
    def _duration_seconds(source: Path) -> float:
        ffprobe = shutil.which("ffprobe")
        if not ffprobe:
            return 0.0
        result = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(source),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        try:
            return max(0.0, float(result.stdout.strip()))
        except ValueError:
            return 0.0

    def _transcribe_faster(
        self,
        source: Path,
        language: str,
        model: str,
        progress: Callable[[float], None],
        cancel: Callable[[], bool],
        profile: AccuracyProfile,
    ) -> list[Segment]:
        from faster_whisper import WhisperModel
        import torch

        device = "cuda" if torch.cuda.is_available() else "cpu"
        compute_type = "float16" if device == "cuda" else "int8"
        key = ("faster", model, device)
        loaded = self._models.get(key)
        if loaded is None:
            loaded = WhisperModel(model, device=device, compute_type=compute_type)
            self._models[key] = loaded
        options = {
            "language": None if language == "auto" else language,
            "beam_size": profile.beam_size,
            "best_of": profile.best_of,
            "temperature": profile.temperature,
            "vad_filter": profile.vad_filter,
            "word_timestamps": profile.word_timestamps,
            "condition_on_previous_text": profile.condition_on_previous_text,
            "compression_ratio_threshold": 2.2,
            "log_prob_threshold": -1.0,
            "no_speech_threshold": 0.55,
            "repetition_penalty": 1.08,
            "no_repeat_ngram_size": 3,
            "hallucination_silence_threshold": 2.0,
        }
        if profile.prompt:
            options["initial_prompt"] = profile.prompt
        if profile.vocabulary:
            options["hotwords"] = ", ".join(profile.vocabulary)
        segments, info = loaded.transcribe(str(source), **options)
        duration = float(getattr(info, "duration", 0.0) or 0.0)
        output: list[Segment] = []
        for item in segments:
            if cancel():
                raise InterruptedError("Transcription interrompue")
            text = str(getattr(item, "text", "")).strip()
            if not text:
                continue
            words = [
                WordToken(
                    start=float(word.start),
                    end=float(word.end),
                    text=str(word.word),
                    probability=getattr(word, "probability", None),
                )
                for word in (getattr(item, "words", None) or [])
            ]
            confidence, reasons = self._quality_score(
                text=text,
                start=float(item.start),
                end=float(item.end),
                avg_logprob=getattr(item, "avg_logprob", None),
                no_speech_prob=getattr(item, "no_speech_prob", None),
                compression_ratio=getattr(item, "compression_ratio", None),
                words=words,
            )
            output.append(
                Segment(
                    float(item.start),
                    float(item.end),
                    text,
                    confidence=confidence,
                    confidence_reasons=reasons,
                    uncertain=confidence < 0.68 or bool(reasons),
                    words=words,
                )
            )
            if duration:
                progress(min(float(item.end) / duration, 0.98))
        progress(1.0)
        return output


    def _transcribe_openai(
        self,
        source: Path,
        language: str,
        model: str,
        progress: Callable[[float], None],
        cancel: Callable[[], bool],
        profile: AccuracyProfile,
    ) -> list[Segment]:
        import whisper
        import torch

        device = "cuda" if torch.cuda.is_available() else "cpu"
        key = ("openai", model, device)
        loaded = self._models.get(key)
        if loaded is None:
            loaded = whisper.load_model(model, device=device)
            self._models[key] = loaded
        options = {
            "language": None if language == "auto" else language,
            "verbose": None,
            "word_timestamps": profile.word_timestamps,
            "condition_on_previous_text": profile.condition_on_previous_text,
            "temperature": profile.temperature,
            "beam_size": profile.beam_size,
            "fp16": device == "cuda",
            # Rend le décodage robuste aux noms propres et aux passages
            # acoustiquement difficiles. Whisper réessaie seulement si les
            # seuils de confiance/compression le justifient.
            "compression_ratio_threshold": 2.4,
            "logprob_threshold": -1.0,
            "no_speech_threshold": 0.6,
        }
        if profile.prompt:
            options["initial_prompt"] = profile.prompt
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore",
                message="Failed to launch Triton kernels.*",
                category=UserWarning,
            )
            result = loaded.transcribe(str(source), **options)
        raw = result.get("segments", [])
        duration = max((float(s.get("end", 0.0)) for s in raw), default=0.0)
        output: list[Segment] = []
        for item in raw:
            if cancel():
                raise InterruptedError("Transcription interrompue")
            text = str(item.get("text", "")).strip()
            if not text:
                continue
            words = [
                WordToken.from_dict(word)
                for word in item.get("words", [])
                if word.get("start") is not None and word.get("end") is not None
            ]
            confidence, reasons = self._quality_score(
                text=text,
                start=float(item.get("start", 0.0)),
                end=float(item.get("end", 0.0)),
                avg_logprob=item.get("avg_logprob"),
                no_speech_prob=item.get("no_speech_prob"),
                compression_ratio=item.get("compression_ratio"),
                words=words,
            )
            output.append(
                Segment(
                    float(item.get("start", 0.0)),
                    float(item.get("end", 0.0)),
                    text,
                    confidence=confidence,
                    confidence_reasons=reasons,
                    uncertain=confidence < 0.68 or bool(reasons),
                    words=words,
                )
            )
            if duration:
                progress(min(float(item.get("end", 0.0)) / duration, 0.98))
        progress(1.0)
        return output

    @staticmethod
    def _quality_score(
        *,
        text: str,
        start: float,
        end: float,
        avg_logprob: object = None,
        no_speech_prob: object = None,
        compression_ratio: object = None,
        words: list[WordToken] | None = None,
    ) -> tuple[float, list[str]]:
        """Calcule un indicateur explicable, sans le présenter comme une probabilité absolue."""
        score = 1.0
        reasons: list[str] = []
        if avg_logprob is not None:
            logprob = float(avg_logprob)
            score -= max(0.0, min(0.52, (-0.45 - logprob) * 0.42))
            if logprob < -1.0:
                reasons.append("probabilité acoustique faible")
        if no_speech_prob is not None:
            silence = float(no_speech_prob)
            score -= max(0.0, min(0.35, silence * 0.45))
            if silence > 0.55:
                reasons.append("parole détectée avec incertitude")
        if compression_ratio is not None:
            compression = float(compression_ratio)
            if compression > 2.4:
                score -= min(0.24, (compression - 2.4) * 0.12)
                reasons.append("répétition ou hallucination possible")

        probabilities = [
            float(word.probability) for word in (words or []) if word.probability is not None
        ]
        if probabilities:
            word_score = sum(probabilities) / len(probabilities)
            score = 0.55 * score + 0.45 * word_score
            if word_score < 0.62:
                reasons.append("plusieurs mots peu sûrs")

        duration = max(0.1, end - start)
        lexical_words = re.findall(r"\b[\wÀ-ÿ'-]+\b", text)
        rate = len(lexical_words) / duration
        if rate > 5.2:
            score -= 0.18
            reasons.append("débit de mots anormalement élevé")
        normalized = re.sub(r"\W+", " ", text.lower()).strip()
        tokens = normalized.split()
        if len(tokens) >= 8 and len(set(tokens)) <= max(2, len(tokens) // 3):
            score -= 0.22
            reasons.append("répétitions anormales")
        return round(max(0.0, min(1.0, score)), 3), list(dict.fromkeys(reasons))


class TransformersEngine:
    """Adaptateur pour les modèles ASR récents hors famille Whisper."""

    name = "Transformers ASR local"

    def __init__(
        self,
        engine_kind: str = "auto",
        models: dict[tuple[str, str, str], object] | None = None,
    ):
        self.engine_kind = engine_kind
        self._models = models if models is not None else {}

    def available_for(self, model: str) -> tuple[bool, str]:
        try:
            import torch  # noqa: F401
            import transformers  # noqa: F401
        except ImportError:
            return False, "Installez transformers et accelerate pour utiliser ce modèle"
        if model == "canary-1b-v2":
            try:
                import nemo.collections.asr  # noqa: F401
            except ImportError:
                return False, "Canary nécessite nemo_toolkit[asr] (runtime principalement Linux)"
        return True, f"{model} · Transformers · {WhisperEngine.runtime_device()}"

    def transcribe(
        self,
        source: Path,
        language: str,
        model: str,
        progress: Callable[[float], None],
        cancel: Callable[[], bool],
        profile: AccuracyProfile | None = None,
    ) -> list[Segment]:
        profile = profile or profile_for("Precision")
        if cancel():
            raise InterruptedError("Transcription interrompue avant démarrage")
        if model not in ALTERNATIVE_MODELS:
            raise ValueError(f"Modèle Transformers inconnu : {model}")
        text = self._run_model(source, language, model, profile).strip()
        if cancel():
            raise InterruptedError("Transcription interrompue")
        if not text:
            progress(1.0)
            return []
        end = WhisperEngine._duration_seconds(source)
        progress(1.0)
        return [Segment(0.0, max(0.1, end), text, confidence=0.8, uncertain=True)]

    def _run_model(
        self, source: Path, language: str, model: str, profile: AccuracyProfile
    ) -> str:
        if model == "canary-1b-v2":
            import nemo.collections.asr as nemo_asr

            key = (model, "nemo", WhisperEngine.runtime_device())
            loaded = self._models.get(key)
            if loaded is None:
                loaded = nemo_asr.models.ASRModel.from_pretrained(
                    model_name=ALTERNATIVE_MODELS[model]
                )
                self._models[key] = loaded
            result = loaded.transcribe(
                [str(source)],
                source_lang=language if language != "auto" else "fr",
                target_lang=language if language != "auto" else "fr",
            )
            item = result[0]
            return str(getattr(item, "text", item))

        import torch
        from transformers import AutoModelForTDT, AutoProcessor

        device = "cuda" if torch.cuda.is_available() else "cpu"
        key = (model, "transformers", device)
        loaded = self._models.get(key)
        if loaded is None:
            processor = AutoProcessor.from_pretrained(ALTERNATIVE_MODELS[model])
            dtype = torch.float16 if device == "cuda" else torch.float32
            if model == "parakeet-tdt-0.6b-v3":
                asr_model = AutoModelForTDT.from_pretrained(
                    ALTERNATIVE_MODELS[model], torch_dtype=dtype
                ).to(device)
            else:
                from transformers import VoxtralForConditionalGeneration

                asr_model = VoxtralForConditionalGeneration.from_pretrained(
                    ALTERNATIVE_MODELS[model], torch_dtype=dtype
                ).to(device)
            asr_model.eval()
            loaded = (processor, asr_model, device)
            self._models[key] = loaded
        processor, asr_model, device = loaded
        if model == "parakeet-tdt-0.6b-v3":
            audio = processor(str(source), sampling_rate=16000, return_tensors="pt")
            audio = {key: value.to(device) for key, value in audio.items()}
            with torch.inference_mode():
                output = asr_model.generate(**audio, return_timestamps=True)
            sequences = getattr(output, "sequences", output)
            return str(processor.batch_decode(sequences, skip_special_tokens=True)[0])

        conversation = [
            {
                "role": "user",
                "content": [
                    {"type": "audio", "path": str(source)},
                    {
                        "type": "text",
                        "text": (
                            "Transcris fidèlement cet audio en français, sans résumé, "
                            "sans ajouter de contenu."
                        ),
                    },
                ],
            }
        ]
        inputs = processor.apply_chat_template(
            conversation, add_generation_prompt=True, tokenize=True, return_tensors="pt"
        ).to(device)
        with torch.inference_mode():
            output = asr_model.generate(**inputs, max_new_tokens=4096)
        generated = output[:, inputs.input_ids.shape[1] :]
        return str(processor.batch_decode(generated, skip_special_tokens=True)[0])
