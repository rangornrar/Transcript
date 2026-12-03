import os
import time
import json
import threading
import datetime
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import List, Dict, Any

# --- IMPORT UI MODERNE ---
try:
    import customtkinter as ctk
except ImportError:
    print("❌ Error: 'customtkinter' missing. Install with 'pip install customtkinter'")
    import tkinter as ctk 

# --- IMPORTS MOTEURS & DIARIZATION ---
try:
    import torch
except ImportError:
    torch = None

# Whisper Engines
HAS_WHISPER = False
try:
    import whisper
    HAS_WHISPER = True
except ImportError:
    pass

HAS_FASTER_WHISPER = False
try:
    from faster_whisper import WhisperModel
    HAS_FASTER_WHISPER = True
except ImportError:
    pass

# Pyannote (Diarization)
HAS_PYANNOTE = False
try:
    from pyannote.audio import Pipeline
    HAS_PYANNOTE = True
except ImportError:
    pass


# --- CONFIGURATION MANAGER ---

class ConfigManager:
    FILE_NAME = "settings.json"
    
    DEFAULT_CONFIG = {
        "engine": "Faster-Whisper (Fast)" if HAS_FASTER_WHISPER else "OpenAI Whisper",
        "model_size": "base",
        "language": "fr",
        "export_format": "SRT (Subtitles)",
        "hf_token": "",
        "use_diarization": False
    }

    @staticmethod
    def load():
        if os.path.exists(ConfigManager.FILE_NAME):
            try:
                with open(ConfigManager.FILE_NAME, "r") as f:
                    return {**ConfigManager.DEFAULT_CONFIG, **json.load(f)}
            except:
                pass
        return ConfigManager.DEFAULT_CONFIG

    @staticmethod
    def save(config: dict):
        with open(ConfigManager.FILE_NAME, "w") as f:
            json.dump(config, f, indent=4)

def format_timestamp(seconds: float, separator=",") -> str:
    td = datetime.timedelta(seconds=seconds)
    total_seconds = int(td.total_seconds())
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    secs = total_seconds % 60
    millis = int((seconds - total_seconds) * 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{separator}{millis:03d}"


# --- BACKEND TRANSCRIPTION & DIARIZATION ---

class TranscriptionEngine:
    ENGINE_OPENAI = "OpenAI Whisper"
    ENGINE_FASTER = "Faster-Whisper (Fast)"

    def __init__(self):
        self.current_engine_type = None
        self.model_instance = None
        self.diarization_pipeline = None
        self.device = "cuda" if (torch and torch.cuda.is_available()) else "cpu"

    def load_model(self, engine_type: str, model_name: str, callback_log):
        if (self.model_instance is None or self.current_engine_type != engine_type):
            callback_log(f"🔄 Loading Whisper Model: {model_name} ({engine_type})...")
            
            if self.device == "cuda":
                torch.cuda.empty_cache()

            if engine_type == self.ENGINE_FASTER:
                compute_type = "float16" if self.device == "cuda" else "int8"
                self.model_instance = WhisperModel(model_name, device=self.device, compute_type=compute_type)
            
            elif engine_type == self.ENGINE_OPENAI:
                self.model_instance = whisper.load_model(model_name, device=self.device)
            
            self.current_engine_type = engine_type
            callback_log(f"✅ Whisper Ready on {self.device.upper()}.")

    def load_diarization(self, hf_token: str, callback_log):
        if not HAS_PYANNOTE:
            raise ImportError("pyannote.audio is not installed.")
        if not hf_token:
            raise ValueError("Hugging Face Token is missing.")

        callback_log("🔄 Loading Diarization Pipeline (pyannote)...")
        try:
            # CORRECTION ICI : on utilise 'token=' au lieu de 'use_auth_token='
            self.diarization_pipeline = Pipeline.from_pretrained(
                "pyannote/speaker-diarization-3.1",
                token=hf_token  
            ).to(torch.device(self.device))
            
            callback_log("✅ Diarization Ready.")
        except Exception as e:
            raise RuntimeError(f"Failed to load Pyannote: {e}. Check your Token and Internet.")

    def transcribe(self, filepath: str, language: str, callback_log, callback_progress=None) -> List[Dict]:
        callback_log(f"🎤 Transcribing: {os.path.basename(filepath)}...")
        segments_data = []
        lang_arg = None if language == "auto" else language

        # --- FASTER WHISPER (AVEC PROGRESSION) ---
        if self.current_engine_type == self.ENGINE_FASTER:
            segments, info = self.model_instance.transcribe(filepath, language=lang_arg, beam_size=5)
            
            total_duration = info.duration
            if info.language_probability > 0.5:
                callback_log(f"🌍 Language detected: {info.language.upper()} (Duration: {total_duration:.1f}s)")
            
            # Boucle sur les segments (Générateur)
            for seg in segments:
                segments_data.append({"start": seg.start, "end": seg.end, "text": seg.text.strip(), "speaker": None})
                
                # Mise à jour progression
                if callback_progress and total_duration > 0:
                    percent = min(seg.end / total_duration, 1.0)
                    callback_progress(percent, f"Transcription: {int(percent*100)}%")

        # --- OPENAI WHISPER (PROGRESSION LIMITÉE) ---
        elif self.current_engine_type == self.ENGINE_OPENAI:
            if callback_progress: callback_progress(0.1, "Processing (Please wait)...")
            result = self.model_instance.transcribe(filepath, language=lang_arg, fp16=(self.device=="cuda"))
            
            for seg in result.get("segments", []):
                segments_data.append({"start": seg["start"], "end": seg["end"], "text": seg["text"].strip(), "speaker": None})
            
            if callback_progress: callback_progress(1.0, "Transcription Done.")
        
        return segments_data

    def run_diarization_process(self, filepath: str, segments: List[Dict], callback_log, callback_progress=None):
        """Exécute la diarisation."""
        if callback_progress: callback_progress(0, "Analyzing Speakers (Wait)...")
        callback_log("👥 Analyzing Speakers (Diarization)... This can be long.")
        
        # Pyannote ne donne pas de callback de progression facile, on passe en mode indéterminé visuellement
        if callback_progress: callback_progress(-1, "Diarization in progress...") 

        diarization = self.diarization_pipeline(filepath)
        
        # Fusion des données
        new_segments = []
        for i, seg in enumerate(segments):
            start, end = seg["start"], seg["end"]
            
            # Récupère les speakers actifs durant ce segment
            speakers_overlap = diarization.crop(click=False, segment=None, start=start, end=end)
            
            # Trouve le speaker dominant
            speaker_counts = {}
            for turn, _, speaker in diarization.itertracks(yield_label=True):
                seg_overlap_start = max(start, turn.start)
                seg_overlap_end = min(end, turn.end)
                duration = seg_overlap_end - seg_overlap_start
                if duration > 0:
                    speaker_counts[speaker] = speaker_counts.get(speaker, 0) + duration

            best_speaker = "Unknown"
            if speaker_counts:
                best_speaker = max(speaker_counts, key=speaker_counts.get)
                best_speaker = best_speaker.replace("SPEAKER_", "Speaker ")

            seg["speaker"] = best_speaker
            new_segments.append(seg)
            
        return new_segments

    def export_file(self, segments: List[Dict], filepath: str, format_type: str):
        base_path = os.path.splitext(filepath)[0]
        
        if "TXT" in format_type:
            with open(f"{base_path}.txt", "w", encoding="utf-8") as f:
                for seg in segments:
                    spk = f"[{seg['speaker']}] " if seg.get('speaker') else ""
                    f.write(f"{spk}{seg['text']}\n")

        elif "SRT" in format_type:
            with open(f"{base_path}.srt", "w", encoding="utf-8") as f:
                for i, seg in enumerate(segments):
                    start = format_timestamp(seg['start'], separator=",")
                    end = format_timestamp(seg['end'], separator=",")
                    spk = f"<font color='#00ff00'>{seg['speaker']}:</font> " if seg.get('speaker') else ""
                    f.write(f"{i+1}\n{start} --> {end}\n{spk}{seg['text']}\n\n")

        elif "JSON" in format_type:
            with open(f"{base_path}.json", "w", encoding="utf-8") as f:
                json.dump(segments, f, indent=4, ensure_ascii=False)

# --- UI MODERNE ---

class ModernApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")
        self.title("🎙️ Whisper Pro + Diarization (Progress)")
        self.geometry("950x800")
        
        self.backend = TranscriptionEngine()
        self.config = ConfigManager.load()
        self.files_to_process = []
        self.setup_ui()

    def setup_ui(self):
        # 1. SETTINGS FRAME
        self.frame_config = ctk.CTkFrame(self)
        self.frame_config.pack(fill="x", padx=15, pady=15)

        # Config Rows... (Identique à avant)
        ctk.CTkLabel(self.frame_config, text="Engine:").grid(row=0, column=0, padx=10, pady=5)
        self.cb_engine = ctk.CTkComboBox(self.frame_config, values=[self.backend.ENGINE_FASTER, self.backend.ENGINE_OPENAI])
        self.cb_engine.set(self.config["engine"])
        self.cb_engine.grid(row=0, column=1, padx=10)

        ctk.CTkLabel(self.frame_config, text="Model:").grid(row=0, column=2, padx=10)
        self.cb_model = ctk.CTkComboBox(self.frame_config, width=100, values=["base", "small", "medium", "large-v3"])
        self.cb_model.set(self.config["model_size"])
        self.cb_model.grid(row=0, column=3, padx=10)

        ctk.CTkLabel(self.frame_config, text="Lang:").grid(row=0, column=4, padx=10)
        self.cb_lang = ctk.CTkComboBox(self.frame_config, width=70, values=["auto", "fr", "en", "es"])
        self.cb_lang.set(self.config["language"])
        self.cb_lang.grid(row=0, column=5, padx=10)

        ctk.CTkLabel(self.frame_config, text="Format:").grid(row=1, column=0, padx=10, pady=10)
        self.cb_format = ctk.CTkComboBox(self.frame_config, values=["TXT", "SRT", "JSON"])
        self.cb_format.set(self.config["export_format"])
        self.cb_format.grid(row=1, column=1, padx=10)

        ctk.CTkLabel(self.frame_config, text="HF Token:").grid(row=1, column=2, padx=10)
        self.entry_token = ctk.CTkEntry(self.frame_config, width=200, placeholder_text="hf_xxxxxxxx")
        self.entry_token.insert(0, self.config.get("hf_token", ""))
        self.entry_token.grid(row=1, column=3, columnspan=2, padx=10, sticky="ew")

        self.switch_dia = ctk.CTkSwitch(self.frame_config, text="Enable Diarization (Identify Speakers)")
        if self.config.get("use_diarization"): self.switch_dia.select()
        self.switch_dia.grid(row=2, column=0, columnspan=3, padx=10, pady=10, sticky="w")
        
        if not HAS_PYANNOTE:
            self.switch_dia.configure(state="disabled", text="Diarization disabled (missing pyannote)")

        # 2. FILES AREA
        self.frame_files = ctk.CTkFrame(self)
        self.frame_files.pack(fill="both", expand=True, padx=15, pady=(0, 15))

        self.lbl_files = ctk.CTkLabel(self.frame_files, text="Files Queue (0)")
        self.lbl_files.pack(pady=5)

        self.txt_files = ctk.CTkTextbox(self.frame_files, state="disabled", height=150)
        self.txt_files.pack(fill="both", expand=True, padx=10, pady=5)

        btn_box = ctk.CTkFrame(self.frame_files, fg_color="transparent")
        btn_box.pack(fill="x", pady=5)
        
        ctk.CTkButton(btn_box, text="+ Add Files", command=self.add_files, fg_color="#2CC985").pack(side="left", padx=10)
        ctk.CTkButton(btn_box, text="Clear", command=self.clear_files, fg_color="#E74C3C").pack(side="right", padx=10)

        # 3. LOGS & PROGRESS
        self.frame_status = ctk.CTkFrame(self)
        self.frame_status.pack(fill="x", padx=15, pady=(0, 5))

        self.txt_log = ctk.CTkTextbox(self.frame_status, state="disabled", height=100, font=("Consolas", 11))
        self.txt_log.pack(fill="x", padx=5, pady=5)

        # Label de progression (texte %)
        self.lbl_progress = ctk.CTkLabel(self.frame_status, text="Ready", font=("Roboto", 12))
        self.lbl_progress.pack(pady=(5, 0))

        self.progress_bar = ctk.CTkProgressBar(self.frame_status)
        self.progress_bar.pack(fill="x", padx=5, pady=5)
        self.progress_bar.set(0)

        # 4. RUN BUTTON
        self.btn_run = ctk.CTkButton(self, text="START PROCESSING", command=self.start_thread, height=50, font=("Arial", 16, "bold"))
        self.btn_run.pack(fill="x", padx=30, pady=(0, 20))

    # --- UI HELPERS ---
    def update_progress_ui(self, percent: float, text: str):
        """Met à jour la barre et le texte depuis le thread principal"""
        if percent < 0:
            self.progress_bar.configure(mode="indeterminate")
            self.progress_bar.start()
        else:
            self.progress_bar.configure(mode="determinate")
            self.progress_bar.stop()
            self.progress_bar.set(percent)
        
        self.lbl_progress.configure(text=text)

    def log(self, msg):
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", f"[{ts}] {msg}\n")
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    def add_files(self):
        files = filedialog.askopenfilenames()
        if files:
            for f in files:
                if f not in self.files_to_process:
                    self.files_to_process.append(f)
            self.refresh_list()

    def clear_files(self):
        self.files_to_process = []
        self.refresh_list()

    def refresh_list(self):
        self.txt_files.configure(state="normal")
        self.txt_files.delete("1.0", "end")
        for f in self.files_to_process:
            self.txt_files.insert("end", f"📄 {os.path.basename(f)}\n")
        self.txt_files.configure(state="disabled")
        self.lbl_files.configure(text=f"Files Queue ({len(self.files_to_process)})")

    def start_thread(self):
        if not self.files_to_process: return
        
        conf = {
            "engine": self.cb_engine.get(),
            "model_size": self.cb_model.get(),
            "language": self.cb_lang.get(),
            "export_format": self.cb_format.get(),
            "hf_token": self.entry_token.get().strip(),
            "use_diarization": bool(self.switch_dia.get())
        }
        ConfigManager.save(conf)
        
        self.btn_run.configure(state="disabled", text="Processing...")
        threading.Thread(target=self.process_files, args=(conf,), daemon=True).start()

    def process_files(self, conf):
        try:
            # Load Models
            self.backend.load_model(conf["engine"], conf["model_size"], self.log)
            use_dia = conf["use_diarization"]
            if use_dia:
                try:
                    self.backend.load_diarization(conf["hf_token"], self.log)
                except Exception as e:
                    self.log(f"⚠️ Diarization error: {e}")
                    use_dia = False

            # Processing Loop
            for i, filepath in enumerate(self.files_to_process):
                self.log(f"--- Processing {i+1}/{len(self.files_to_process)} ---")
                
                # Callback pour mettre à jour la barre depuis le thread
                def progress_callback(pct, txt):
                    # On utilise after pour thread-safety avec Tkinter
                    self.after(0, lambda: self.update_progress_ui(pct, txt))

                try:
                    # 1. Transcribe (met à jour la barre 0 -> 100%)
                    segments = self.backend.transcribe(filepath, conf["language"], self.log, progress_callback)
                    
                    # 2. Diarization (Barre indéterminée car durée inconnue)
                    if use_dia:
                        segments = self.backend.run_diarization_process(filepath, segments, self.log, progress_callback)
                    
                    # 3. Export
                    self.backend.export_file(segments, filepath, conf["export_format"])
                    self.after(0, lambda: self.update_progress_ui(1.0, "Done."))
                    self.log("✅ Finished.")
                
                except Exception as e:
                    self.log(f"❌ Error: {e}")

            messagebox.showinfo("Success", "All tasks completed.")

        except Exception as e:
            self.log(f"🔥 Critical Error: {e}")
        finally:
            self.after(0, lambda: self.update_progress_ui(0, "Ready"))
            self.btn_run.configure(state="normal", text="START PROCESSING")

if __name__ == "__main__":
    app = ModernApp()
    app.mainloop()