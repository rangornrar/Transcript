import datetime
import gc
import json
import os
import queue
import subprocess
import threading
import time
import tkinter as tk
import warnings
from tkinter import filedialog, messagebox
from typing import Any, Callable, Dict, List, Optional, Tuple

LOG_FILE_NAME = "transcript_v9_3.log"

try:
    import customtkinter as ctk
except ImportError:
    print("Error: 'customtkinter' missing. Install with 'pip install customtkinter'")
    import tkinter as ctk

try:
    import torch
except ImportError:
    torch = None

try:
    import numpy as np
except ImportError:
    np = None

HAS_WHISPER = False
WHISPER_IMPORT_ERROR: Optional[str] = None
try:
    import whisper

    HAS_WHISPER = True
except Exception as exc:
    whisper = None
    WHISPER_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"

HAS_FASTER_WHISPER = False
HAS_BATCHED_FASTER = False
try:
    from faster_whisper import BatchedInferencePipeline, WhisperModel

    HAS_FASTER_WHISPER = True
    HAS_BATCHED_FASTER = True
except ImportError:
    BatchedInferencePipeline = None
    try:
        from faster_whisper import WhisperModel

        HAS_FASTER_WHISPER = True
    except ImportError:
        WhisperModel = None

try:
    import ctranslate2
except ImportError:
    ctranslate2 = None

HAS_LOCAL_DIARIZATION = False
try:
    import librosa
    from resemblyzer import VoiceEncoder
    from resemblyzer.audio import normalize_volume
    from sklearn.cluster import AgglomerativeClustering
    from sklearn.metrics import silhouette_score

    HAS_LOCAL_DIARIZATION = True
except ImportError:
    librosa = None
    VoiceEncoder = None
    normalize_volume = None
    AgglomerativeClustering = None
    silhouette_score = None

def format_timestamp(seconds: float, separator: str = ",") -> str:
    td = datetime.timedelta(seconds=max(0.0, seconds))
    total_seconds = int(td.total_seconds())
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    secs = total_seconds % 60
    millis = int(round((seconds - total_seconds) * 1000))
    if millis >= 1000:
        secs += 1
        millis = 0
    if secs >= 60:
        minutes += secs // 60
        secs %= 60
    if minutes >= 60:
        hours += minutes // 60
        minutes %= 60
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{separator}{millis:03d}"


def build_transcript_text(segments: List[Dict[str, Any]]) -> str:
    if not segments:
        return ""
    return "\n".join(seg.get("text", "").strip() for seg in segments if seg.get("text", "").strip())


def _join_segment_texts(texts: List[str]) -> str:
    cleaned = [text.strip() for text in texts if text and text.strip()]
    return " ".join(cleaned).strip()


def build_readable_paragraphs(segments: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not segments:
        return []

    paragraphs: List[Dict[str, Any]] = []
    current_segments: List[Dict[str, Any]] = []
    current_length = 0

    for seg in segments:
        text = str(seg.get("text", "")).strip()
        if not text:
            continue

        if current_segments:
            previous = current_segments[-1]
            gap = float(seg.get("start", 0.0)) - float(previous.get("end", 0.0))
            previous_text = str(previous.get("text", "")).strip()
            speaker_changed = previous.get("speaker") != seg.get("speaker")
            should_split = gap >= 1.2
            should_split = should_split or (current_length >= 280 and previous_text.endswith((".", "!", "?", ":")))
            should_split = should_split or len(current_segments) >= 8
            should_split = should_split or speaker_changed
            if should_split:
                paragraphs.append(
                    {
                        "start": float(current_segments[0].get("start", 0.0)),
                        "end": float(current_segments[-1].get("end", 0.0)),
                        "text": _join_segment_texts([item["text"] for item in current_segments]),
                        "speaker": current_segments[0].get("speaker"),
                    }
                )
                current_segments = []
                current_length = 0

        current_segments.append(seg)
        current_length += len(text) + 1

    if current_segments:
        paragraphs.append(
            {
                "start": float(current_segments[0].get("start", 0.0)),
                "end": float(current_segments[-1].get("end", 0.0)),
                "text": _join_segment_texts([item["text"] for item in current_segments]),
                "speaker": current_segments[0].get("speaker"),
            }
        )

    return paragraphs


def build_text_export(segments: List[Dict[str, Any]], fallback_text: str = "") -> str:
    paragraphs = build_readable_paragraphs(segments)
    if not paragraphs:
        return fallback_text.strip()

    lines: List[str] = []
    for paragraph in paragraphs:
        timestamp = format_timestamp(float(paragraph["start"]), separator=".")
        speaker = paragraph.get("speaker")
        prefix = f"{speaker}: " if speaker else ""
        lines.append(f"[{timestamp}] {prefix}{paragraph['text']}")
    return "\n\n".join(lines).strip()


def build_subtitle_blocks(segments: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not segments:
        return []

    blocks: List[Dict[str, Any]] = []
    current_segments: List[Dict[str, Any]] = []

    for seg in segments:
        text = str(seg.get("text", "")).strip()
        if not text:
            continue

        if current_segments:
            previous = current_segments[-1]
            gap = float(seg.get("start", 0.0)) - float(previous.get("end", 0.0))
            candidate_text = _join_segment_texts([item["text"] for item in current_segments] + [text])
            duration = float(seg.get("end", 0.0)) - float(current_segments[0].get("start", 0.0))
            speaker_changed = previous.get("speaker") != seg.get("speaker")
            should_split = gap >= 0.5 or len(candidate_text) > 84 or duration >= 6.0 or speaker_changed
            if should_split:
                speaker = current_segments[0].get("speaker")
                blocks.append(
                    {
                        "start": float(current_segments[0].get("start", 0.0)),
                        "end": float(current_segments[-1].get("end", 0.0)),
                        "text": _join_segment_texts([item["text"] for item in current_segments]),
                        "speaker": speaker,
                    }
                )
                current_segments = []

        current_segments.append(seg)

    if current_segments:
        speaker = current_segments[0].get("speaker")
        blocks.append(
            {
                "start": float(current_segments[0].get("start", 0.0)),
                "end": float(current_segments[-1].get("end", 0.0)),
                "text": _join_segment_texts([item["text"] for item in current_segments]),
                "speaker": speaker,
            }
        )

    return blocks


def build_speaker_log_entries(segments: List[Dict[str, Any]], max_excerpt_length: int = 90) -> List[str]:
    paragraphs = build_readable_paragraphs(segments)
    entries: List[str] = []
    for paragraph in paragraphs:
        speaker = paragraph.get("speaker")
        if not speaker:
            continue
        timestamp = format_timestamp(float(paragraph["start"]), separator=".")
        excerpt = str(paragraph.get("text", "")).strip().replace("\n", " ")
        if len(excerpt) > max_excerpt_length:
            excerpt = excerpt[: max_excerpt_length - 1].rstrip() + "…"
        entries.append(f"[{timestamp}] {speaker}: {excerpt}")
    return entries


class ConfigManager:
    FILE_NAME = "settings_v9_3.json"

    DEFAULT_CONFIG = {
        "engine": "Faster-Whisper (Local)" if HAS_FASTER_WHISPER else "OpenAI Whisper (Local)",
        "model_size": "turbo" if HAS_FASTER_WHISPER else "large-v3",
        "preset": "Rapide" if HAS_FASTER_WHISPER else "Precision",
        "language": "auto",
        "export_format": "TXT (Texte brut)",
        "resume_enabled": True,
        "use_diarization": False,
        "speaker_count": "Auto",
    }

    @staticmethod
    def load() -> Dict[str, Any]:
        if os.path.exists(ConfigManager.FILE_NAME):
            try:
                with open(ConfigManager.FILE_NAME, "r", encoding="utf-8") as file_obj:
                    return {**ConfigManager.DEFAULT_CONFIG, **json.load(file_obj)}
            except Exception:
                pass
        return dict(ConfigManager.DEFAULT_CONFIG)

    @staticmethod
    def save(config: Dict[str, Any]) -> None:
        with open(ConfigManager.FILE_NAME, "w", encoding="utf-8") as file_obj:
            json.dump(config, file_obj, indent=4, ensure_ascii=False)


class TranscriptionEngine:
    ENGINE_FASTER = "Faster-Whisper (Local)"
    ENGINE_OPENAI_LOCAL = "OpenAI Whisper (Local)"

    EXPORT_TXT = "TXT (Texte brut)"
    EXPORT_SRT = "SRT (Sous-titres)"
    EXPORT_JSON = "JSON (Complet)"

    FASTER_MODELS = ["turbo", "distil-large-v3", "large-v3", "medium", "small", "base"]
    OPENAI_LOCAL_MODELS = ["turbo", "large-v3", "medium", "small", "base"]

    def __init__(self) -> None:
        self.current_engine_type: Optional[str] = None
        self.current_model_name: Optional[str] = None
        self.model_instance: Any = None
        self.batch_instance: Any = None
        self.diarization_encoders: Dict[str, Any] = {}
        self.faster_device = self.detect_faster_device()
        self.openai_whisper_device = self.detect_openai_whisper_device()
        self.cuda_device_name = self.detect_cuda_device_name()
        self.device = self.faster_device

    @staticmethod
    def get_available_engines() -> List[str]:
        engines: List[str] = []
        if HAS_FASTER_WHISPER:
            engines.append(TranscriptionEngine.ENGINE_FASTER)
        if HAS_WHISPER:
            engines.append(TranscriptionEngine.ENGINE_OPENAI_LOCAL)
        return engines

    @staticmethod
    def get_models_for_engine(engine_type: str) -> List[str]:
        if engine_type == TranscriptionEngine.ENGINE_FASTER:
            return list(TranscriptionEngine.FASTER_MODELS)
        if engine_type == TranscriptionEngine.ENGINE_OPENAI_LOCAL:
            return list(TranscriptionEngine.OPENAI_LOCAL_MODELS)
        return []

    @staticmethod
    def get_export_formats_for(engine_type: str, model_name: str) -> List[str]:
        return [TranscriptionEngine.EXPORT_TXT, TranscriptionEngine.EXPORT_SRT, TranscriptionEngine.EXPORT_JSON]

    @staticmethod
    def detect_faster_device() -> str:
        if ctranslate2 is not None:
            try:
                if ctranslate2.get_cuda_device_count() > 0:
                    return "cuda"
            except Exception:
                pass
        return "cpu"

    @staticmethod
    def detect_openai_whisper_device() -> str:
        return "cuda" if (torch and torch.cuda.is_available()) else "cpu"

    @staticmethod
    def detect_cuda_device_name() -> Optional[str]:
        if torch and torch.cuda.is_available():
            try:
                return str(torch.cuda.get_device_name(0)).strip()
            except Exception:
                pass

        try:
            result = subprocess.run(
                ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if result.returncode == 0:
                lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
                if lines:
                    return lines[0]
        except Exception:
            pass

        return None

    def get_runtime_device_for_engine(self, engine_type: str) -> str:
        if engine_type == self.ENGINE_FASTER:
            return self.faster_device
        if engine_type == self.ENGINE_OPENAI_LOCAL:
            return self.openai_whisper_device
        return "cpu"

    def get_runtime_device_label_for_engine(self, engine_type: str) -> str:
        runtime_device = self.get_runtime_device_for_engine(engine_type)
        if runtime_device == "cuda":
            if self.cuda_device_name:
                return f"CUDA - {self.cuda_device_name}"
            return "CUDA"
        return "CPU"

    def describe_runtime_capabilities(self) -> str:
        return (
            f"Faster-Whisper={self.get_runtime_device_label_for_engine(self.ENGINE_FASTER)}, "
            f"OpenAI-Whisper={self.get_runtime_device_label_for_engine(self.ENGINE_OPENAI_LOCAL)}"
        )

    @staticmethod
    def clear_torch_cuda_memory() -> None:
        if torch and torch.cuda.is_available():
            gc.collect()
            try:
                torch.cuda.empty_cache()
            except Exception:
                pass

    @staticmethod
    def is_cuda_oom_error(error: BaseException) -> bool:
        return "cuda out of memory" in str(error).lower()

    def get_preferred_diarization_device(self) -> str:
        if self.current_engine_type == self.ENGINE_OPENAI_LOCAL and self.openai_whisper_device == "cuda":
            return "cpu"
        return self.faster_device

    @staticmethod
    def _run_with_heartbeat(
        label: str,
        func: Callable[[], Any],
        callback_log: Callable[[str], None],
        heartbeat_seconds: float = 10.0,
    ) -> Any:
        result_box: Dict[str, Any] = {}
        error_box: Dict[str, BaseException] = {}
        done = threading.Event()
        start_time = time.time()

        callback_log(f"{label}...")

        def runner() -> None:
            try:
                result_box["value"] = func()
            except BaseException as exc:
                error_box["error"] = exc
            finally:
                done.set()

        threading.Thread(target=runner, daemon=True).start()

        while not done.wait(timeout=heartbeat_seconds):
            elapsed = time.time() - start_time
            callback_log(f"{label} toujours en cours... {elapsed:.0f}s")

        elapsed = time.time() - start_time
        if "error" in error_box:
            raise error_box["error"]

        callback_log(f"{label} termine en {elapsed:.1f}s.")
        return result_box.get("value")

    def load_diarizer(self, callback_log: Callable[[str], None], device: str) -> Any:
        if not HAS_LOCAL_DIARIZATION or VoiceEncoder is None:
            raise RuntimeError(
                "La diarisation locale n'est pas disponible. Installez 'resemblyzer', 'librosa' et 'scikit-learn'."
            )

        if device in self.diarization_encoders:
            return self.diarization_encoders[device]

        if device == "cuda":
            self.clear_torch_cuda_memory()

        diarization_encoder = self._run_with_heartbeat(
            "Chargement du modele local d'interlocuteurs",
            lambda: VoiceEncoder(device=device, verbose=False),
            callback_log,
        )
        self.diarization_encoders[device] = diarization_encoder
        callback_log(f"Diarisation locale prete sur {device.upper()}.")
        return diarization_encoder

    def load_model(self, engine_type: str, model_name: str, callback_log: Callable[[str], None]) -> None:
        if (
            self.model_instance is not None
            and self.current_engine_type == engine_type
            and self.current_model_name == model_name
        ):
            return

        callback_log(f"Chargement du modele: {model_name} ({engine_type})...")
        callback_log(f"Capacites runtime: {self.describe_runtime_capabilities()}")

        self.model_instance = None
        self.batch_instance = None
        selected_device = self.get_runtime_device_for_engine(engine_type)
        self.device = selected_device

        if selected_device == "cuda" and torch and torch.cuda.is_available():
            torch.cuda.empty_cache()

        if engine_type == self.ENGINE_FASTER:
            compute_type = "float16" if selected_device == "cuda" else "int8"
            self.model_instance = self._run_with_heartbeat(
                f"Initialisation Faster-Whisper {model_name}",
                lambda: WhisperModel(model_name, device=selected_device, compute_type=compute_type),
                callback_log,
            )
            if HAS_BATCHED_FASTER and BatchedInferencePipeline is not None:
                self.batch_instance = BatchedInferencePipeline(model=self.model_instance)
            callback_log(f"Faster-Whisper pret sur {selected_device.upper()} ({compute_type}).")
        elif engine_type == self.ENGINE_OPENAI_LOCAL:
            self.model_instance = self._run_with_heartbeat(
                f"Chargement OpenAI Whisper {model_name}",
                lambda: whisper.load_model(model_name, device=selected_device),
                callback_log,
            )
            callback_log(f"OpenAI Whisper local pret sur {selected_device.upper()}.")
        else:
            raise ValueError(f"Moteur inconnu: {engine_type}")

        self.current_engine_type = engine_type
        self.current_model_name = model_name

    def transcribe(
        self,
        filepath: str,
        language: str,
        callback_log: Callable[[str], None],
        callback_progress: Optional[Callable[[float, str], None]] = None,
        cancel_requested: Optional[Callable[[], bool]] = None,
    ) -> Dict[str, Any]:
        callback_log(f"Analyse de: {os.path.basename(filepath)}")

        if self.current_engine_type == self.ENGINE_FASTER:
            return self._transcribe_faster(filepath, language, callback_log, callback_progress, cancel_requested)
        if self.current_engine_type == self.ENGINE_OPENAI_LOCAL:
            return self._transcribe_openai_local(filepath, language, callback_log, callback_progress, cancel_requested)

        raise RuntimeError("Aucun moteur de transcription n'est charge.")

    def _transcribe_faster(
        self,
        filepath: str,
        language: str,
        callback_log: Callable[[str], None],
        callback_progress: Optional[Callable[[float, str], None]] = None,
        cancel_requested: Optional[Callable[[], bool]] = None,
    ) -> Dict[str, Any]:
        language_arg = None if language == "auto" else language
        options: Dict[str, Any] = {
            "language": language_arg,
            "beam_size": 5,
            "vad_filter": True,
        }

        if self.current_model_name == "distil-large-v3":
            options["condition_on_previous_text"] = False

        callback_log("Demarrage inference Faster-Whisper.")
        if self.batch_instance is not None:
            options["batch_size"] = 16 if self.device == "cuda" else 4
            segments, info = self.batch_instance.transcribe(filepath, **options)
        else:
            options["vad_filter"] = True
            segments, info = self.model_instance.transcribe(filepath, **options)

        probability = getattr(info, "language_probability", 0.0)
        detected_language = getattr(info, "language", None)
        if detected_language and probability > 0.5:
            callback_log(f"Langue detectee: {detected_language.upper()} ({probability:.0%})")

        total_duration = float(getattr(info, "duration", 0.0) or 0.0)
        if callback_progress:
            callback_progress(0.02, "Demarrage de la transcription...")

        normalized_segments: List[Dict[str, Any]] = []
        for seg in segments:
            if cancel_requested and cancel_requested():
                raise InterruptedError("Transcription interrompue par l'utilisateur.")
            text = (seg.text or "").strip()
            if not text:
                continue
            normalized_segments.append(
                {
                    "start": float(seg.start),
                    "end": float(seg.end),
                    "text": text,
                    "speaker": None,
                }
            )
            if callback_progress and total_duration > 0:
                percent = min(float(seg.end) / total_duration, 0.98)
                callback_progress(percent, f"Transcription {int(percent * 100)}%")

        callback_log(f"Segments de transcription obtenus: {len(normalized_segments)}")
        if not normalized_segments:
            callback_log("Aucun segment vocal retourne par Faster-Whisper.")
        if callback_progress:
            callback_progress(1.0, "Transcription terminee")
        return {
            "engine": self.current_engine_type,
            "model": self.current_model_name,
            "text": build_transcript_text(normalized_segments),
            "segments": normalized_segments,
            "has_timestamps": True,
            "raw": None,
        }

    def _transcribe_openai_local(
        self,
        filepath: str,
        language: str,
        callback_log: Callable[[str], None],
        callback_progress: Optional[Callable[[float, str], None]] = None,
        cancel_requested: Optional[Callable[[], bool]] = None,
    ) -> Dict[str, Any]:
        if cancel_requested and cancel_requested():
            raise InterruptedError("Transcription interrompue avant demarrage.")

        language_arg = None if language == "auto" else language
        if callback_progress:
            callback_progress(0.02, "Traitement du fichier...")
        result = self._run_with_heartbeat(
            "Inference OpenAI Whisper locale",
            lambda: self.model_instance.transcribe(filepath, language=language_arg, fp16=(self.device == "cuda")),
            callback_log,
        )
        if cancel_requested and cancel_requested():
            raise InterruptedError("Transcription interrompue apres le fichier en cours.")

        detected_language = result.get("language")
        if detected_language:
            callback_log(f"Langue detectee: {str(detected_language).upper()}")

        normalized_segments: List[Dict[str, Any]] = []
        for seg in result.get("segments", []):
            text = str(seg.get("text", "")).strip()
            if not text:
                continue
            normalized_segments.append(
                {
                    "start": float(seg.get("start", 0.0)),
                    "end": float(seg.get("end", 0.0)),
                    "text": text,
                    "speaker": None,
                }
            )

        if callback_progress:
            callback_progress(1.0, "Transcription terminee")
        return {
            "engine": self.current_engine_type,
            "model": self.current_model_name,
            "text": str(result.get("text", "")).strip() or build_transcript_text(normalized_segments),
            "segments": normalized_segments,
            "has_timestamps": True,
            "raw": result,
        }

    def export_file(self, result: Dict[str, Any], filepath: str, format_type: str) -> None:
        base_path = os.path.splitext(filepath)[0]
        segments = result.get("segments", []) or []

        if self.EXPORT_TXT in format_type:
            with open(f"{base_path}.txt", "w", encoding="utf-8") as file_obj:
                text_output = build_text_export(segments, fallback_text=str(result.get("text", "")))
                if text_output:
                    file_obj.write(f"{text_output}\n")

        elif self.EXPORT_SRT in format_type:
            if not segments or not result.get("has_timestamps"):
                raise ValueError("Le format SRT requiert des segments horodates.")

            with open(f"{base_path}.srt", "w", encoding="utf-8") as file_obj:
                blocks = build_subtitle_blocks(segments)
                for index, seg in enumerate(blocks, start=1):
                    start = format_timestamp(float(seg["start"]), separator=",")
                    end = format_timestamp(float(seg["end"]), separator=",")
                    speaker = seg.get("speaker")
                    prefix = f"{speaker}: " if speaker else ""
                    text = str(seg["text"]).strip()
                    file_obj.write(f"{index}\n{start} --> {end}\n{prefix}{text}\n\n")

        elif self.EXPORT_JSON in format_type:
            export_payload = {
                "engine": result.get("engine"),
                "model": result.get("model"),
                "text": result.get("text"),
                "segments": segments,
                "has_timestamps": result.get("has_timestamps", False),
            }
            if result.get("raw") is not None:
                export_payload["provider_raw"] = result["raw"]

            with open(f"{base_path}.json", "w", encoding="utf-8") as file_obj:
                json.dump(export_payload, file_obj, indent=4, ensure_ascii=False)

    def diarize_segments(
        self,
        filepath: str,
        segments: List[Dict[str, Any]],
        speaker_count: str,
        callback_log: Callable[[str], None],
        callback_progress: Optional[Callable[[float, str], None]] = None,
        cancel_requested: Optional[Callable[[], bool]] = None,
    ) -> List[Dict[str, Any]]:
        preferred_device = self.get_preferred_diarization_device()
        if preferred_device == "cpu" and self.current_engine_type == self.ENGINE_OPENAI_LOCAL and self.openai_whisper_device == "cuda":
            callback_log("Diarisation forcee sur CPU pour eviter la saturation GPU avec OpenAI Whisper.")

        try:
            return self._diarize_segments_on_device(
                filepath,
                segments,
                speaker_count,
                callback_log,
                preferred_device,
                callback_progress,
                cancel_requested,
            )
        except RuntimeError as exc:
            if preferred_device == "cuda" and self.is_cuda_oom_error(exc):
                callback_log("Memoire GPU insuffisante pour la diarisation. Nouvelle tentative sur CPU...")
                self.clear_torch_cuda_memory()
                return self._diarize_segments_on_device(
                    filepath,
                    segments,
                    speaker_count,
                    callback_log,
                    "cpu",
                    callback_progress,
                    cancel_requested,
                )
            raise

    def _diarize_segments_on_device(
        self,
        filepath: str,
        segments: List[Dict[str, Any]],
        speaker_count: str,
        callback_log: Callable[[str], None],
        diarization_device: str,
        callback_progress: Optional[Callable[[float, str], None]] = None,
        cancel_requested: Optional[Callable[[], bool]] = None,
    ) -> List[Dict[str, Any]]:
        if not segments:
            return segments

        diarization_encoder = self.load_diarizer(callback_log, diarization_device)
        if callback_progress:
            callback_progress(0.05, f"Chargement audio diarisation ({diarization_device.upper()})...")
        if cancel_requested and cancel_requested():
            raise InterruptedError("Diarisation interrompue avant demarrage.")

        def load_audio() -> Any:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                return librosa.load(filepath, sr=16000, mono=True)

        wav, sample_rate = self._run_with_heartbeat(
            "Lecture audio pour diarisation",
            load_audio,
            callback_log,
        )
        wav = np.asarray(wav, dtype=np.float32)
        if wav.size == 0:
            callback_log("Aucun audio exploitable pour la diarisation.")
            return segments

        try:
            wav = normalize_volume(wav, -30, increase_only=True)
        except Exception:
            pass

        if callback_progress:
            callback_progress(0.15, f"Calcul des embeddings interlocuteurs ({diarization_device.upper()})...")

        _, partial_embeds, wav_slices = self._run_with_heartbeat(
            "Calcul des embeddings interlocuteurs",
            lambda: diarization_encoder.embed_utterance(
                wav,
                return_partials=True,
                rate=2.0,
                min_coverage=0.6,
            ),
            callback_log,
        )

        partial_embeds = np.asarray(partial_embeds)
        if len(partial_embeds) == 0:
            callback_log("Aucun embedding interlocuteur n'a ete produit.")
            return segments

        if cancel_requested and cancel_requested():
            raise InterruptedError("Diarisation interrompue pendant les embeddings.")

        if callback_progress:
            callback_progress(0.45, "Clustering des interlocuteurs...")

        cluster_labels = self._run_with_heartbeat(
            "Clustering des interlocuteurs",
            lambda: self._cluster_speaker_embeddings(partial_embeds, speaker_count),
            callback_log,
        )
        cluster_labels = self._smooth_cluster_labels(cluster_labels)
        speaker_windows = self._build_speaker_windows(wav_slices, cluster_labels, sample_rate)
        callback_log(f"Fenetres interlocuteurs calculees: {len(speaker_windows)}")

        if callback_progress:
            callback_progress(0.7, "Assignation des interlocuteurs au texte...")

        labeled_segments = self._assign_speakers_to_segments(segments, speaker_windows, cancel_requested, callback_progress)
        callback_log(f"Interlocuteurs detectes: {len({seg.get('speaker') for seg in labeled_segments if seg.get('speaker')})}")
        for entry in build_speaker_log_entries(labeled_segments):
            callback_log(entry)
        return labeled_segments

    def _cluster_speaker_embeddings(self, partial_embeds: Any, speaker_count: str) -> Any:
        if len(partial_embeds) <= 1:
            return np.zeros(len(partial_embeds), dtype=int)

        if speaker_count != "Auto":
            requested_clusters = max(1, min(int(speaker_count), len(partial_embeds)))
            clustering = AgglomerativeClustering(
                n_clusters=requested_clusters,
                metric="cosine",
                linkage="average",
            )
            return clustering.fit_predict(partial_embeds)

        if len(partial_embeds) < 4 or silhouette_score is None:
            return np.zeros(len(partial_embeds), dtype=int)

        best_score = -1.0
        best_labels = np.zeros(len(partial_embeds), dtype=int)
        max_clusters = min(6, len(partial_embeds))

        for cluster_count in range(2, max_clusters + 1):
            labels = AgglomerativeClustering(
                n_clusters=cluster_count,
                metric="cosine",
                linkage="average",
            ).fit_predict(partial_embeds)

            unique_labels = set(labels.tolist())
            if len(unique_labels) < 2:
                continue

            try:
                score = float(silhouette_score(partial_embeds, labels, metric="cosine"))
            except Exception:
                continue

            if score > best_score:
                best_score = score
                best_labels = labels

        if best_score < 0.12:
            return np.zeros(len(partial_embeds), dtype=int)
        return best_labels

    @staticmethod
    def _smooth_cluster_labels(cluster_labels: Any) -> Any:
        labels = np.asarray(cluster_labels, dtype=int).copy()
        if len(labels) < 3:
            return labels

        for _ in range(2):
            smoothed = labels.copy()
            for index in range(1, len(labels) - 1):
                if labels[index - 1] == labels[index + 1] and labels[index] != labels[index - 1]:
                    smoothed[index] = labels[index - 1]
            labels = smoothed
        return labels

    @staticmethod
    def _build_speaker_windows(wav_slices: List[slice], cluster_labels: Any, sample_rate: int) -> List[Dict[str, Any]]:
        windows: List[Dict[str, Any]] = []
        for wav_slice, cluster_label in zip(wav_slices, cluster_labels):
            windows.append(
                {
                    "start": float(wav_slice.start or 0) / sample_rate,
                    "end": float(wav_slice.stop or 0) / sample_rate,
                    "cluster": int(cluster_label),
                }
            )
        return windows

    def _assign_speakers_to_segments(
        self,
        segments: List[Dict[str, Any]],
        speaker_windows: List[Dict[str, Any]],
        cancel_requested: Optional[Callable[[], bool]] = None,
        callback_progress: Optional[Callable[[float, str], None]] = None,
    ) -> List[Dict[str, Any]]:
        assigned_segments: List[Dict[str, Any]] = []
        duration_by_cluster: Dict[int, float] = {}

        for index, seg in enumerate(segments):
            if cancel_requested and cancel_requested():
                raise InterruptedError("Diarisation interrompue pendant l'assignation.")

            cluster = self._pick_cluster_for_segment(seg, speaker_windows)
            copied = dict(seg)
            copied["speaker_cluster"] = cluster
            assigned_segments.append(copied)
            duration = max(0.0, float(copied.get("end", 0.0)) - float(copied.get("start", 0.0)))
            duration_by_cluster[cluster] = duration_by_cluster.get(cluster, 0.0) + duration

            if callback_progress:
                local_progress = 0.7 + ((index + 1) / max(1, len(segments))) * 0.25
                callback_progress(local_progress, "Assignation des interlocuteurs...")

        ordered_clusters = [cluster for cluster, _ in sorted(duration_by_cluster.items(), key=lambda item: item[1], reverse=True)]
        cluster_to_name = {cluster: f"Interlocuteur {rank + 1}" for rank, cluster in enumerate(ordered_clusters)}

        for seg in assigned_segments:
            seg["speaker"] = cluster_to_name.get(seg["speaker_cluster"], "Interlocuteur ?")
            seg.pop("speaker_cluster", None)

        if callback_progress:
            callback_progress(1.0, "Diarisation terminee")
        return assigned_segments

    @staticmethod
    def _pick_cluster_for_segment(segment: Dict[str, Any], speaker_windows: List[Dict[str, Any]]) -> int:
        start = float(segment.get("start", 0.0))
        end = float(segment.get("end", start))
        midpoint = (start + end) / 2.0

        overlap_by_cluster: Dict[int, float] = {}
        for window in speaker_windows:
            overlap_start = max(start, float(window["start"]))
            overlap_end = min(end, float(window["end"]))
            overlap = overlap_end - overlap_start
            if overlap > 0:
                cluster = int(window["cluster"])
                overlap_by_cluster[cluster] = overlap_by_cluster.get(cluster, 0.0) + overlap

        if overlap_by_cluster:
            return max(overlap_by_cluster, key=overlap_by_cluster.get)

        nearest_window = min(
            speaker_windows,
            key=lambda window: abs((((float(window["start"]) + float(window["end"])) / 2.0)) - midpoint),
        )
        return int(nearest_window["cluster"])


class ModernApp(ctk.CTk):
    PRESET_FAST = "Rapide"
    PRESET_BALANCED = "Equilibre"
    PRESET_ACCURACY = "Precision"
    PRESET_MANUAL = "Manuel"

    def __init__(self) -> None:
        super().__init__()

        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")

        self.title("Whisper Pro Transcriber v9.3")
        self.geometry("980x760")

        self.backend = TranscriptionEngine()
        self.config_data = ConfigManager.load()
        self.files_to_process: List[str] = []
        self.is_syncing_controls = False
        self.ui_queue: "queue.Queue[Tuple[str, Dict[str, Any]]]" = queue.Queue()
        self.cancel_requested = threading.Event()
        self.worker_thread: Optional[threading.Thread] = None
        self.var_resume = tk.BooleanVar(value=bool(self.config_data.get("resume_enabled", True)))
        self.var_diarization = tk.BooleanVar(
            value=bool(self.config_data.get("use_diarization", False)) and HAS_LOCAL_DIARIZATION
        )
        self.log_file_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), LOG_FILE_NAME)

        self.setup_ui()
        self.initialize_state()
        self.after(100, self.process_ui_events)
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.write_log_line("=== Nouvelle session v9.3 ===")
        self.write_log_line(f"Fichier de log: {self.log_file_path}")
        self.log(f"Capacites runtime: {self.backend.describe_runtime_capabilities()}")
        if self.backend.cuda_device_name:
            self.log(f"GPU detecte: {self.backend.cuda_device_name}")
        if not HAS_WHISPER:
            reason = WHISPER_IMPORT_ERROR or "raison inconnue"
            self.log(f"OpenAI Whisper indisponible dans cette session: {reason}")

    def setup_ui(self) -> None:
        self.frame_config = ctk.CTkFrame(self)
        self.frame_config.pack(fill="x", padx=15, pady=15)

        ctk.CTkLabel(self.frame_config, text="Preset:", font=("Roboto", 12, "bold")).grid(row=0, column=0, padx=10, pady=10)
        self.cb_preset = ctk.CTkComboBox(
            self.frame_config,
            width=150,
            values=self.get_preset_values(),
            command=self.on_preset_change,
        )
        self.cb_preset.set(self.config_data.get("preset", self.PRESET_FAST))
        self.cb_preset.grid(row=0, column=1, padx=10, pady=10)

        ctk.CTkLabel(self.frame_config, text="Moteur IA:", font=("Roboto", 12, "bold")).grid(row=0, column=2, padx=10, pady=10)
        self.cb_engine = ctk.CTkComboBox(
            self.frame_config,
            width=235,
            values=self.backend.get_available_engines(),
            command=self.on_engine_change,
        )
        self.cb_engine.set(self.config_data["engine"])
        self.cb_engine.grid(row=0, column=3, padx=10, pady=10)

        self.lbl_device = ctk.CTkLabel(
            self.frame_config,
            text="",
            anchor="w",
            text_color="#2563EB",
            font=("Consolas", 11, "bold"),
        )
        self.lbl_device.grid(row=0, column=4, sticky="w", padx=(0, 10))

        ctk.CTkLabel(self.frame_config, text="Modele:", font=("Roboto", 12, "bold")).grid(row=0, column=5, padx=10)
        self.cb_model = ctk.CTkComboBox(self.frame_config, width=180, values=["turbo"], command=self.on_model_change)
        self.cb_model.set(self.config_data["model_size"])
        self.cb_model.grid(row=0, column=6, padx=10)

        ctk.CTkLabel(self.frame_config, text="Langue:", font=("Roboto", 12, "bold")).grid(row=1, column=0, padx=10)
        self.cb_lang = ctk.CTkComboBox(
            self.frame_config,
            width=90,
            values=["auto", "fr", "en", "es", "de", "it", "pt", "nl", "ja"],
        )
        self.cb_lang.set(self.config_data["language"])
        self.cb_lang.grid(row=1, column=1, padx=10)

        ctk.CTkLabel(self.frame_config, text="Format:", font=("Roboto", 12, "bold")).grid(row=1, column=2, padx=10)
        self.cb_format = ctk.CTkComboBox(self.frame_config, width=165, values=[self.backend.EXPORT_TXT])
        self.cb_format.set(self.config_data["export_format"])
        self.cb_format.grid(row=1, column=3, padx=10)

        self.chk_resume = ctk.CTkCheckBox(
            self.frame_config,
            text="Mode reprendre",
            variable=self.var_resume,
            onvalue=True,
            offvalue=False,
        )
        self.chk_resume.grid(row=1, column=4, columnspan=2, sticky="w", padx=10)

        self.chk_diarization = ctk.CTkCheckBox(
            self.frame_config,
            text="Interlocuteurs (local)",
            variable=self.var_diarization,
            onvalue=True,
            offvalue=False,
            command=self.refresh_hint,
        )
        self.chk_diarization.grid(row=2, column=0, columnspan=2, sticky="w", padx=10)

        ctk.CTkLabel(self.frame_config, text="Nb speakers:", font=("Roboto", 12, "bold")).grid(row=2, column=2, padx=10)
        self.cb_speakers = ctk.CTkComboBox(
            self.frame_config,
            width=120,
            values=["Auto", "2", "3", "4", "5"],
            command=lambda _choice=None: self.refresh_hint(),
        )
        self.cb_speakers.set(self.config_data.get("speaker_count", "Auto"))
        self.cb_speakers.grid(row=2, column=3, padx=10)
        if not HAS_LOCAL_DIARIZATION:
            self.chk_diarization.configure(state="disabled")
            self.cb_speakers.configure(state="disabled")

        self.lbl_hint = ctk.CTkLabel(
            self.frame_config,
            text="",
            anchor="w",
            justify="left",
            text_color="#6B7280",
            font=("Consolas", 11),
        )
        self.lbl_hint.grid(row=3, column=0, columnspan=7, sticky="we", padx=12, pady=(0, 8))

        self.frame_files = ctk.CTkFrame(self)
        self.frame_files.pack(fill="both", expand=True, padx=15, pady=(0, 15))

        self.lbl_files = ctk.CTkLabel(self.frame_files, text="Fichiers en attente (0)", font=("Roboto", 14))
        self.lbl_files.pack(pady=5)

        self.txt_files = ctk.CTkTextbox(self.frame_files, state="disabled", height=170)
        self.txt_files.pack(fill="both", expand=True, padx=10, pady=5)

        btn_box = ctk.CTkFrame(self.frame_files, fg_color="transparent")
        btn_box.pack(fill="x", pady=5)

        self.btn_add = ctk.CTkButton(btn_box, text="+ Ajouter audio/video", command=self.add_files, fg_color="#2CC985", hover_color="#25A971")
        self.btn_add.pack(side="left", padx=10)

        self.btn_clear = ctk.CTkButton(btn_box, text="Vider la liste", command=self.clear_files, fg_color="#E74C3C", hover_color="#C0392B")
        self.btn_clear.pack(side="right", padx=10)

        self.frame_log = ctk.CTkFrame(self, height=150)
        self.frame_log.pack(fill="x", padx=15, pady=(0, 15))

        self.txt_log = ctk.CTkTextbox(self.frame_log, state="disabled", height=120, font=("Consolas", 11))
        self.txt_log.pack(fill="both", padx=5, pady=5)

        self.lbl_progress = ctk.CTkLabel(self.frame_log, text="En attente", anchor="w")
        self.lbl_progress.pack(fill="x", padx=5, pady=(0, 3))

        self.progress_bar = ctk.CTkProgressBar(self.frame_log, mode="determinate")
        self.progress_bar.pack(fill="x", padx=5, pady=(0, 5))
        self.progress_bar.set(0)

        self.action_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.action_frame.pack(fill="x", padx=30, pady=(0, 20))

        self.btn_run = ctk.CTkButton(
            self.action_frame,
            text="LANCER LA TRANSCRIPTION",
            command=self.start_thread,
            height=52,
            font=("Roboto", 16, "bold"),
        )
        self.btn_run.pack(side="left", fill="x", expand=True)

        self.btn_stop = ctk.CTkButton(
            self.action_frame,
            text="STOP",
            command=self.request_stop,
            width=120,
            height=52,
            state="disabled",
            fg_color="#E67E22",
            hover_color="#CA6F1E",
        )
        self.btn_stop.pack(side="right", padx=(12, 0))

    def log(self, message: str) -> None:
        timestamp = datetime.datetime.now().strftime("%H:%M:%S")
        print(f"[{timestamp}] {message}", flush=True)
        self.write_log_line(f"[{timestamp}] {message}")
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", f"[{timestamp}] {message}\n")
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    def write_log_line(self, message: str) -> None:
        try:
            with open(self.log_file_path, "a", encoding="utf-8") as file_obj:
                file_obj.write(f"{message}\n")
        except Exception:
            pass

    def queue_ui_event(self, event_type: str, **payload: Any) -> None:
        self.ui_queue.put((event_type, payload))

    def process_ui_events(self) -> None:
        try:
            while True:
                event_type, payload = self.ui_queue.get_nowait()
                self.handle_ui_event(event_type, payload)
        except queue.Empty:
            pass
        try:
            self.after(100, self.process_ui_events)
        except tk.TclError:
            pass

    def handle_ui_event(self, event_type: str, payload: Dict[str, Any]) -> None:
        if event_type == "log":
            self.log(payload["message"])
            return

        if event_type == "progress":
            value = max(0.0, min(1.0, float(payload.get("value", 0.0))))
            self.progress_bar.set(value)
            self.lbl_progress.configure(text=payload.get("status", "Traitement en cours"))
            return

        if event_type == "finish":
            self.set_running_state(False)
            self.progress_bar.set(float(payload.get("value", 1.0)))
            self.lbl_progress.configure(text=payload.get("status", "Termine"))
            summary = payload.get("summary", "")
            if summary:
                self.log(summary)

            if payload.get("error"):
                messagebox.showerror("Erreur", payload["error"])
            elif payload.get("cancelled"):
                messagebox.showwarning("Arret", payload.get("dialog", "Traitement interrompu."))
            else:
                messagebox.showinfo("Succes", payload.get("dialog", "Transcriptions terminees avec succes."))

    def set_running_state(self, is_running: bool) -> None:
        if is_running:
            self.btn_run.configure(state="disabled", text="Traitement en cours...")
            self.btn_add.configure(state="disabled")
            self.btn_clear.configure(state="disabled")
            self.btn_stop.configure(state="normal")
            self.cb_preset.configure(state="disabled")
            self.cb_engine.configure(state="disabled")
            self.cb_model.configure(state="disabled")
            self.cb_lang.configure(state="disabled")
            self.cb_format.configure(state="disabled")
            self.chk_resume.configure(state="disabled")
            self.chk_diarization.configure(state="disabled")
            self.cb_speakers.configure(state="disabled")
        else:
            self.btn_run.configure(state="normal", text="LANCER LA TRANSCRIPTION")
            self.btn_add.configure(state="normal")
            self.btn_clear.configure(state="normal")
            self.btn_stop.configure(state="disabled")
            self.cb_preset.configure(state="normal")
            self.cb_engine.configure(state="normal")
            self.cb_model.configure(state="normal")
            self.cb_lang.configure(state="normal")
            self.cb_format.configure(state="normal")
            self.chk_resume.configure(state="normal")
            if HAS_LOCAL_DIARIZATION:
                self.chk_diarization.configure(state="normal")
                self.cb_speakers.configure(state="normal")

    def add_files(self) -> None:
        files = filedialog.askopenfilenames(
            filetypes=[("Media", "*.mp3 *.wav *.m4a *.mp4 *.mkv *.flac *.webm"), ("Tous", "*.*")]
        )
        if files:
            for file_path in files:
                if file_path not in self.files_to_process:
                    self.files_to_process.append(file_path)
            self.refresh_file_list()

    def clear_files(self) -> None:
        self.files_to_process = []
        self.refresh_file_list()

    def refresh_file_list(self) -> None:
        self.txt_files.configure(state="normal")
        self.txt_files.delete("1.0", "end")
        for file_path in self.files_to_process:
            self.txt_files.insert("end", f"{os.path.basename(file_path)}\n")
        self.txt_files.configure(state="disabled")
        self.lbl_files.configure(text=f"Fichiers en attente ({len(self.files_to_process)})")

    def get_preset_values(self) -> List[str]:
        return [self.PRESET_FAST, self.PRESET_BALANCED, self.PRESET_ACCURACY, self.PRESET_MANUAL]

    def initialize_state(self) -> None:
        preset = self.config_data.get("preset", self.PRESET_FAST)
        if preset not in self.get_preset_values():
            preset = self.PRESET_MANUAL

        if preset == self.PRESET_MANUAL:
            self.refresh_engine_dependent_ui(initial_load=True)
            self.sync_preset_with_current_selection()
            return

        self.apply_preset(preset, initial_load=True)

    def pick_first_available(self, candidates: List[Tuple[str, str]]) -> Tuple[str, str]:
        available_engines = self.backend.get_available_engines()
        for engine_name, model_name in candidates:
            if engine_name not in available_engines:
                continue
            if model_name not in self.backend.get_models_for_engine(engine_name):
                continue
            return engine_name, model_name

        fallback_engine = available_engines[0]
        fallback_model = self.backend.get_models_for_engine(fallback_engine)[0]
        return fallback_engine, fallback_model

    def resolve_preset_target(self, preset: str) -> Tuple[str, str]:
        candidates: List[Tuple[str, str]] = []

        if preset == self.PRESET_FAST:
            candidates = [
                (self.backend.ENGINE_FASTER, "turbo"),
                (self.backend.ENGINE_OPENAI_LOCAL, "turbo"),
            ]
        elif preset == self.PRESET_BALANCED:
            candidates = [
                (self.backend.ENGINE_FASTER, "distil-large-v3"),
                (self.backend.ENGINE_FASTER, "large-v3"),
                (self.backend.ENGINE_OPENAI_LOCAL, "large-v3"),
            ]
        elif preset == self.PRESET_ACCURACY:
            candidates.extend(
                [
                    (self.backend.ENGINE_OPENAI_LOCAL, "large-v3"),
                    (self.backend.ENGINE_FASTER, "large-v3"),
                    (self.backend.ENGINE_FASTER, "distil-large-v3"),
                ]
            )
        else:
            return self.cb_engine.get(), self.cb_model.get()

        return self.pick_first_available(candidates)

    def infer_preset_from_selection(self) -> str:
        current_pair = (self.cb_engine.get(), self.cb_model.get())
        for preset in [self.PRESET_FAST, self.PRESET_BALANCED, self.PRESET_ACCURACY]:
            if current_pair == self.resolve_preset_target(preset):
                return preset
        return self.PRESET_MANUAL

    def apply_preset(self, preset: str, initial_load: bool = False) -> None:
        target_engine, target_model = self.resolve_preset_target(preset)

        self.is_syncing_controls = True
        try:
            self.cb_preset.set(preset)
            self.cb_engine.configure(values=self.backend.get_available_engines())
            self.cb_engine.set(target_engine)
            self.cb_model.configure(values=self.backend.get_models_for_engine(target_engine))
            self.cb_model.set(target_model)
            self.refresh_export_choices(initial_load=initial_load)
        finally:
            self.is_syncing_controls = False

        self.refresh_hint()

    def sync_preset_with_current_selection(self) -> None:
        inferred = self.infer_preset_from_selection()
        self.is_syncing_controls = True
        try:
            self.cb_preset.set(inferred)
        finally:
            self.is_syncing_controls = False

    def on_engine_change(self, _choice: Optional[str] = None) -> None:
        if self.is_syncing_controls:
            return
        self.refresh_engine_dependent_ui()
        self.sync_preset_with_current_selection()

    def on_model_change(self, _choice: Optional[str] = None) -> None:
        if self.is_syncing_controls:
            return
        self.refresh_export_choices()
        self.sync_preset_with_current_selection()
        self.refresh_hint()

    def on_preset_change(self, _choice: Optional[str] = None) -> None:
        if self.is_syncing_controls:
            return

        preset = self.cb_preset.get()
        if preset == self.PRESET_MANUAL:
            self.refresh_engine_dependent_ui()
            self.refresh_hint()
            return

        self.apply_preset(preset)

    def refresh_engine_dependent_ui(self, initial_load: bool = False) -> None:
        available_engines = self.backend.get_available_engines()

        selected_engine = self.cb_engine.get()
        if selected_engine not in available_engines:
            selected_engine = available_engines[0]
            self.cb_engine.set(selected_engine)

        self.cb_engine.configure(values=available_engines)

        model_values = self.backend.get_models_for_engine(selected_engine)
        selected_model = self.cb_model.get()
        if initial_load and self.config_data.get("model_size") in model_values:
            selected_model = self.config_data["model_size"]
        if selected_model not in model_values:
            selected_model = model_values[0]

        self.cb_model.configure(values=model_values)
        self.cb_model.set(selected_model)

        self.refresh_export_choices(initial_load=initial_load)
        self.refresh_hint()

    def refresh_export_choices(self, initial_load: bool = False) -> None:
        engine = self.cb_engine.get()
        model = self.cb_model.get()
        format_values = self.backend.get_export_formats_for(engine, model)

        selected_format = self.cb_format.get()
        if initial_load and self.config_data.get("export_format") in format_values:
            selected_format = self.config_data["export_format"]
        if selected_format not in format_values:
            selected_format = format_values[0]

        self.cb_format.configure(values=format_values)
        self.cb_format.set(selected_format)

    def refresh_hint(self) -> None:
        preset = self.cb_preset.get()
        engine = self.cb_engine.get()
        model = self.cb_model.get()
        runtime_device = self.backend.get_runtime_device_for_engine(engine)
        runtime_label = self.backend.get_runtime_device_label_for_engine(engine)
        self.lbl_device.configure(text=f"Device: {runtime_label}")
        unavailable_engine_text = ""
        if not HAS_WHISPER:
            unavailable_engine_text = " OpenAI Whisper indisponible dans cette session (voir log)."
        diarization_text = ""
        if HAS_LOCAL_DIARIZATION and self.var_diarization.get():
            diarization_text = f" Diarisation locale active ({self.cb_speakers.get()} speaker(s))."
        elif not HAS_LOCAL_DIARIZATION:
            diarization_text = " Diarisation locale indisponible dans cet environnement."

        if preset == self.PRESET_FAST:
            preset_text = f"Preset Rapide -> {engine} + {model}."
        elif preset == self.PRESET_BALANCED:
            preset_text = f"Preset Equilibre -> {engine} + {model}."
        elif preset == self.PRESET_ACCURACY:
            preset_text = f"Preset Precision -> {engine} + {model}."
        else:
            preset_text = f"Mode Manuel -> {engine} + {model}."

        if engine == self.backend.ENGINE_FASTER:
            extra = "batched + VAD" if HAS_BATCHED_FASTER else "VAD"
            self.lbl_hint.configure(
                text=(
                    f"{preset_text} Mode local rapide. Device: {runtime_label}. "
                    f"Le modele 'turbo' est le meilleur gain de vitesse actuel. Traitement {extra}.{diarization_text}"
                    f"{unavailable_engine_text}"
                )
            )
        elif engine == self.backend.ENGINE_OPENAI_LOCAL:
            speed_note = "Acceleration GPU active." if runtime_device == "cuda" else "Execution CPU."
            self.lbl_hint.configure(
                text=(
                    f"{preset_text} Mode local OpenAI Whisper. Device: {runtime_label}. "
                    f"{speed_note} Compatibilite maximale, mais souvent plus lent que Faster-Whisper.{diarization_text}"
                    f"{unavailable_engine_text}"
                )
            )
        else:
            self.lbl_hint.configure(text=f"{preset_text} Configuration non disponible.{diarization_text}{unavailable_engine_text}")

    def save_settings(self) -> None:
        ConfigManager.save(
            {
                "preset": self.cb_preset.get(),
                "engine": self.cb_engine.get(),
                "model_size": self.cb_model.get(),
                "language": self.cb_lang.get(),
                "export_format": self.cb_format.get(),
                "resume_enabled": bool(self.var_resume.get()),
                "use_diarization": bool(self.var_diarization.get()),
                "speaker_count": self.cb_speakers.get(),
            }
        )

    def get_output_path(self, filepath: str, format_choice: str) -> str:
        base_path = os.path.splitext(filepath)[0]
        if self.backend.EXPORT_TXT in format_choice:
            return f"{base_path}.txt"
        if self.backend.EXPORT_SRT in format_choice:
            return f"{base_path}.srt"
        return f"{base_path}.json"

    def start_thread(self) -> None:
        if not self.files_to_process:
            messagebox.showwarning("Attention", "Aucun fichier selectionne.")
            return

        if self.worker_thread and self.worker_thread.is_alive():
            messagebox.showwarning("Traitement", "Un traitement est deja en cours.")
            return

        self.save_settings()
        self.cancel_requested.clear()
        self.progress_bar.set(0)
        self.lbl_progress.configure(text="Preparation...")
        self.set_running_state(True)
        self.log("Demarrage du traitement local.")

        engine_choice = self.cb_engine.get()
        model_choice = self.cb_model.get()
        lang_choice = self.cb_lang.get()
        format_choice = self.cb_format.get()
        resume_enabled = bool(self.var_resume.get())
        use_diarization = bool(self.var_diarization.get() and HAS_LOCAL_DIARIZATION)
        speaker_count = self.cb_speakers.get()
        files_snapshot = list(self.files_to_process)

        self.worker_thread = threading.Thread(
            target=self.process_files_worker,
            args=(files_snapshot, engine_choice, model_choice, lang_choice, format_choice, resume_enabled, use_diarization, speaker_count),
            daemon=True,
        )
        self.worker_thread.start()

    def request_stop(self) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            self.cancel_requested.set()
            self.btn_stop.configure(state="disabled")
            self.queue_ui_event("log", message="Arret demande. Fin du segment ou du fichier en cours...")
            self.queue_ui_event("progress", value=self.progress_bar.get(), status="Arret demande...")

    def process_files_worker(
        self,
        files_to_process: List[str],
        engine_choice: str,
        model_choice: str,
        lang_choice: str,
        format_choice: str,
        resume_enabled: bool,
        use_diarization: bool,
        speaker_count: str,
    ) -> None:
        total_files = len(files_to_process)
        processed = 0
        skipped = 0
        failed = 0
        last_overall_value = 0.0

        try:
            self.backend.load_model(engine_choice, model_choice, lambda msg: self.queue_ui_event("log", message=msg))

            for index, filepath in enumerate(files_to_process, start=1):
                if self.cancel_requested.is_set():
                    raise InterruptedError("Traitement interrompu.")

                output_path = self.get_output_path(filepath, format_choice)
                if resume_enabled and os.path.exists(output_path):
                    skipped += 1
                    last_overall_value = index / total_files
                    self.queue_ui_event("log", message=f"Ignore (deja present): {os.path.basename(output_path)}")
                    self.queue_ui_event(
                        "progress",
                        value=last_overall_value,
                        status=f"{index}/{total_files} ignore",
                    )
                    continue

                self.queue_ui_event("log", message=f"--- Fichier {index}/{total_files} ---")

                def on_file_progress(file_value: float, status: str) -> None:
                    nonlocal last_overall_value
                    overall = ((index - 1) + max(0.0, min(1.0, file_value))) / total_files
                    last_overall_value = overall
                    self.queue_ui_event("progress", value=overall, status=f"{index}/{total_files} - {status}")

                start_time = time.time()
                try:
                    result = self.backend.transcribe(
                        filepath,
                        lang_choice,
                        lambda msg: self.queue_ui_event("log", message=msg),
                        callback_progress=lambda value, status: on_file_progress(value * (0.78 if use_diarization else 1.0), status),
                        cancel_requested=self.cancel_requested.is_set,
                    )
                    if self.cancel_requested.is_set():
                        raise InterruptedError("Traitement interrompu.")

                    if use_diarization:
                        try:
                            labeled_segments = self.backend.diarize_segments(
                                filepath,
                                result.get("segments", []),
                                speaker_count,
                                lambda msg: self.queue_ui_event("log", message=msg),
                                callback_progress=lambda value, status: on_file_progress(0.78 + (value * 0.18), status),
                                cancel_requested=self.cancel_requested.is_set,
                            )
                            result["segments"] = labeled_segments
                            result["text"] = build_transcript_text(labeled_segments)
                        except InterruptedError:
                            raise
                        except Exception as diarization_error:
                            self.queue_ui_event(
                                "log",
                                message=f"Diarisation ignoree sur {os.path.basename(filepath)}: {diarization_error}",
                            )

                    self.backend.export_file(result, filepath, format_choice)
                    processed += 1
                    elapsed = time.time() - start_time
                    last_overall_value = index / total_files
                    self.queue_ui_event("log", message=f"Termine en {elapsed:.2f}s.")
                    self.queue_ui_event("progress", value=last_overall_value, status=f"{index}/{total_files} termine")
                except InterruptedError:
                    raise
                except Exception as exc:
                    failed += 1
                    last_overall_value = index / total_files
                    self.queue_ui_event("log", message=f"Erreur sur {os.path.basename(filepath)}: {exc}")
                    self.queue_ui_event("progress", value=last_overall_value, status=f"{index}/{total_files} avec erreur")

            summary = f"Bilan: {processed} traite(s), {skipped} ignore(s), {failed} erreur(s)."
            self.queue_ui_event(
                "finish",
                value=1.0,
                status="Termine",
                summary=summary,
                dialog="Transcriptions locales terminees avec succes.",
                cancelled=False,
            )
        except InterruptedError:
            summary = f"Traitement arrete. Bilan provisoire: {processed} traite(s), {skipped} ignore(s), {failed} erreur(s)."
            self.queue_ui_event(
                "finish",
                value=last_overall_value,
                status="Arrete",
                summary=summary,
                dialog="Le traitement a ete interrompu.",
                cancelled=True,
            )
        except Exception as exc:
            self.queue_ui_event("log", message=f"Erreur critique: {exc}")
            self.queue_ui_event(
                "finish",
                value=last_overall_value,
                status="Erreur",
                summary="Le traitement s'est arrete sur une erreur critique.",
                error=str(exc),
            )

    def on_close(self) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            should_close = messagebox.askyesno(
                "Fermer",
                "Un traitement est en cours. Voulez-vous demander l'arret puis fermer la fenetre ?",
            )
            if not should_close:
                return
            self.cancel_requested.set()
        self.destroy()


if __name__ == "__main__":
    app = ModernApp()
    app.mainloop()
