import datetime
import gc
import json
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import time
import tkinter as tk
import warnings
from dataclasses import dataclass, field
from tkinter import filedialog, messagebox
from typing import Any, Callable, Dict, List, Optional, Tuple

LOG_FILE_NAME = "transcript_v9_4.log"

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

try:
    import webrtcvad
except ImportError:
    webrtcvad = None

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

AUDIO_ENHANCEMENT_OFF = "Desactive"
AUDIO_ENHANCEMENT_AUTO = "Auto (si qualite faible)"
AUDIO_ENHANCEMENT_ALWAYS = "Toujours"
AUDIO_ENHANCEMENT_CHOICES = [
    AUDIO_ENHANCEMENT_AUTO,
    AUDIO_ENHANCEMENT_ALWAYS,
    AUDIO_ENHANCEMENT_OFF,
]


@dataclass
class PreparedAudio:
    source_path: str
    processing_path: str
    analysis: Dict[str, Any]
    cleanup_targets: List[str] = field(default_factory=list)

    @property
    def enhanced(self) -> bool:
        return os.path.abspath(self.processing_path) != os.path.abspath(self.source_path)

    def cleanup(self) -> None:
        for target in reversed(self.cleanup_targets):
            try:
                if os.path.isdir(target):
                    shutil.rmtree(target, ignore_errors=True)
                elif os.path.exists(target):
                    os.remove(target)
            except Exception:
                pass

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
    FILE_NAME = "settings_v9_4.json"

    DEFAULT_CONFIG = {
        "engine": "Faster-Whisper (Local)" if HAS_FASTER_WHISPER else "OpenAI Whisper (Local)",
        "model_size": "turbo" if HAS_FASTER_WHISPER else "large-v3",
        "preset": "Rapide" if HAS_FASTER_WHISPER else "Precision",
        "language": "auto",
        "export_format": "TXT (Texte brut)",
        "audio_enhancement_mode": AUDIO_ENHANCEMENT_AUTO,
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
    def get_audio_enhancement_modes() -> List[str]:
        return list(AUDIO_ENHANCEMENT_CHOICES)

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

    @staticmethod
    def _safe_ratio(value: float) -> float:
        return max(0.0, min(1.0, float(value)))

    def _estimate_voice_activity_ratio(self, wav: Any, sample_rate: int) -> Optional[float]:
        if np is None or webrtcvad is None or librosa is None:
            return None

        target_rate = 16000
        mono = np.asarray(wav, dtype=np.float32)
        if mono.size == 0:
            return None

        if sample_rate != target_rate:
            try:
                mono = librosa.resample(mono, orig_sr=sample_rate, target_sr=target_rate)
            except Exception:
                return None
        else:
            target_rate = sample_rate

        mono = np.clip(mono, -1.0, 1.0)
        pcm = (mono * 32767.0).astype(np.int16)
        frame_size = int(target_rate * 0.03)
        if frame_size <= 0 or len(pcm) < frame_size:
            return None

        vad = webrtcvad.Vad(2)
        speech_frames = 0
        total_frames = 0
        for start in range(0, len(pcm) - frame_size + 1, frame_size):
            frame = pcm[start : start + frame_size].tobytes()
            total_frames += 1
            try:
                if vad.is_speech(frame, target_rate):
                    speech_frames += 1
            except Exception:
                return None

        if total_frames == 0:
            return None
        return speech_frames / total_frames

    def analyze_audio_quality(self, filepath: str) -> Dict[str, Any]:
        if np is None or librosa is None:
            return {
                "available": False,
                "quality": "inconnue",
                "score": 0.0,
                "should_enhance": False,
                "reasons": ["analyse audio indisponible (numpy/librosa manquant)"],
            }

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            audio, sample_rate = librosa.load(filepath, sr=None, mono=False)

        signal = np.asarray(audio, dtype=np.float32)
        if signal.ndim == 1:
            channel_count = 1
            mono = signal
        else:
            channel_count = int(signal.shape[0])
            mono = np.mean(signal, axis=0)

        mono = np.asarray(mono, dtype=np.float32)
        if mono.size == 0:
            return {
                "available": True,
                "quality": "inexploitable",
                "score": 5.0,
                "should_enhance": False,
                "reasons": ["audio vide"],
                "duration_seconds": 0.0,
                "sample_rate_hz": int(sample_rate),
                "channels": channel_count,
            }

        abs_mono = np.abs(mono)
        duration = float(mono.size) / float(sample_rate)
        peak = float(np.max(abs_mono))
        rms = float(np.sqrt(np.mean(np.square(mono)) + 1e-12))
        rms_db = 20.0 * float(np.log10(max(rms, 1e-6)))
        clipping_ratio = float(np.mean(abs_mono >= 0.985))
        silence_ratio = float(np.mean(abs_mono <= 0.0035))

        try:
            rms_frames = librosa.feature.rms(
                y=mono,
                frame_length=min(max(512, int(sample_rate * 0.08)), max(1024, mono.size)),
                hop_length=max(256, int(sample_rate * 0.02)),
            )[0]
        except Exception:
            rms_frames = np.asarray([rms], dtype=np.float32)

        noise_floor = float(np.percentile(rms_frames, 20)) if rms_frames.size else rms
        speech_floor = float(np.percentile(rms_frames, 90)) if rms_frames.size else rms
        snr_proxy_db = 20.0 * float(np.log10((speech_floor + 1e-6) / (noise_floor + 1e-6)))

        spectral_flatness = None
        try:
            spectral_flatness = float(np.mean(librosa.feature.spectral_flatness(y=mono + 1e-6)))
        except Exception:
            spectral_flatness = None

        speech_ratio = self._estimate_voice_activity_ratio(mono, int(sample_rate))

        score = 0.0
        reasons: List[str] = []

        if sample_rate < 12000:
            score += 2.0
            reasons.append(f"frequence d'echantillonnage basse ({sample_rate} Hz)")
        elif sample_rate < 16000:
            score += 1.0
            reasons.append(f"frequence d'echantillonnage moyenne ({sample_rate} Hz)")

        if rms_db < -30.0:
            score += 2.0
            reasons.append(f"niveau faible ({rms_db:.1f} dB RMS)")
        elif rms_db < -24.0:
            score += 1.0
            reasons.append(f"niveau un peu faible ({rms_db:.1f} dB RMS)")
        elif rms_db > -8.0:
            score += 1.0
            reasons.append(f"niveau tres fort ({rms_db:.1f} dB RMS)")

        if clipping_ratio > 0.005:
            score += 2.0
            reasons.append(f"risque de saturation ({clipping_ratio:.2%})")
        elif clipping_ratio > 0.001:
            score += 1.0
            reasons.append(f"leger risque de saturation ({clipping_ratio:.2%})")

        if duration >= 8.0 and silence_ratio > 0.65:
            score += 1.0
            reasons.append(f"beaucoup de silence ({silence_ratio:.0%})")

        if snr_proxy_db < 12.0:
            score += 2.0
            reasons.append(f"contraste voix/bruit faible ({snr_proxy_db:.1f} dB)")
        elif snr_proxy_db < 18.0:
            score += 1.0
            reasons.append(f"contraste voix/bruit moyen ({snr_proxy_db:.1f} dB)")

        if spectral_flatness is not None and spectral_flatness > 0.35:
            score += 1.0
            reasons.append("bruit de fond soutenu")

        if speech_ratio is not None and duration >= 8.0 and speech_ratio < 0.20:
            score += 1.0
            reasons.append(f"peu de parole exploitable ({speech_ratio:.0%})")

        should_enhance = (
            score >= 2.5
            or clipping_ratio > 0.005
            or rms_db < -30.0
            or snr_proxy_db < 12.0
        )

        quality = "faible" if should_enhance else "correcte"
        if not reasons:
            reasons.append("signal vocal correct")

        return {
            "available": True,
            "quality": quality,
            "score": round(score, 2),
            "should_enhance": should_enhance,
            "reasons": reasons,
            "duration_seconds": round(duration, 2),
            "sample_rate_hz": int(sample_rate),
            "channels": channel_count,
            "peak": round(peak, 4),
            "rms_db": round(rms_db, 2),
            "silence_ratio": round(self._safe_ratio(silence_ratio), 4),
            "clipping_ratio": round(self._safe_ratio(clipping_ratio), 4),
            "snr_proxy_db": round(snr_proxy_db, 2),
            "speech_ratio": None if speech_ratio is None else round(self._safe_ratio(speech_ratio), 4),
            "spectral_flatness": None if spectral_flatness is None else round(spectral_flatness, 4),
        }

    @staticmethod
    def describe_audio_analysis(analysis: Dict[str, Any]) -> str:
        if not analysis.get("available", True):
            return ", ".join(analysis.get("reasons", ["analyse indisponible"]))

        parts = [
            f"qualite {analysis.get('quality', 'inconnue')}",
            f"score {analysis.get('score', 0.0):.1f}",
            f"{analysis.get('sample_rate_hz', '?')} Hz",
            f"{analysis.get('channels', '?')} voie(s)",
            f"RMS {analysis.get('rms_db', '?')} dB",
            f"silence {float(analysis.get('silence_ratio', 0.0)):.0%}",
            f"clipping {float(analysis.get('clipping_ratio', 0.0)):.2%}",
            f"SNR proxy {analysis.get('snr_proxy_db', '?')} dB",
        ]
        speech_ratio = analysis.get("speech_ratio")
        if speech_ratio is not None:
            parts.append(f"voix {float(speech_ratio):.0%}")
        return ", ".join(parts)

    @staticmethod
    def compute_audio_makeup_gain_db(analysis: Dict[str, Any]) -> float:
        rms_db = analysis.get("rms_db")
        if rms_db is None:
            return 0.0

        speech_ratio = analysis.get("speech_ratio")
        snr_proxy_db = analysis.get("snr_proxy_db")
        target_rms_db = -19.0 if speech_ratio is not None and float(speech_ratio) >= 0.35 else -21.0
        desired_gain_db = float(target_rms_db) - float(rms_db)

        gain_cap_db = 10.0
        if snr_proxy_db is not None and float(snr_proxy_db) < 10.0:
            gain_cap_db = 6.0
        elif snr_proxy_db is not None and float(snr_proxy_db) < 14.0:
            gain_cap_db = 8.0

        effective_gain_db = desired_gain_db * 0.45
        return round(max(0.0, min(gain_cap_db, effective_gain_db)), 2)

    @classmethod
    def build_audio_enhancement_filter(cls, analysis: Dict[str, Any]) -> str:
        makeup_gain_db = cls.compute_audio_makeup_gain_db(analysis)
        return ",".join(
            [
                "highpass=f=80",
                "lowpass=f=9000",
                "afftdn=nf=-25:nt=w",
                "acompressor=threshold=-27dB:ratio=2.3:attack=15:release=250:makeup=1.5",
                "dynaudnorm=f=120:g=7:p=0.95:m=8",
                f"volume={makeup_gain_db}dB",
                "alimiter=limit=0.93",
            ]
        )

    def prepare_audio(
        self,
        filepath: str,
        enhancement_mode: str,
        callback_log: Callable[[str], None],
        callback_progress: Optional[Callable[[float, str], None]] = None,
        cancel_requested: Optional[Callable[[], bool]] = None,
    ) -> PreparedAudio:
        normalized_mode = enhancement_mode if enhancement_mode in AUDIO_ENHANCEMENT_CHOICES else AUDIO_ENHANCEMENT_AUTO
        analysis: Dict[str, Any] = {
            "available": False,
            "quality": "non analysee",
            "score": 0.0,
            "should_enhance": False,
            "mode": normalized_mode,
            "enhanced": False,
            "reasons": [],
        }

        if cancel_requested and cancel_requested():
            raise InterruptedError("Preparation audio interrompue avant demarrage.")

        if callback_progress:
            callback_progress(0.15, "Analyse qualite audio...")

        should_analyze = normalized_mode != AUDIO_ENHANCEMENT_OFF
        if should_analyze:
            analysis = self._run_with_heartbeat(
                "Analyse qualite audio",
                lambda: self.analyze_audio_quality(filepath),
                callback_log,
                heartbeat_seconds=8.0,
            )
            analysis["mode"] = normalized_mode
            callback_log(f"Qualite audio: {self.describe_audio_analysis(analysis)}")
            if analysis.get("reasons"):
                callback_log("Diagnostic audio: " + "; ".join(analysis["reasons"]))
        else:
            analysis["reasons"] = ["amelioration audio desactivee"]

        should_enhance = normalized_mode == AUDIO_ENHANCEMENT_ALWAYS or bool(analysis.get("should_enhance"))
        if normalized_mode == AUDIO_ENHANCEMENT_OFF:
            should_enhance = False

        if not should_enhance:
            analysis["enhanced"] = False
            analysis["processing_path"] = filepath
            if should_analyze:
                callback_log("Pretraitement audio ignore: le fichier est deja jugé exploitable.")
            else:
                callback_log("Pretraitement audio desactive pour ce fichier.")
            return PreparedAudio(
                source_path=filepath,
                processing_path=filepath,
                analysis=analysis,
            )

        if cancel_requested and cancel_requested():
            raise InterruptedError("Preparation audio interrompue avant amelioration.")

        temp_dir = tempfile.mkdtemp(prefix="whisper_pro_v9_4_")
        output_path = os.path.join(temp_dir, "audio_prepare.wav")
        makeup_gain_db = self.compute_audio_makeup_gain_db(analysis)
        filter_chain = self.build_audio_enhancement_filter(analysis)
        analysis["ffmpeg_filter"] = filter_chain
        analysis["makeup_gain_db"] = makeup_gain_db

        ffmpeg_command = [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            filepath,
            "-ac",
            "1",
            "-ar",
            "16000",
            "-af",
            filter_chain,
            output_path,
        ]

        if callback_progress:
            callback_progress(0.7, "Amelioration audio...")

        callback_log(f"Amelioration audio lancee ({normalized_mode.lower()}).")
        callback_log(f"Gain audio cible: +{makeup_gain_db:.1f} dB.")
        ffmpeg_result = self._run_with_heartbeat(
            "Amelioration audio FFmpeg",
            lambda: subprocess.run(
                ffmpeg_command,
                capture_output=True,
                text=True,
                check=False,
            ),
            callback_log,
            heartbeat_seconds=8.0,
        )

        if ffmpeg_result.returncode != 0 or not os.path.exists(output_path):
            shutil.rmtree(temp_dir, ignore_errors=True)
            error_detail = (ffmpeg_result.stderr or ffmpeg_result.stdout or "erreur inconnue").strip()
            raise RuntimeError(f"Echec du pretraitement audio FFmpeg: {error_detail}")

        analysis["enhanced"] = True
        analysis["processing_path"] = output_path
        try:
            post_analysis = self.analyze_audio_quality(output_path)
            analysis["post_analysis"] = {
                "quality": post_analysis.get("quality"),
                "score": post_analysis.get("score"),
                "rms_db": post_analysis.get("rms_db"),
                "clipping_ratio": post_analysis.get("clipping_ratio"),
                "snr_proxy_db": post_analysis.get("snr_proxy_db"),
            }
            callback_log(
                "Audio prepare en WAV mono 16 kHz pour la transcription. "
                f"RMS avant/apres: {analysis.get('rms_db')} dB -> {post_analysis.get('rms_db')} dB."
            )
        except Exception:
            callback_log("Audio prepare en WAV mono 16 kHz pour la transcription.")

        return PreparedAudio(
            source_path=filepath,
            processing_path=output_path,
            analysis=analysis,
            cleanup_targets=[temp_dir],
        )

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
            if result.get("audio_preprocessing") is not None:
                export_payload["audio_preprocessing"] = result["audio_preprocessing"]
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

        self.title("Whisper Pro Transcriber v9.4")
        self.geometry("1120x860")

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
        self.after(0, self.ensure_window_fits_content)
        self.after(100, self.process_ui_events)
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.write_log_line("=== Nouvelle session v9.4 ===")
        self.write_log_line(f"Fichier de log: {self.log_file_path}")
        self.log(f"Capacites runtime: {self.backend.describe_runtime_capabilities()}")
        if self.backend.cuda_device_name:
            self.log(f"GPU detecte: {self.backend.cuda_device_name}")
        if not HAS_WHISPER:
            reason = WHISPER_IMPORT_ERROR or "raison inconnue"
            self.log(f"OpenAI Whisper indisponible dans cette session: {reason}")

    def create_settings_section(
        self,
        parent: Any,
        title: str,
        subtitle: str,
        row: int,
        column: int,
    ) -> Any:
        section = ctk.CTkFrame(parent, corner_radius=8)
        section.grid(row=row, column=column, sticky="nsew", padx=8, pady=8)
        section.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            section,
            text=title,
            font=("Roboto", 15, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=16, pady=(14, 2))

        ctk.CTkLabel(
            section,
            text=subtitle,
            anchor="w",
            justify="left",
            text_color="#6B7280",
            font=("Roboto", 11),
            wraplength=420,
        ).grid(row=1, column=0, sticky="we", padx=16, pady=(0, 10))

        body = ctk.CTkFrame(section, fg_color="transparent")
        body.grid(row=2, column=0, sticky="nsew", padx=16, pady=(0, 14))
        return body

    def setup_ui(self) -> None:
        self.frame_config = ctk.CTkFrame(self, fg_color="transparent")
        self.frame_config.pack(fill="x", padx=15, pady=15)

        ctk.CTkLabel(self.frame_config, text="Reglages", font=("Roboto", 18, "bold")).pack(anchor="w")
        ctk.CTkLabel(
            self.frame_config,
            text="Choisissez un preset, ajoutez vos fichiers, puis ajustez seulement ce qui compte.",
            text_color="#6B7280",
            font=("Roboto", 11),
        ).pack(anchor="w", pady=(2, 8))

        settings_grid = ctk.CTkFrame(self.frame_config, fg_color="transparent")
        settings_grid.pack(fill="x")
        for index in range(2):
            settings_grid.grid_columnconfigure(index, weight=1, uniform="settings")

        transcription_section = self.create_settings_section(
            settings_grid,
            "Transcription",
            "Le preset vous donne un bon point de depart. Le mode Manuel garde la main sur le moteur et le modele.",
            row=0,
            column=0,
        )
        for index in range(2):
            transcription_section.grid_columnconfigure(index, weight=1)

        ctk.CTkLabel(transcription_section, text="Preset", font=("Roboto", 12, "bold")).grid(row=0, column=0, sticky="w", pady=(0, 6))
        ctk.CTkLabel(transcription_section, text="Langue", font=("Roboto", 12, "bold")).grid(row=0, column=1, sticky="w", pady=(0, 6), padx=(12, 0))
        self.cb_preset = ctk.CTkComboBox(
            transcription_section,
            width=220,
            values=self.get_preset_values(),
            command=self.on_preset_change,
        )
        self.cb_preset.set(self.config_data.get("preset", self.PRESET_FAST))
        self.cb_preset.grid(row=1, column=0, sticky="we")

        self.cb_lang = ctk.CTkComboBox(
            transcription_section,
            width=150,
            values=["auto", "fr", "en", "es", "de", "it", "pt", "nl", "ja"],
            command=lambda _choice=None: self.refresh_hint(),
        )
        self.cb_lang.set(self.config_data["language"])
        self.cb_lang.grid(row=1, column=1, sticky="we", padx=(12, 0))

        ctk.CTkLabel(transcription_section, text="Moteur IA", font=("Roboto", 12, "bold")).grid(row=2, column=0, sticky="w", pady=(14, 6))
        ctk.CTkLabel(transcription_section, text="Modele", font=("Roboto", 12, "bold")).grid(row=2, column=1, sticky="w", pady=(14, 6), padx=(12, 0))
        self.cb_engine = ctk.CTkComboBox(
            transcription_section,
            width=240,
            values=self.backend.get_available_engines(),
            command=self.on_engine_change,
        )
        self.cb_engine.set(self.config_data["engine"])
        self.cb_engine.grid(row=3, column=0, sticky="we")

        self.cb_model = ctk.CTkComboBox(transcription_section, width=210, values=["turbo"], command=self.on_model_change)
        self.cb_model.set(self.config_data["model_size"])
        self.cb_model.grid(row=3, column=1, sticky="we", padx=(12, 0))

        self.lbl_device = ctk.CTkLabel(
            transcription_section,
            text="",
            anchor="w",
            text_color="#2563EB",
            font=("Consolas", 11, "bold"),
        )
        self.lbl_device.grid(row=4, column=0, columnspan=2, sticky="w", pady=(12, 0))

        audio_section = self.create_settings_section(
            settings_grid,
            "Qualite audio",
            "Analyse le signal avant transcription et applique un nettoyage si le son est faible ou brouillon.",
            row=0,
            column=1,
        )
        audio_section.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(audio_section, text="Pretraitement", font=("Roboto", 12, "bold")).grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.cb_audio_enhancement = ctk.CTkComboBox(
            audio_section,
            width=240,
            values=self.backend.get_audio_enhancement_modes(),
            command=lambda _choice=None: self.refresh_hint(),
        )
        self.cb_audio_enhancement.set(self.config_data.get("audio_enhancement_mode", AUDIO_ENHANCEMENT_AUTO))
        self.cb_audio_enhancement.grid(row=1, column=0, sticky="we")

        self.lbl_audio_hint = ctk.CTkLabel(
            audio_section,
            text="",
            anchor="w",
            justify="left",
            text_color="#6B7280",
            font=("Roboto", 11),
            wraplength=420,
        )
        self.lbl_audio_hint.grid(row=2, column=0, sticky="we", pady=(12, 0))

        speakers_section = self.create_settings_section(
            settings_grid,
            "Interlocuteurs",
            "Separe les voix pour annoter les segments. Le nombre de voix reste optionnel.",
            row=1,
            column=0,
        )
        speakers_section.grid_columnconfigure(0, weight=1)
        speakers_section.grid_columnconfigure(1, weight=1)

        self.chk_diarization = ctk.CTkCheckBox(
            speakers_section,
            text="Separer les voix",
            variable=self.var_diarization,
            onvalue=True,
            offvalue=False,
            command=self.refresh_hint,
        )
        self.chk_diarization.grid(row=0, column=0, columnspan=2, sticky="w")

        ctk.CTkLabel(speakers_section, text="Nb voix", font=("Roboto", 12, "bold")).grid(row=1, column=0, sticky="w", pady=(12, 6))
        self.cb_speakers = ctk.CTkComboBox(
            speakers_section,
            width=120,
            values=["Auto", "2", "3", "4", "5"],
            command=lambda _choice=None: self.refresh_hint(),
        )
        self.cb_speakers.set(self.config_data.get("speaker_count", "Auto"))
        self.cb_speakers.grid(row=2, column=0, sticky="w")

        self.lbl_speaker_hint = ctk.CTkLabel(
            speakers_section,
            text="",
            anchor="w",
            justify="left",
            text_color="#6B7280",
            font=("Roboto", 11),
            wraplength=420,
        )
        self.lbl_speaker_hint.grid(row=3, column=0, columnspan=2, sticky="we", pady=(12, 0))

        output_section = self.create_settings_section(
            settings_grid,
            "Sortie",
            "Choisissez le format exporte et la facon de reprendre un lot deja partiellement traite.",
            row=1,
            column=1,
        )
        output_section.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(output_section, text="Format", font=("Roboto", 12, "bold")).grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.cb_format = ctk.CTkComboBox(
            output_section,
            width=220,
            values=[self.backend.EXPORT_TXT],
            command=lambda _choice=None: self.refresh_hint(),
        )
        self.cb_format.set(self.config_data["export_format"])
        self.cb_format.grid(row=1, column=0, sticky="we")

        self.chk_resume = ctk.CTkCheckBox(
            output_section,
            text="Ignorer les sorties deja presentes",
            variable=self.var_resume,
            onvalue=True,
            offvalue=False,
            command=self.refresh_hint,
        )
        self.chk_resume.grid(row=2, column=0, sticky="w", pady=(12, 0))

        self.lbl_output_hint = ctk.CTkLabel(
            output_section,
            text="",
            anchor="w",
            justify="left",
            text_color="#6B7280",
            font=("Roboto", 11),
            wraplength=420,
        )
        self.lbl_output_hint.grid(row=3, column=0, sticky="we", pady=(12, 0))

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
            wraplength=1080,
        )
        self.lbl_hint.pack(fill="x", padx=8, pady=(10, 0))

        self.frame_files = ctk.CTkFrame(self)
        self.frame_files.pack(fill="both", expand=True, padx=15, pady=(0, 15))

        self.lbl_files = ctk.CTkLabel(self.frame_files, text="Fichiers a traiter (0)", font=("Roboto", 14, "bold"))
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
            self.cb_audio_enhancement.configure(state="disabled")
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
            self.cb_audio_enhancement.configure(state="normal")
            self.chk_resume.configure(state="normal")
            if HAS_LOCAL_DIARIZATION:
                self.chk_diarization.configure(state="normal")
                self.cb_speakers.configure(state="normal" if self.var_diarization.get() else "disabled")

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
        self.lbl_files.configure(text=f"Fichiers a traiter ({len(self.files_to_process)})")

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

    def ensure_window_fits_content(self) -> None:
        try:
            self.update_idletasks()
        except tk.TclError:
            return

        required_width = max(1120, self.winfo_reqwidth() + 30)
        required_height = max(860, self.winfo_reqheight() + 30)
        self.minsize(required_width, required_height)

        current_width = self.winfo_width()
        current_height = self.winfo_height()
        if current_width < required_width or current_height < required_height:
            self.geometry(f"{max(current_width, required_width)}x{max(current_height, required_height)}")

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
        self.lbl_device.configure(text=f"Execution: {runtime_label}")
        unavailable_engine_text = ""
        if not HAS_WHISPER:
            unavailable_engine_text = "OpenAI Whisper indisponible dans cette session (voir log)."
        diarization_text = ""
        speaker_help = "Activez cette option pour etiqueter les segments par interlocuteur."
        if HAS_LOCAL_DIARIZATION and self.var_diarization.get():
            diarization_text = f"Diarisation locale active ({self.cb_speakers.get()} voix)."
            speaker_help = f"Detection active. Le nombre de voix est regle sur {self.cb_speakers.get()}."
        elif not HAS_LOCAL_DIARIZATION:
            diarization_text = "Diarisation locale indisponible dans cet environnement."
            speaker_help = "Installez les dependances locales pour separer les voix."
        audio_mode = self.cb_audio_enhancement.get()
        if audio_mode == AUDIO_ENHANCEMENT_OFF:
            audio_text = "Amelioration audio desactivee."
            audio_help = "Utilisez ce mode si l'enregistrement est deja propre et suffisamment fort."
        elif audio_mode == AUDIO_ENHANCEMENT_ALWAYS:
            audio_text = "Amelioration audio forcee avant transcription."
            audio_help = "Le pretraitement est applique a chaque fichier avant l'IA."
        else:
            audio_text = "Analyse qualite audio + amelioration auto si necessaire."
            audio_help = "Le signal est analyse puis nettoye seulement si la parole semble trop faible ou trop bruitee."

        self.lbl_audio_hint.configure(text=audio_help)
        self.lbl_speaker_hint.configure(text=speaker_help)

        if self.var_resume.get():
            output_help = f"Format actuel: {self.cb_format.get()}. Les sorties deja presentes seront ignorees."
        else:
            output_help = f"Format actuel: {self.cb_format.get()}. Les fichiers seront retraites meme si une sortie existe."
        self.lbl_output_hint.configure(text=output_help)

        if self.worker_thread is None or not self.worker_thread.is_alive():
            if HAS_LOCAL_DIARIZATION:
                self.cb_speakers.configure(state="normal" if self.var_diarization.get() else "disabled")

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
            summary_parts = [
                preset_text,
                f"Mode local rapide sur {runtime_label}.",
                f"Traitement {extra}.",
                audio_text,
            ]
        elif engine == self.backend.ENGINE_OPENAI_LOCAL:
            speed_note = "Acceleration GPU active." if runtime_device == "cuda" else "Execution CPU."
            summary_parts = [
                preset_text,
                f"Mode local OpenAI Whisper sur {runtime_label}.",
                speed_note,
                "Compatibilite maximale, mais souvent plus lent que Faster-Whisper.",
                audio_text,
            ]
        else:
            summary_parts = [preset_text, "Configuration non disponible.", audio_text]

        if diarization_text:
            summary_parts.append(diarization_text)
        if unavailable_engine_text:
            summary_parts.append(unavailable_engine_text)
        self.lbl_hint.configure(text=" ".join(summary_parts))

    def save_settings(self) -> None:
        ConfigManager.save(
            {
                "preset": self.cb_preset.get(),
                "engine": self.cb_engine.get(),
                "model_size": self.cb_model.get(),
                "language": self.cb_lang.get(),
                "export_format": self.cb_format.get(),
                "audio_enhancement_mode": self.cb_audio_enhancement.get(),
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
        audio_enhancement_mode = self.cb_audio_enhancement.get()
        resume_enabled = bool(self.var_resume.get())
        use_diarization = bool(self.var_diarization.get() and HAS_LOCAL_DIARIZATION)
        speaker_count = self.cb_speakers.get()
        files_snapshot = list(self.files_to_process)

        self.worker_thread = threading.Thread(
            target=self.process_files_worker,
            args=(
                files_snapshot,
                engine_choice,
                model_choice,
                lang_choice,
                format_choice,
                audio_enhancement_mode,
                resume_enabled,
                use_diarization,
                speaker_count,
            ),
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
        audio_enhancement_mode: str,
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
                prepared_audio: Optional[PreparedAudio] = None
                try:
                    prepared_audio = self.backend.prepare_audio(
                        filepath,
                        audio_enhancement_mode,
                        lambda msg: self.queue_ui_event("log", message=msg),
                        callback_progress=lambda value, status: on_file_progress(value * 0.12, status),
                        cancel_requested=self.cancel_requested.is_set,
                    )
                    result = self.backend.transcribe(
                        prepared_audio.processing_path if prepared_audio else filepath,
                        lang_choice,
                        lambda msg: self.queue_ui_event("log", message=msg),
                        callback_progress=lambda value, status: on_file_progress(
                            0.12 + (value * (0.66 if use_diarization else 0.88)),
                            status,
                        ),
                        cancel_requested=self.cancel_requested.is_set,
                    )
                    result["audio_preprocessing"] = prepared_audio.analysis if prepared_audio else None
                    if self.cancel_requested.is_set():
                        raise InterruptedError("Traitement interrompu.")

                    if use_diarization:
                        try:
                            labeled_segments = self.backend.diarize_segments(
                                prepared_audio.processing_path if prepared_audio else filepath,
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
                finally:
                    if prepared_audio is not None:
                        prepared_audio.cleanup()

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
