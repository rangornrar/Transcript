import datetime
import json
import math
import mimetypes
import os
import shutil
import subprocess
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    import customtkinter as ctk
except ImportError:
    print("Error: 'customtkinter' missing. Install with 'pip install customtkinter'")
    import tkinter as ctk

try:
    import torch
except ImportError:
    torch = None

HAS_WHISPER = False
try:
    import whisper

    HAS_WHISPER = True
except ImportError:
    whisper = None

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

HAS_REQUESTS = False
try:
    import requests

    HAS_REQUESTS = True
except ImportError:
    requests = None


API_MAX_FILE_BYTES = 25 * 1024 * 1024
API_SAFE_TARGET_BYTES = 24 * 1024 * 1024
API_SUPPORTED_EXTENSIONS = {".mp3", ".mp4", ".mpeg", ".mpga", ".m4a", ".wav", ".webm"}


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


class ConfigManager:
    FILE_NAME = "settings_v9_1.json"

    DEFAULT_CONFIG = {
        "engine": "Faster-Whisper (Local)" if HAS_FASTER_WHISPER else ("OpenAI Whisper (Local)" if HAS_WHISPER else "OpenAI API (Cloud)"),
        "model_size": "turbo" if (HAS_FASTER_WHISPER or HAS_WHISPER) else "gpt-4o-transcribe-diarize",
        "preset": "Rapide" if (HAS_FASTER_WHISPER or HAS_WHISPER) else "Precision",
        "language": "auto",
        "export_format": "TXT (Texte brut)",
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
    ENGINE_OPENAI_API = "OpenAI API (Cloud)"

    EXPORT_TXT = "TXT (Texte brut)"
    EXPORT_SRT = "SRT (Sous-titres)"
    EXPORT_JSON = "JSON (Complet)"

    FASTER_MODELS = ["turbo", "distil-large-v3", "large-v3", "medium", "small", "base"]
    OPENAI_LOCAL_MODELS = ["turbo", "large-v3", "medium", "small", "base"]
    API_MODELS = ["gpt-4o-transcribe-diarize", "gpt-4o-transcribe", "gpt-4o-mini-transcribe"]

    def __init__(self) -> None:
        self.current_engine_type: Optional[str] = None
        self.current_model_name: Optional[str] = None
        self.model_instance: Any = None
        self.batch_instance: Any = None
        self.device = "cuda" if (torch and torch.cuda.is_available()) else "cpu"

    @staticmethod
    def get_available_engines() -> List[str]:
        engines: List[str] = []
        if HAS_FASTER_WHISPER:
            engines.append(TranscriptionEngine.ENGINE_FASTER)
        if HAS_WHISPER:
            engines.append(TranscriptionEngine.ENGINE_OPENAI_LOCAL)
        if HAS_REQUESTS:
            engines.append(TranscriptionEngine.ENGINE_OPENAI_API)
        return engines

    @staticmethod
    def get_models_for_engine(engine_type: str) -> List[str]:
        if engine_type == TranscriptionEngine.ENGINE_FASTER:
            return list(TranscriptionEngine.FASTER_MODELS)
        if engine_type == TranscriptionEngine.ENGINE_OPENAI_LOCAL:
            return list(TranscriptionEngine.OPENAI_LOCAL_MODELS)
        if engine_type == TranscriptionEngine.ENGINE_OPENAI_API:
            return list(TranscriptionEngine.API_MODELS)
        return []

    @staticmethod
    def get_export_formats_for(engine_type: str, model_name: str) -> List[str]:
        if engine_type == TranscriptionEngine.ENGINE_OPENAI_API and model_name in {"gpt-4o-transcribe", "gpt-4o-mini-transcribe"}:
            return [TranscriptionEngine.EXPORT_TXT, TranscriptionEngine.EXPORT_JSON]
        return [TranscriptionEngine.EXPORT_TXT, TranscriptionEngine.EXPORT_SRT, TranscriptionEngine.EXPORT_JSON]

    def load_model(self, engine_type: str, model_name: str, callback_log: Callable[[str], None]) -> None:
        if engine_type == self.ENGINE_OPENAI_API:
            self.current_engine_type = engine_type
            self.current_model_name = model_name
            self.model_instance = None
            self.batch_instance = None
            callback_log(f"Mode cloud pret: {model_name}")
            return

        if (
            self.model_instance is not None
            and self.current_engine_type == engine_type
            and self.current_model_name == model_name
        ):
            return

        callback_log(f"Chargement du modele: {model_name} ({engine_type})...")

        self.model_instance = None
        self.batch_instance = None
        if self.device == "cuda" and torch:
            torch.cuda.empty_cache()

        if engine_type == self.ENGINE_FASTER:
            compute_type = "float16" if self.device == "cuda" else "int8"
            self.model_instance = WhisperModel(model_name, device=self.device, compute_type=compute_type)
            if HAS_BATCHED_FASTER and BatchedInferencePipeline is not None:
                self.batch_instance = BatchedInferencePipeline(model=self.model_instance)
            callback_log(f"Faster-Whisper pret sur {self.device.upper()} ({compute_type}).")
        elif engine_type == self.ENGINE_OPENAI_LOCAL:
            self.model_instance = whisper.load_model(model_name, device=self.device)
            callback_log(f"OpenAI Whisper local pret sur {self.device.upper()}.")
        else:
            raise ValueError(f"Moteur inconnu: {engine_type}")

        self.current_engine_type = engine_type
        self.current_model_name = model_name

    def transcribe(self, filepath: str, language: str, callback_log: Callable[[str], None]) -> Dict[str, Any]:
        callback_log(f"Analyse de: {os.path.basename(filepath)}")

        if self.current_engine_type == self.ENGINE_FASTER:
            return self._transcribe_faster(filepath, language, callback_log)
        if self.current_engine_type == self.ENGINE_OPENAI_LOCAL:
            return self._transcribe_openai_local(filepath, language, callback_log)
        if self.current_engine_type == self.ENGINE_OPENAI_API:
            return self._transcribe_openai_api(filepath, language, callback_log)

        raise RuntimeError("Aucun moteur de transcription n'est charge.")

    def _transcribe_faster(self, filepath: str, language: str, callback_log: Callable[[str], None]) -> Dict[str, Any]:
        language_arg = None if language == "auto" else language
        options: Dict[str, Any] = {"language": language_arg, "beam_size": 5}

        if self.current_model_name == "distil-large-v3":
            options["condition_on_previous_text"] = False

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

        normalized_segments: List[Dict[str, Any]] = []
        for seg in segments:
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

        return {
            "engine": self.current_engine_type,
            "model": self.current_model_name,
            "text": build_transcript_text(normalized_segments),
            "segments": normalized_segments,
            "has_timestamps": True,
            "raw": None,
        }

    def _transcribe_openai_local(self, filepath: str, language: str, callback_log: Callable[[str], None]) -> Dict[str, Any]:
        language_arg = None if language == "auto" else language
        result = self.model_instance.transcribe(filepath, language=language_arg, fp16=(self.device == "cuda"))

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

        return {
            "engine": self.current_engine_type,
            "model": self.current_model_name,
            "text": str(result.get("text", "")).strip() or build_transcript_text(normalized_segments),
            "segments": normalized_segments,
            "has_timestamps": True,
            "raw": result,
        }

    def _transcribe_openai_api(self, filepath: str, language: str, callback_log: Callable[[str], None]) -> Dict[str, Any]:
        if not HAS_REQUESTS or requests is None:
            raise RuntimeError("Le paquet 'requests' est requis pour le moteur OpenAI API.")

        api_key = os.environ.get("OPENAI_API_KEY", "").strip()
        if not api_key:
            raise ValueError("OPENAI_API_KEY est manquant. Definissez cette variable d'environnement pour utiliser le mode cloud.")

        upload_path, cleanup = self._prepare_api_upload(filepath, callback_log)
        try:
            callback_log(f"Envoi vers l'API OpenAI: {self.current_model_name}")
            mime_type = mimetypes.guess_type(upload_path)[0] or "application/octet-stream"
            request_data: Dict[str, Any] = {"model": self.current_model_name}
            if language != "auto":
                request_data["language"] = language

            if self.current_model_name == "gpt-4o-transcribe-diarize":
                request_data["response_format"] = "diarized_json"
                request_data["chunking_strategy"] = "auto"
            else:
                request_data["response_format"] = "json"

            with open(upload_path, "rb") as audio_file:
                response = requests.post(
                    "https://api.openai.com/v1/audio/transcriptions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    data=request_data,
                    files={"file": (os.path.basename(upload_path), audio_file, mime_type)},
                    timeout=1800,
                )

            if not response.ok:
                detail = response.text.strip()
                raise RuntimeError(f"Erreur API OpenAI ({response.status_code}): {detail}")

            payload = response.json()

            if self.current_model_name == "gpt-4o-transcribe-diarize":
                normalized_segments: List[Dict[str, Any]] = []
                for seg in payload.get("segments", []):
                    if seg.get("type") != "transcript.text.segment":
                        continue
                    text = str(seg.get("text", "")).strip()
                    if not text:
                        continue
                    normalized_segments.append(
                        {
                            "start": float(seg.get("start", 0.0)),
                            "end": float(seg.get("end", 0.0)),
                            "text": text,
                            "speaker": seg.get("speaker"),
                        }
                    )

                callback_log("Transcription cloud terminee avec diarisation integree.")
                return {
                    "engine": self.current_engine_type,
                    "model": self.current_model_name,
                    "text": str(payload.get("text", "")).strip() or build_transcript_text(normalized_segments),
                    "segments": normalized_segments,
                    "has_timestamps": True,
                    "raw": payload,
                }

            callback_log("Transcription cloud terminee.")
            return {
                "engine": self.current_engine_type,
                "model": self.current_model_name,
                "text": str(payload.get("text", "")).strip(),
                "segments": [],
                "has_timestamps": False,
                "raw": payload,
            }
        finally:
            if cleanup is not None:
                cleanup()

    def _prepare_api_upload(
        self, filepath: str, callback_log: Callable[[str], None]
    ) -> Tuple[str, Optional[Callable[[], None]]]:
        extension = os.path.splitext(filepath)[1].lower()
        file_size = os.path.getsize(filepath)
        ffmpeg_path = shutil.which("ffmpeg")
        ffprobe_path = shutil.which("ffprobe")

        if extension in API_SUPPORTED_EXTENSIONS and file_size <= API_MAX_FILE_BYTES:
            return filepath, None

        if not ffmpeg_path:
            raise RuntimeError("ffmpeg est requis pour compresser un fichier destine a l'API OpenAI.")

        callback_log("Preparation du fichier pour l'API OpenAI (< 25 MB)...")

        duration_seconds = self._probe_duration_seconds(filepath, ffprobe_path)
        bitrate_kbps = self._compute_target_bitrate_kbps(duration_seconds)

        temp_dir = tempfile.mkdtemp(prefix="transcript_v9_")
        base_name = os.path.splitext(os.path.basename(filepath))[0]
        compressed_path = os.path.join(temp_dir, f"{base_name}_api.m4a")

        command = [
            ffmpeg_path,
            "-y",
            "-i",
            filepath,
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "aac",
            "-b:a",
            f"{bitrate_kbps}k",
            compressed_path,
        ]

        completed = subprocess.run(command, capture_output=True, text=True, check=False)
        if completed.returncode != 0 or not os.path.exists(compressed_path):
            shutil.rmtree(temp_dir, ignore_errors=True)
            raise RuntimeError(f"Echec ffmpeg pendant la compression API: {completed.stderr.strip()}")

        compressed_size = os.path.getsize(compressed_path)
        if compressed_size > API_MAX_FILE_BYTES:
            shutil.rmtree(temp_dir, ignore_errors=True)
            raise RuntimeError(
                "Le fichier reste au-dessus de 25 MB apres compression. "
                "Essayez un fichier plus court ou decoupez l'audio."
            )

        callback_log(
            f"Fichier recompresse pour l'API: {compressed_size / (1024 * 1024):.1f} MB "
            f"({bitrate_kbps} kbps mono/16 kHz)."
        )
        return compressed_path, lambda: shutil.rmtree(temp_dir, ignore_errors=True)

    @staticmethod
    def _probe_duration_seconds(filepath: str, ffprobe_path: Optional[str]) -> float:
        if not ffprobe_path:
            return 0.0

        command = [
            ffprobe_path,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            filepath,
        ]
        completed = subprocess.run(command, capture_output=True, text=True, check=False)
        if completed.returncode != 0:
            return 0.0
        try:
            return float(completed.stdout.strip())
        except (TypeError, ValueError):
            return 0.0

    @staticmethod
    def _compute_target_bitrate_kbps(duration_seconds: float) -> int:
        if duration_seconds <= 0:
            return 48

        usable_bits = API_SAFE_TARGET_BYTES * 8
        target_bps = usable_bits / duration_seconds
        # Keep bitrate in a realistic range for speech while staying under API limits.
        bounded_bps = min(128_000, max(16_000, int(math.floor(target_bps * 0.92))))
        return max(16, min(128, int(bounded_bps / 1000)))

    def export_file(self, result: Dict[str, Any], filepath: str, format_type: str) -> None:
        base_path = os.path.splitext(filepath)[0]
        segments = result.get("segments", []) or []

        if self.EXPORT_TXT in format_type:
            with open(f"{base_path}.txt", "w", encoding="utf-8") as file_obj:
                if segments:
                    for seg in segments:
                        speaker = seg.get("speaker")
                        prefix = f"[{speaker}] " if speaker else ""
                        file_obj.write(f"{prefix}{seg.get('text', '').strip()}\n")
                else:
                    text = str(result.get("text", "")).strip()
                    if text:
                        file_obj.write(f"{text}\n")

        elif self.EXPORT_SRT in format_type:
            if not segments or not result.get("has_timestamps"):
                raise ValueError("Le format SRT requiert des segments horodates.")

            with open(f"{base_path}.srt", "w", encoding="utf-8") as file_obj:
                for index, seg in enumerate(segments, start=1):
                    start = format_timestamp(float(seg.get("start", 0.0)), separator=",")
                    end = format_timestamp(float(seg.get("end", 0.0)), separator=",")
                    speaker = seg.get("speaker")
                    prefix = f"{speaker}: " if speaker else ""
                    text = str(seg.get("text", "")).strip()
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


class ModernApp(ctk.CTk):
    PRESET_FAST = "Rapide"
    PRESET_BALANCED = "Equilibre"
    PRESET_ACCURACY = "Precision"
    PRESET_MANUAL = "Manuel"

    def __init__(self) -> None:
        super().__init__()

        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")

        self.title("Whisper Pro Transcriber v9.1")
        self.geometry("980x760")

        self.backend = TranscriptionEngine()
        self.config_data = ConfigManager.load()
        self.files_to_process: List[str] = []
        self.is_syncing_controls = False

        self.setup_ui()
        self.initialize_state()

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
            values=self.backend.get_available_engines() or [self.backend.ENGINE_OPENAI_API],
            command=self.on_engine_change,
        )
        self.cb_engine.set(self.config_data["engine"])
        self.cb_engine.grid(row=0, column=3, padx=10, pady=10)

        ctk.CTkLabel(self.frame_config, text="Modele:", font=("Roboto", 12, "bold")).grid(row=0, column=4, padx=10)
        self.cb_model = ctk.CTkComboBox(self.frame_config, width=180, values=["turbo"], command=self.on_model_change)
        self.cb_model.set(self.config_data["model_size"])
        self.cb_model.grid(row=0, column=5, padx=10)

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

        self.lbl_hint = ctk.CTkLabel(
            self.frame_config,
            text="",
            anchor="w",
            justify="left",
            text_color="#6B7280",
            font=("Consolas", 11),
        )
        self.lbl_hint.grid(row=2, column=0, columnspan=6, sticky="we", padx=12, pady=(0, 8))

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

        self.progress_bar = ctk.CTkProgressBar(self.frame_log, mode="indeterminate")
        self.progress_bar.pack(fill="x", padx=5, pady=(0, 5))
        self.progress_bar.set(0)

        self.btn_run = ctk.CTkButton(
            self,
            text="LANCER LA TRANSCRIPTION",
            command=self.start_thread,
            height=52,
            font=("Roboto", 16, "bold"),
        )
        self.btn_run.pack(fill="x", padx=30, pady=(0, 20))

    def log(self, message: str) -> None:
        timestamp = datetime.datetime.now().strftime("%H:%M:%S")
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", f"[{timestamp}] {message}\n")
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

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
        available_engines = self.backend.get_available_engines() or [self.backend.ENGINE_OPENAI_API]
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
        has_api_key = bool(os.environ.get("OPENAI_API_KEY", "").strip())
        candidates: List[Tuple[str, str]] = []

        if preset == self.PRESET_FAST:
            candidates = [
                (self.backend.ENGINE_FASTER, "turbo"),
                (self.backend.ENGINE_OPENAI_LOCAL, "turbo"),
                (self.backend.ENGINE_OPENAI_API, "gpt-4o-mini-transcribe"),
            ]
        elif preset == self.PRESET_BALANCED:
            candidates = [
                (self.backend.ENGINE_FASTER, "distil-large-v3"),
                (self.backend.ENGINE_FASTER, "large-v3"),
                (self.backend.ENGINE_OPENAI_LOCAL, "large-v3"),
                (self.backend.ENGINE_OPENAI_API, "gpt-4o-transcribe"),
            ]
        elif preset == self.PRESET_ACCURACY:
            if has_api_key:
                candidates.append((self.backend.ENGINE_OPENAI_API, "gpt-4o-transcribe-diarize"))
            candidates.extend(
                [
                    (self.backend.ENGINE_OPENAI_LOCAL, "large-v3"),
                    (self.backend.ENGINE_FASTER, "large-v3"),
                    (self.backend.ENGINE_FASTER, "distil-large-v3"),
                    (self.backend.ENGINE_OPENAI_API, "gpt-4o-transcribe-diarize"),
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
            self.cb_engine.configure(values=self.backend.get_available_engines() or [self.backend.ENGINE_OPENAI_API])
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
        if not available_engines:
            available_engines = [self.backend.ENGINE_OPENAI_API]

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

        if preset == self.PRESET_FAST:
            preset_text = f"Preset Rapide -> {engine} + {model}."
        elif preset == self.PRESET_BALANCED:
            preset_text = f"Preset Equilibre -> {engine} + {model}."
        elif preset == self.PRESET_ACCURACY:
            preset_text = f"Preset Precision -> {engine} + {model}."
        else:
            preset_text = f"Mode Manuel -> {engine} + {model}."

        if engine == self.backend.ENGINE_FASTER:
            device_text = self.backend.device.upper()
            extra = "batched + VAD" if HAS_BATCHED_FASTER else "VAD"
            self.lbl_hint.configure(
                text=(
                    f"{preset_text} Mode local rapide. Device: {device_text}. "
                    f"Le modele 'turbo' est le meilleur gain de vitesse actuel. Traitement {extra}."
                )
            )
        elif engine == self.backend.ENGINE_OPENAI_LOCAL:
            self.lbl_hint.configure(
                text=(
                    f"{preset_text} Mode local OpenAI Whisper. Compatibilite maximale, "
                    "mais souvent plus lent que Faster-Whisper sur CPU."
                )
            )
        else:
            if model == "gpt-4o-transcribe-diarize":
                self.lbl_hint.configure(
                    text=(
                        f"{preset_text} Mode cloud OpenAI. Necessite OPENAI_API_KEY. "
                        "Ce modele renvoie des segments horodates avec speakers et permet le SRT."
                    )
                )
            else:
                self.lbl_hint.configure(
                    text=(
                        f"{preset_text} Mode cloud OpenAI. Necessite OPENAI_API_KEY. "
                        "Ces modeles sont tres precis mais ne renvoient pas de SRT via cette API."
                    )
                )

    def save_settings(self) -> None:
        ConfigManager.save(
            {
                "preset": self.cb_preset.get(),
                "engine": self.cb_engine.get(),
                "model_size": self.cb_model.get(),
                "language": self.cb_lang.get(),
                "export_format": self.cb_format.get(),
            }
        )

    def start_thread(self) -> None:
        if not self.files_to_process:
            messagebox.showwarning("Attention", "Aucun fichier selectionne.")
            return

        if self.cb_engine.get() == self.backend.ENGINE_OPENAI_API and not os.environ.get("OPENAI_API_KEY", "").strip():
            messagebox.showwarning("API OpenAI", "Le moteur cloud requiert la variable d'environnement OPENAI_API_KEY.")
            return

        self.save_settings()

        self.btn_run.configure(state="disabled", text="Traitement en cours...")
        self.btn_add.configure(state="disabled")
        self.btn_clear.configure(state="disabled")
        self.progress_bar.start()

        threading.Thread(target=self.process_files, daemon=True).start()

    def process_files(self) -> None:
        engine_choice = self.cb_engine.get()
        model_choice = self.cb_model.get()
        lang_choice = self.cb_lang.get()
        format_choice = self.cb_format.get()

        try:
            self.backend.load_model(engine_choice, model_choice, self.log)

            for index, filepath in enumerate(self.files_to_process, start=1):
                self.log(f"--- Fichier {index}/{len(self.files_to_process)} ---")
                try:
                    start_time = time.time()
                    result = self.backend.transcribe(filepath, lang_choice, self.log)
                    self.backend.export_file(result, filepath, format_choice)
                    elapsed = time.time() - start_time
                    self.log(f"Termine en {elapsed:.2f}s.")
                except Exception as exc:
                    self.log(f"Erreur sur {os.path.basename(filepath)}: {exc}")

            self.log("Toutes les transcriptions sont terminees.")
            messagebox.showinfo("Succes", "Transcriptions terminees avec succes.")

        except Exception as exc:
            self.log(f"Erreur critique: {exc}")
            messagebox.showerror("Erreur", str(exc))

        finally:
            self.progress_bar.stop()
            self.btn_run.configure(state="normal", text="LANCER LA TRANSCRIPTION")
            self.btn_add.configure(state="normal")
            self.btn_clear.configure(state="normal")


if __name__ == "__main__":
    app = ModernApp()
    app.mainloop()
