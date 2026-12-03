import datetime
import gc
import glob
import json
import os
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
import tkinter as tk
import unicodedata
import warnings
from dataclasses import dataclass, field
from tkinter import filedialog, messagebox
from typing import Any, Callable, Dict, List, Optional, Tuple

LOG_FILE_NAME = "transcript_v9_5.log"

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
AUDIO_ENHANCEMENT_AUTO = "Auto (prudent)"
AUDIO_ENHANCEMENT_DIFFICULT = "Voix difficile"
AUDIO_ENHANCEMENT_ALWAYS = "Toujours"
AUDIO_ENHANCEMENT_CHOICES = [
    AUDIO_ENHANCEMENT_AUTO,
    AUDIO_ENHANCEMENT_DIFFICULT,
    AUDIO_ENHANCEMENT_ALWAYS,
    AUDIO_ENHANCEMENT_OFF,
]

OLD_AUDIO_ENHANCEMENT_AUTO = "Auto (si qualite faible)"

STOP_WORDS = {
    "a",
    "afin",
    "alors",
    "apres",
    "au",
    "aucune",
    "aucun",
    "autre",
    "aux",
    "avec",
    "bien",
    "bonjour",
    "car",
    "ce",
    "cela",
    "ces",
    "cet",
    "cette",
    "chez",
    "comme",
    "comment",
    "dans",
    "de",
    "des",
    "du",
    "elle",
    "elles",
    "en",
    "entre",
    "est",
    "et",
    "eu",
    "il",
    "ils",
    "je",
    "la",
    "le",
    "les",
    "leur",
    "leurs",
    "mais",
    "merci",
    "mes",
    "moi",
    "mon",
    "ne",
    "nos",
    "notre",
    "nous",
    "on",
    "ou",
    "par",
    "pas",
    "pour",
    "qu",
    "que",
    "qui",
    "sa",
    "se",
    "ses",
    "si",
    "son",
    "sur",
    "ta",
    "te",
    "tes",
    "toi",
    "ton",
    "tu",
    "un",
    "une",
    "vos",
    "votre",
    "vous",
}

DECISION_PATTERNS = [
    r"\bon decide\b",
    r"\bon a decide\b",
    r"\bdecide\b",
    r"\bvalide\b",
    r"\bvalider\b",
    r"\bretenu\b",
    r"\bon retient\b",
    r"\bon part sur\b",
    r"\bchoisit\b",
    r"\baccord\b",
    r"\btranche\b",
]

ACTION_PATTERNS = [
    r"\bil faut\b",
    r"\bon va\b",
    r"\bnous allons\b",
    r"\bje vais\b",
    r"\btu vas\b",
    r"\bdoit\b",
    r"\baction\b",
    r"\ba faire\b",
    r"\btodo\b",
    r"\benvoyer\b",
    r"\bpreparer\b",
    r"\bplanifier\b",
    r"\brelancer\b",
    r"\bmettre a jour\b",
    r"\bpartager\b",
    r"\bfixer\b",
]

SUPPORTED_UI_LANGUAGES = ("fr", "en", "de", "es")
UI_LANGUAGE_LABELS = {
    "fr": "Français",
    "en": "English",
    "de": "Deutsch",
    "es": "Español",
}

UI_TRANSLATIONS: Dict[str, Dict[str, str]] = {
    "fr": {
        "app_title": "Whisper Pro Transcriber v9.5",
        "settings_title": "Reglages",
        "ui_language": "Interface",
        "advanced_mode": "Mode avance",
        "section_transcription": "Transcription",
        "section_audio": "Qualite audio",
        "section_speakers": "Interlocuteurs",
        "section_output": "Sortie",
        "preset": "Preset",
        "language": "Langue",
        "engine": "Moteur IA",
        "model": "Modele",
        "preprocessing": "Pretraitement",
        "separate_speakers": "Separer les voix",
        "speaker_count": "Nb voix",
        "format": "Format",
        "ignore_existing_outputs": "Ignorer les sorties deja presentes",
        "files_to_process_count": "Fichiers a traiter ({count})",
        "add_media": "+ Ajouter audio/video",
        "clear_list": "Vider la liste",
        "run": "LANCER LA TRANSCRIPTION",
        "run_in_progress": "Traitement en cours...",
        "open_transcription": "Ouvrir la transcription",
        "open_folder": "Ouvrir le dossier",
        "stop": "STOP",
        "waiting": "En attente",
        "preparing": "Preparation...",
        "processing_in_progress": "Traitement en cours",
        "finished": "Termine",
        "stopped": "Arrete",
        "error": "Erreur",
        "success": "Succes",
        "warning": "Attention",
        "open_impossible": "Ouverture impossible",
        "no_file_selected": "Aucun fichier selectionne.",
        "processing_already_running": "Un traitement est deja en cours.",
        "local_processing_started": "Demarrage du traitement local.",
        "stop_requested_log": "Arret demande. Fin du segment ou du fichier en cours...",
        "stop_requested_progress": "Arret demande...",
        "processing_interrupted": "Le traitement a ete interrompu.",
        "processing_finished_success": "Transcriptions locales terminees avec succes.",
        "close_title": "Fermer",
        "close_running_question": "Un traitement est en cours. Voulez-vous demander l'arret puis fermer la fenetre ?",
        "filetype_all": "Tous",
        "execution_prefix": "Execution",
        "preset_fast": "Rapide",
        "preset_balanced": "Equilibre",
        "preset_accuracy": "Precision",
        "preset_manual": "Manuel",
        "audio_mode_auto": "Auto (prudent)",
        "audio_mode_difficult": "Voix difficile",
        "audio_mode_always": "Toujours",
        "audio_mode_off": "Desactive",
        "format_md": "Markdown",
        "format_txt": "TXT (Structure)",
        "format_txt_raw": "TXT (Brut)",
        "format_report": "Compte rendu",
        "format_srt": "SRT (Sous-titres)",
        "format_json": "JSON (Complet)",
        "progress_skipped": "{index}/{total} ignore",
        "progress_done": "{index}/{total} termine",
        "progress_error": "{index}/{total} avec erreur",
        "runtime_audio_analysis": "Analyse qualite audio...",
        "runtime_audio_enhancement": "Amelioration audio...",
        "runtime_transcription_start": "Demarrage de la transcription...",
        "runtime_transcription_percent": "Transcription {percent}",
        "runtime_transcription_done": "Transcription terminee",
        "runtime_file_processing": "Traitement du fichier...",
        "runtime_diarization_load_audio": "Chargement audio diarisation ({device})...",
        "runtime_diarization_embeddings": "Calcul des embeddings interlocuteurs ({device})...",
        "runtime_diarization_clustering": "Clustering des interlocuteurs...",
        "runtime_diarization_assign_text": "Assignation des interlocuteurs au texte...",
        "runtime_diarization_assign": "Assignation des interlocuteurs...",
        "runtime_diarization_done": "Diarisation terminee",
        "summary_counts": "Bilan: {processed} traite(s), {skipped} ignore(s), {failed} erreur(s).",
        "summary_interrupted": "Traitement arrete. Bilan provisoire: {processed} traite(s), {skipped} ignore(s), {failed} erreur(s).",
        "critical_error_summary": "Le traitement s'est arrete sur une erreur critique.",
        "critical_error_log": "Erreur critique: {error}",
        "estimate_title": "Estimation modele et audio",
        "estimate_machine": "Ordre de grandeur sur cette machine: {runtime}",
        "estimate_reference_none": "Reference audio: profil {profile} sans fichier selectionne.",
        "estimate_reference_file": "Reference audio: {name} -> {profile}, score {score}/10, SNR {snr} dB, silence {silence}%.",
        "estimate_reference_unavailable": "Reference audio: analyse indisponible, profil {profile}.",
        "estimate_models_header": "Modeles disponibles (pour 1 h d'audio, mode actuel applique)",
        "estimate_audio_shift": "Audio propre: ~-8% temps / +3 pts qualite. Audio difficile: ~+22% temps / -9 pts qualite.",
        "estimate_selection": "Selection actuelle: {engine} {model}, mode audio {audio_mode}.",
        "estimate_preprocessing_header": "Gains possibles du pretraitement",
        "estimate_preprocessing_line": "- {mode}: +{q_low} a +{q_high} pts, {t_low} a +{t_high}% temps total, trim {trim}, gain ~+{gain} dB, bruit {noise} dB",
        "estimate_profile_clean": "propre",
        "estimate_profile_correct": "correct",
        "estimate_profile_difficult": "difficile",
        "estimate_quality_limited": "limitee",
        "estimate_quality_correct": "correcte",
        "estimate_quality_good": "bonne",
        "estimate_quality_very_good": "tres bonne",
        "estimate_quality_excellent": "excellente",
    },
    "en": {
        "app_title": "Whisper Pro Transcriber v9.5",
        "settings_title": "Settings",
        "ui_language": "Interface",
        "advanced_mode": "Advanced mode",
        "section_transcription": "Transcription",
        "section_audio": "Audio quality",
        "section_speakers": "Speakers",
        "section_output": "Output",
        "preset": "Preset",
        "language": "Language",
        "engine": "AI engine",
        "model": "Model",
        "preprocessing": "Preprocessing",
        "separate_speakers": "Separate speakers",
        "speaker_count": "Speaker count",
        "format": "Format",
        "ignore_existing_outputs": "Skip existing outputs",
        "files_to_process_count": "Files to process ({count})",
        "add_media": "+ Add audio/video",
        "clear_list": "Clear list",
        "run": "START TRANSCRIPTION",
        "run_in_progress": "Processing...",
        "open_transcription": "Open transcript",
        "open_folder": "Open folder",
        "stop": "STOP",
        "waiting": "Waiting",
        "preparing": "Preparing...",
        "processing_in_progress": "Processing",
        "finished": "Done",
        "stopped": "Stopped",
        "error": "Error",
        "success": "Success",
        "warning": "Warning",
        "open_impossible": "Unable to open",
        "no_file_selected": "No file selected.",
        "processing_already_running": "Processing is already running.",
        "local_processing_started": "Local processing started.",
        "stop_requested_log": "Stop requested. The current segment or file will finish first...",
        "stop_requested_progress": "Stop requested...",
        "processing_interrupted": "Processing was interrupted.",
        "processing_finished_success": "Local transcriptions completed successfully.",
        "close_title": "Close",
        "close_running_question": "Processing is still running. Do you want to request stop and then close the window?",
        "filetype_all": "All files",
        "execution_prefix": "Execution",
        "preset_fast": "Fast",
        "preset_balanced": "Balanced",
        "preset_accuracy": "Accurate",
        "preset_manual": "Manual",
        "audio_mode_auto": "Auto (careful)",
        "audio_mode_difficult": "Difficult voice",
        "audio_mode_always": "Always",
        "audio_mode_off": "Disabled",
        "format_md": "Markdown",
        "format_txt": "TXT (Structured)",
        "format_txt_raw": "TXT (Raw)",
        "format_report": "Report",
        "format_srt": "SRT (Subtitles)",
        "format_json": "JSON (Full)",
        "progress_skipped": "{index}/{total} skipped",
        "progress_done": "{index}/{total} done",
        "progress_error": "{index}/{total} error",
        "runtime_audio_analysis": "Analyzing audio quality...",
        "runtime_audio_enhancement": "Enhancing audio...",
        "runtime_transcription_start": "Starting transcription...",
        "runtime_transcription_percent": "Transcription {percent}",
        "runtime_transcription_done": "Transcription complete",
        "runtime_file_processing": "Processing file...",
        "runtime_diarization_load_audio": "Loading diarization audio ({device})...",
        "runtime_diarization_embeddings": "Computing speaker embeddings ({device})...",
        "runtime_diarization_clustering": "Clustering speakers...",
        "runtime_diarization_assign_text": "Assigning speakers to text...",
        "runtime_diarization_assign": "Assigning speakers...",
        "runtime_diarization_done": "Diarization complete",
        "summary_counts": "Summary: {processed} processed, {skipped} skipped, {failed} error(s).",
        "summary_interrupted": "Processing stopped. Interim summary: {processed} processed, {skipped} skipped, {failed} error(s).",
        "critical_error_summary": "Processing stopped because of a critical error.",
        "critical_error_log": "Critical error: {error}",
        "estimate_title": "Model and audio estimate",
        "estimate_machine": "Rough order of magnitude on this machine: {runtime}",
        "estimate_reference_none": "Audio reference: {profile} profile, no file selected.",
        "estimate_reference_file": "Audio reference: {name} -> {profile}, score {score}/10, SNR {snr} dB, silence {silence}%.",
        "estimate_reference_unavailable": "Audio reference: analysis unavailable, {profile} profile.",
        "estimate_models_header": "Available models (for 1 hour of audio, current audio mode applied)",
        "estimate_audio_shift": "Clean audio: about -8% time / +3 quality pts. Difficult audio: about +22% time / -9 quality pts.",
        "estimate_selection": "Current selection: {engine} {model}, audio mode {audio_mode}.",
        "estimate_preprocessing_header": "Possible preprocessing gains",
        "estimate_preprocessing_line": "- {mode}: +{q_low} to +{q_high} pts, {t_low} to +{t_high}% total time, trim {trim}, gain ~+{gain} dB, noise {noise} dB",
        "estimate_profile_clean": "clean",
        "estimate_profile_correct": "balanced",
        "estimate_profile_difficult": "difficult",
        "estimate_quality_limited": "limited",
        "estimate_quality_correct": "fair",
        "estimate_quality_good": "good",
        "estimate_quality_very_good": "very good",
        "estimate_quality_excellent": "excellent",
    },
    "de": {
        "app_title": "Whisper Pro Transcriber v9.5",
        "settings_title": "Einstellungen",
        "ui_language": "Sprache",
        "advanced_mode": "Expertenmodus",
        "section_transcription": "Transkription",
        "section_audio": "Audioqualitat",
        "section_speakers": "Sprecher",
        "section_output": "Ausgabe",
        "preset": "Voreinstellung",
        "language": "Sprache",
        "engine": "KI-Engine",
        "model": "Modell",
        "preprocessing": "Vorverarbeitung",
        "separate_speakers": "Stimmen trennen",
        "speaker_count": "Anzahl Sprecher",
        "format": "Format",
        "ignore_existing_outputs": "Vorhandene Ausgaben uberspringen",
        "files_to_process_count": "Zu verarbeitende Dateien ({count})",
        "add_media": "+ Audio/Video hinzufugen",
        "clear_list": "Liste leeren",
        "run": "TRANSKRIPTION STARTEN",
        "run_in_progress": "Verarbeitung lauft...",
        "open_transcription": "Transkript offnen",
        "open_folder": "Ordner offnen",
        "stop": "STOPP",
        "waiting": "Bereit",
        "preparing": "Vorbereitung...",
        "processing_in_progress": "Verarbeitung lauft",
        "finished": "Fertig",
        "stopped": "Gestoppt",
        "error": "Fehler",
        "success": "Erfolg",
        "warning": "Warnung",
        "open_impossible": "Offnen nicht moglich",
        "no_file_selected": "Keine Datei ausgewahlt.",
        "processing_already_running": "Eine Verarbeitung lauft bereits.",
        "local_processing_started": "Lokale Verarbeitung gestartet.",
        "stop_requested_log": "Stopp angefordert. Der aktuelle Abschnitt oder die aktuelle Datei wird zuerst beendet...",
        "stop_requested_progress": "Stopp angefordert...",
        "processing_interrupted": "Die Verarbeitung wurde unterbrochen.",
        "processing_finished_success": "Die lokalen Transkriptionen wurden erfolgreich abgeschlossen.",
        "close_title": "Schliessen",
        "close_running_question": "Eine Verarbeitung lauft noch. Soll zuerst ein Stopp angefordert und dann das Fenster geschlossen werden?",
        "filetype_all": "Alle Dateien",
        "execution_prefix": "Ausfuhrung",
        "preset_fast": "Schnell",
        "preset_balanced": "Ausgewogen",
        "preset_accuracy": "Prazise",
        "preset_manual": "Manuell",
        "audio_mode_auto": "Auto (vorsichtig)",
        "audio_mode_difficult": "Schwierige Stimme",
        "audio_mode_always": "Immer",
        "audio_mode_off": "Deaktiviert",
        "format_md": "Markdown",
        "format_txt": "TXT (Strukturiert)",
        "format_txt_raw": "TXT (Roh)",
        "format_report": "Bericht",
        "format_srt": "SRT (Untertitel)",
        "format_json": "JSON (Vollstandig)",
        "progress_skipped": "{index}/{total} ubersprungen",
        "progress_done": "{index}/{total} fertig",
        "progress_error": "{index}/{total} mit Fehler",
        "runtime_audio_analysis": "Audioqualitat wird analysiert...",
        "runtime_audio_enhancement": "Audio wird verbessert...",
        "runtime_transcription_start": "Transkription wird gestartet...",
        "runtime_transcription_percent": "Transkription {percent}",
        "runtime_transcription_done": "Transkription abgeschlossen",
        "runtime_file_processing": "Datei wird verarbeitet...",
        "runtime_diarization_load_audio": "Diarisierungs-Audio wird geladen ({device})...",
        "runtime_diarization_embeddings": "Sprecher-Embeddings werden berechnet ({device})...",
        "runtime_diarization_clustering": "Sprecher werden geclustert...",
        "runtime_diarization_assign_text": "Sprecher werden dem Text zugeordnet...",
        "runtime_diarization_assign": "Sprecher werden zugeordnet...",
        "runtime_diarization_done": "Diarisierung abgeschlossen",
        "summary_counts": "Zusammenfassung: {processed} verarbeitet, {skipped} ubersprungen, {failed} Fehler.",
        "summary_interrupted": "Verarbeitung gestoppt. Zwischenstand: {processed} verarbeitet, {skipped} ubersprungen, {failed} Fehler.",
        "critical_error_summary": "Die Verarbeitung wurde wegen eines kritischen Fehlers gestoppt.",
        "critical_error_log": "Kritischer Fehler: {error}",
        "estimate_title": "Modell- und Audioeinschatzung",
        "estimate_machine": "Grober Richtwert auf diesem Rechner: {runtime}",
        "estimate_reference_none": "Audio-Referenz: Profil {profile}, keine Datei ausgewahlt.",
        "estimate_reference_file": "Audio-Referenz: {name} -> {profile}, Score {score}/10, SNR {snr} dB, Stille {silence}%.",
        "estimate_reference_unavailable": "Audio-Referenz: Analyse nicht verfugbar, Profil {profile}.",
        "estimate_models_header": "Verfugbare Modelle (fur 1 Stunde Audio, aktueller Audiomodus angewendet)",
        "estimate_audio_shift": "Sauberes Audio: ca. -8% Zeit / +3 Qualitatspunkte. Schwieriges Audio: ca. +22% Zeit / -9 Punkte.",
        "estimate_selection": "Aktuelle Auswahl: {engine} {model}, Audiomodus {audio_mode}.",
        "estimate_preprocessing_header": "Mogliche Gewinne durch Vorverarbeitung",
        "estimate_preprocessing_line": "- {mode}: +{q_low} bis +{q_high} Punkte, {t_low} bis +{t_high}% Gesamtzeit, trim {trim}, gain ~+{gain} dB, noise {noise} dB",
        "estimate_profile_clean": "sauber",
        "estimate_profile_correct": "ausgewogen",
        "estimate_profile_difficult": "schwierig",
        "estimate_quality_limited": "begrenzt",
        "estimate_quality_correct": "ordentlich",
        "estimate_quality_good": "gut",
        "estimate_quality_very_good": "sehr gut",
        "estimate_quality_excellent": "exzellent",
    },
    "es": {
        "app_title": "Whisper Pro Transcriber v9.5",
        "settings_title": "Ajustes",
        "ui_language": "Interfaz",
        "advanced_mode": "Modo avanzado",
        "section_transcription": "Transcripcion",
        "section_audio": "Calidad de audio",
        "section_speakers": "Interlocutores",
        "section_output": "Salida",
        "preset": "Preajuste",
        "language": "Idioma",
        "engine": "Motor IA",
        "model": "Modelo",
        "preprocessing": "Pretratamiento",
        "separate_speakers": "Separar voces",
        "speaker_count": "N. voces",
        "format": "Formato",
        "ignore_existing_outputs": "Omitir salidas ya existentes",
        "files_to_process_count": "Archivos a procesar ({count})",
        "add_media": "+ Agregar audio/video",
        "clear_list": "Vaciar lista",
        "run": "INICIAR TRANSCRIPCION",
        "run_in_progress": "Procesando...",
        "open_transcription": "Abrir transcripcion",
        "open_folder": "Abrir carpeta",
        "stop": "DETENER",
        "waiting": "En espera",
        "preparing": "Preparando...",
        "processing_in_progress": "Procesando",
        "finished": "Terminado",
        "stopped": "Detenido",
        "error": "Error",
        "success": "Exito",
        "warning": "Aviso",
        "open_impossible": "No se puede abrir",
        "no_file_selected": "No hay ningun archivo seleccionado.",
        "processing_already_running": "Ya hay un procesamiento en curso.",
        "local_processing_started": "Inicio del procesamiento local.",
        "stop_requested_log": "Detencion solicitada. Primero se terminara el segmento o archivo actual...",
        "stop_requested_progress": "Detencion solicitada...",
        "processing_interrupted": "El procesamiento fue interrumpido.",
        "processing_finished_success": "Las transcripciones locales terminaron correctamente.",
        "close_title": "Cerrar",
        "close_running_question": "Hay un procesamiento en curso. Desea solicitar la detencion y luego cerrar la ventana?",
        "filetype_all": "Todos",
        "execution_prefix": "Ejecucion",
        "preset_fast": "Rapido",
        "preset_balanced": "Equilibrado",
        "preset_accuracy": "Precision",
        "preset_manual": "Manual",
        "audio_mode_auto": "Auto (prudente)",
        "audio_mode_difficult": "Voz dificil",
        "audio_mode_always": "Siempre",
        "audio_mode_off": "Desactivado",
        "format_md": "Markdown",
        "format_txt": "TXT (Estructurado)",
        "format_txt_raw": "TXT (Bruto)",
        "format_report": "Informe",
        "format_srt": "SRT (Subtitulos)",
        "format_json": "JSON (Completo)",
        "progress_skipped": "{index}/{total} omitido",
        "progress_done": "{index}/{total} terminado",
        "progress_error": "{index}/{total} con error",
        "runtime_audio_analysis": "Analizando la calidad del audio...",
        "runtime_audio_enhancement": "Mejorando el audio...",
        "runtime_transcription_start": "Iniciando la transcripcion...",
        "runtime_transcription_percent": "Transcripcion {percent}",
        "runtime_transcription_done": "Transcripcion terminada",
        "runtime_file_processing": "Procesando archivo...",
        "runtime_diarization_load_audio": "Cargando audio para diarizacion ({device})...",
        "runtime_diarization_embeddings": "Calculando embeddings de interlocutores ({device})...",
        "runtime_diarization_clustering": "Agrupando interlocutores...",
        "runtime_diarization_assign_text": "Asignando interlocutores al texto...",
        "runtime_diarization_assign": "Asignando interlocutores...",
        "runtime_diarization_done": "Diarizacion terminada",
        "summary_counts": "Resumen: {processed} procesado(s), {skipped} omitido(s), {failed} error(es).",
        "summary_interrupted": "Procesamiento detenido. Resumen provisional: {processed} procesado(s), {skipped} omitido(s), {failed} error(es).",
        "critical_error_summary": "El procesamiento se detuvo por un error critico.",
        "critical_error_log": "Error critico: {error}",
        "estimate_title": "Estimacion de modelo y audio",
        "estimate_machine": "Orden de magnitud en este equipo: {runtime}",
        "estimate_reference_none": "Referencia de audio: perfil {profile}, sin archivo seleccionado.",
        "estimate_reference_file": "Referencia de audio: {name} -> {profile}, puntuacion {score}/10, SNR {snr} dB, silencio {silence}%.",
        "estimate_reference_unavailable": "Referencia de audio: analisis no disponible, perfil {profile}.",
        "estimate_models_header": "Modelos disponibles (para 1 hora de audio, con el modo de audio actual)",
        "estimate_audio_shift": "Audio limpio: aprox. -8% tiempo / +3 pts de calidad. Audio dificil: aprox. +22% tiempo / -9 pts.",
        "estimate_selection": "Seleccion actual: {engine} {model}, modo de audio {audio_mode}.",
        "estimate_preprocessing_header": "Ganancias posibles del pretratamiento",
        "estimate_preprocessing_line": "- {mode}: +{q_low} a +{q_high} pts, {t_low} a +{t_high}% de tiempo total, trim {trim}, gain ~+{gain} dB, noise {noise} dB",
        "estimate_profile_clean": "limpio",
        "estimate_profile_correct": "equilibrado",
        "estimate_profile_difficult": "dificil",
        "estimate_quality_limited": "limitada",
        "estimate_quality_correct": "correcta",
        "estimate_quality_good": "buena",
        "estimate_quality_very_good": "muy buena",
        "estimate_quality_excellent": "excelente",
    },
}


def normalize_ui_language(value: str) -> str:
    normalized = str(value or "").strip().lower()
    if normalized in SUPPORTED_UI_LANGUAGES:
        return normalized
    return "fr"


MODEL_ESTIMATE_PROFILES: Dict[str, Dict[str, Dict[str, float]]] = {
    "Faster-Whisper (Local)": {
        "turbo": {"minutes_cuda": 4.5, "minutes_cpu": 30.0, "quality": 84.0},
        "distil-large-v3": {"minutes_cuda": 7.0, "minutes_cpu": 48.0, "quality": 89.0},
        "large-v3": {"minutes_cuda": 12.0, "minutes_cpu": 84.0, "quality": 93.0},
        "medium": {"minutes_cuda": 8.8, "minutes_cpu": 58.0, "quality": 86.0},
        "small": {"minutes_cuda": 6.2, "minutes_cpu": 38.0, "quality": 79.0},
        "base": {"minutes_cuda": 4.8, "minutes_cpu": 25.0, "quality": 72.0},
    },
    "OpenAI Whisper (Local)": {
        "turbo": {"minutes_cuda": 8.0, "minutes_cpu": 55.0, "quality": 85.0},
        "large-v3": {"minutes_cuda": 24.0, "minutes_cpu": 160.0, "quality": 94.0},
        "medium": {"minutes_cuda": 14.0, "minutes_cpu": 95.0, "quality": 87.0},
        "small": {"minutes_cuda": 10.0, "minutes_cpu": 62.0, "quality": 80.0},
        "base": {"minutes_cuda": 7.5, "minutes_cpu": 44.0, "quality": 73.0},
    },
}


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

    # Utilisation des paragraphes pour une meilleure structure (respecte les interlocuteurs et la lisibilité)
    paragraphs = build_readable_paragraphs(segments)
    if not paragraphs:
        # Fallback si pas de paragraphes
        return "\n".join(
            seg.get("text", "").strip() for seg in segments if seg.get("text", "").strip()
        )

    lines = []
    for p in paragraphs:
        speaker = p.get("speaker")
        prefix = f"{speaker}: " if speaker else ""
        lines.append(f"{prefix}{p['text']}")

    return "\n\n".join(lines)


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
            should_split = should_split or (
                current_length >= 280 and previous_text.endswith((".", "!", "?", ":"))
            )
            should_split = should_split or len(current_segments) >= 8
            should_split = should_split or speaker_changed
            if should_split:
                paragraphs.append(
                    {
                        "start": float(current_segments[0].get("start", 0.0)),
                        "end": float(current_segments[-1].get("end", 0.0)),
                        "text": _join_segment_texts([item["text"] for item in current_segments]),
                        "speaker": current_segments[0].get("speaker"),
                        "uncertain": any(bool(item.get("uncertain")) for item in current_segments),
                        "confidence_score": round(
                            sum(
                                float(item.get("confidence_score", 1.0))
                                for item in current_segments
                            )
                            / max(1, len(current_segments)),
                            3,
                        ),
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
                "uncertain": any(bool(item.get("uncertain")) for item in current_segments),
                "confidence_score": round(
                    sum(float(item.get("confidence_score", 1.0)) for item in current_segments)
                    / max(1, len(current_segments)),
                    3,
                ),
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
        uncertainty_suffix = " [incertain]" if paragraph.get("uncertain") else ""
        lines.append(f"[{timestamp}] {prefix}{paragraph['text']}{uncertainty_suffix}")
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
            candidate_text = _join_segment_texts(
                [item["text"] for item in current_segments] + [text]
            )
            duration = float(seg.get("end", 0.0)) - float(current_segments[0].get("start", 0.0))
            speaker_changed = previous.get("speaker") != seg.get("speaker")
            should_split = (
                gap >= 0.5 or len(candidate_text) > 84 or duration >= 6.0 or speaker_changed
            )
            if should_split:
                speaker = current_segments[0].get("speaker")
                blocks.append(
                    {
                        "start": float(current_segments[0].get("start", 0.0)),
                        "end": float(current_segments[-1].get("end", 0.0)),
                        "text": _join_segment_texts([item["text"] for item in current_segments]),
                        "speaker": speaker,
                        "uncertain": any(bool(item.get("uncertain")) for item in current_segments),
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
                "uncertain": any(bool(item.get("uncertain")) for item in current_segments),
            }
        )

    return blocks


def build_speaker_log_entries(
    segments: List[Dict[str, Any]], max_excerpt_length: int = 90
) -> List[str]:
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


def normalize_audio_enhancement_mode(mode: str) -> str:
    if mode == OLD_AUDIO_ENHANCEMENT_AUTO:
        return AUDIO_ENHANCEMENT_AUTO
    if mode in AUDIO_ENHANCEMENT_CHOICES:
        return mode
    return AUDIO_ENHANCEMENT_AUTO


def normalize_export_format(format_name: str) -> str:
    if format_name == "TXT (Texte brut)":
        return TranscriptionEngine.EXPORT_TXT
    return format_name


def clean_text_for_title(text: str) -> str:
    cleaned = unicodedata.normalize("NFKD", text)
    cleaned = cleaned.encode("ascii", "ignore").decode("ascii")
    cleaned = cleaned.lower()
    cleaned = re.sub(r"[^a-z0-9\s-]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def slugify_text(text: str, max_words: int = 8, max_length: int = 64) -> str:
    cleaned = clean_text_for_title(text)
    if not cleaned:
        return ""
    words: List[str] = []
    for token in cleaned.split():
        if token in STOP_WORDS or len(token) <= 2:
            continue
        if words and words[-1] == token:
            continue
        words.append(token)
        if len(words) >= max_words:
            break
    if not words:
        words = cleaned.split()[:max_words]
    slug_parts: List[str] = []
    current_length = 0
    for token in words:
        extra = len(token) if not slug_parts else len(token) + 1
        if slug_parts and current_length + extra > max_length:
            break
        if not slug_parts and len(token) > max_length:
            slug_parts.append(token[:max_length])
            break
        slug_parts.append(token)
        current_length += extra
    slug = "-".join(slug_parts or words)
    return re.sub(r"-{2,}", "-", slug).strip("-")


def split_sentences(text: str) -> List[str]:
    normalized = re.sub(r"\s+", " ", text.strip())
    if not normalized:
        return []
    sentences = re.split(r"(?<=[\.\!\?\:])\s+", normalized)
    return [sentence.strip() for sentence in sentences if sentence.strip()]


def deduplicate_preserve_order(items: List[str]) -> List[str]:
    seen = set()
    result: List[str] = []
    for item in items:
        key = clean_text_for_title(item)
        if not key or key in seen:
            continue
        seen.add(key)
        result.append(item.strip())
    return result


def collect_uncertain_segments(segments: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [seg for seg in segments if bool(seg.get("uncertain"))]


class ConfigManager:
    FILE_NAME = "settings_v9_5.json"
    LEGACY_FILE_NAMES = ["settings_v9_4.json", "settings_v9_3.json"]

    DEFAULT_CONFIG = {
        "engine": "Faster-Whisper (Local)" if HAS_FASTER_WHISPER else "OpenAI Whisper (Local)",
        "model_size": "turbo" if HAS_FASTER_WHISPER else "large-v3",
        "preset": "Rapide" if HAS_FASTER_WHISPER else "Precision",
        "ui_language": "fr",
        "language": "auto",
        "export_format": "Markdown",
        "audio_enhancement_mode": AUDIO_ENHANCEMENT_AUTO,
        "advanced_mode": False,
        "resume_enabled": True,
        "use_diarization": False,
        "speaker_count": "Auto",
    }

    @staticmethod
    def load() -> Dict[str, Any]:
        candidates = [ConfigManager.FILE_NAME, *ConfigManager.LEGACY_FILE_NAMES]
        for file_name in candidates:
            if not os.path.exists(file_name):
                continue
            try:
                with open(file_name, "r", encoding="utf-8") as file_obj:
                    data = {**ConfigManager.DEFAULT_CONFIG, **json.load(file_obj)}
                    data["ui_language"] = normalize_ui_language(str(data.get("ui_language", "fr")))
                    data["audio_enhancement_mode"] = normalize_audio_enhancement_mode(
                        str(data.get("audio_enhancement_mode", AUDIO_ENHANCEMENT_AUTO))
                    )
                    data["export_format"] = normalize_export_format(
                        str(data.get("export_format", "Markdown"))
                    )
                    return data
            except Exception:
                continue
        return dict(ConfigManager.DEFAULT_CONFIG)

    @staticmethod
    def save(config: Dict[str, Any]) -> None:
        with open(ConfigManager.FILE_NAME, "w", encoding="utf-8") as file_obj:
            json.dump(config, file_obj, indent=4, ensure_ascii=False)


class TranscriptionEngine:
    ENGINE_FASTER = "Faster-Whisper (Local)"
    ENGINE_OPENAI_LOCAL = "OpenAI Whisper (Local)"

    EXPORT_TXT = "TXT (Structure)"
    EXPORT_TXT_RAW = "TXT (Brut)"
    EXPORT_MD = "Markdown"
    EXPORT_REPORT = "Compte rendu"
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
        return [
            TranscriptionEngine.EXPORT_MD,
            TranscriptionEngine.EXPORT_TXT,
            TranscriptionEngine.EXPORT_TXT_RAW,
            TranscriptionEngine.EXPORT_REPORT,
            TranscriptionEngine.EXPORT_SRT,
            TranscriptionEngine.EXPORT_JSON,
        ]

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
        if (
            self.current_engine_type == self.ENGINE_OPENAI_LOCAL
            and self.openai_whisper_device == "cuda"
        ):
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

    def load_model(
        self, engine_type: str, model_name: str, callback_log: Callable[[str], None]
    ) -> None:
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

    @staticmethod
    def _estimate_edge_silence_seconds(
        mono: Any, sample_rate: int, threshold: float = 0.0035
    ) -> Tuple[float, float]:
        if np is None:
            return 0.0, 0.0

        values = np.abs(np.asarray(mono, dtype=np.float32))
        if values.size == 0:
            return 0.0, 0.0

        active_indices = np.where(values > threshold)[0]
        if active_indices.size == 0:
            duration = float(values.size) / max(1, sample_rate)
            return duration, duration

        leading = float(active_indices[0]) / max(1, sample_rate)
        trailing = float(values.size - 1 - active_indices[-1]) / max(1, sample_rate)
        return max(0.0, leading), max(0.0, trailing)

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
        noise_floor_db = 20.0 * float(np.log10(max(noise_floor, 1e-6)))
        speech_floor_db = 20.0 * float(np.log10(max(speech_floor, 1e-6)))
        leading_silence_seconds, trailing_silence_seconds = self._estimate_edge_silence_seconds(
            mono, int(sample_rate)
        )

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
        if leading_silence_seconds > 2.5:
            score += 1.0
            reasons.append(f"long silence initial ({leading_silence_seconds:.1f}s)")
        if trailing_silence_seconds > 2.5:
            score += 1.0
            reasons.append(f"long silence final ({trailing_silence_seconds:.1f}s)")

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
            score >= 3.0
            or clipping_ratio > 0.007
            or rms_db < -32.0
            or snr_proxy_db < 10.0
            or leading_silence_seconds > 2.5
            or trailing_silence_seconds > 2.5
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
            "noise_floor_db": round(noise_floor_db, 2),
            "speech_floor_db": round(speech_floor_db, 2),
            "speech_ratio": None
            if speech_ratio is None
            else round(self._safe_ratio(speech_ratio), 4),
            "spectral_flatness": None if spectral_flatness is None else round(spectral_flatness, 4),
            "leading_silence_seconds": round(leading_silence_seconds, 2),
            "trailing_silence_seconds": round(trailing_silence_seconds, 2),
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
            f"bruit {analysis.get('noise_floor_db', '?')} dB",
            f"silence {float(analysis.get('silence_ratio', 0.0)):.0%}",
            f"clipping {float(analysis.get('clipping_ratio', 0.0)):.2%}",
            f"SNR proxy {analysis.get('snr_proxy_db', '?')} dB",
        ]
        speech_ratio = analysis.get("speech_ratio")
        if speech_ratio is not None:
            parts.append(f"voix {float(speech_ratio):.0%}")
        parts.append(
            f"bords {float(analysis.get('leading_silence_seconds', 0.0)):.1f}s / "
            f"{float(analysis.get('trailing_silence_seconds', 0.0)):.1f}s"
        )
        return ", ".join(parts)

    @staticmethod
    def compute_audio_profile_settings(analysis: Dict[str, Any], mode: str) -> Dict[str, Any]:
        rms_db = analysis.get("rms_db")
        if rms_db is None:
            rms_db = -24.0

        speech_ratio = analysis.get("speech_ratio")
        snr_proxy_db = analysis.get("snr_proxy_db")
        leading_silence = float(analysis.get("leading_silence_seconds", 0.0) or 0.0)
        trailing_silence = float(analysis.get("trailing_silence_seconds", 0.0) or 0.0)

        if mode == AUDIO_ENHANCEMENT_DIFFICULT:
            target_rms_db = (
                -20.0 if speech_ratio is not None and float(speech_ratio) >= 0.30 else -21.5
            )
            gain_ratio = 0.52
            gain_cap_db = 12.0
            noise_floor = -28
            dyn_gain = 10
            trim_duration = 0.8
        elif mode == AUDIO_ENHANCEMENT_ALWAYS:
            target_rms_db = (
                -20.5 if speech_ratio is not None and float(speech_ratio) >= 0.35 else -21.5
            )
            gain_ratio = 0.42
            gain_cap_db = 10.0
            noise_floor = -26
            dyn_gain = 8
            trim_duration = 1.0
        else:
            target_rms_db = (
                -21.5 if speech_ratio is not None and float(speech_ratio) >= 0.35 else -22.5
            )
            gain_ratio = 0.32
            gain_cap_db = 8.0
            noise_floor = -24
            dyn_gain = 6
            trim_duration = 1.3

        if snr_proxy_db is not None and float(snr_proxy_db) < 10.0:
            gain_cap_db = min(gain_cap_db, 6.0 if mode == AUDIO_ENHANCEMENT_AUTO else 8.0)
        elif snr_proxy_db is not None and float(snr_proxy_db) < 14.0:
            gain_cap_db = min(gain_cap_db, 7.5 if mode == AUDIO_ENHANCEMENT_AUTO else 9.5)

        desired_gain_db = float(target_rms_db) - float(rms_db)
        effective_gain_db = max(0.0, min(gain_cap_db, desired_gain_db * gain_ratio))

        trim_enabled = leading_silence > trim_duration or trailing_silence > trim_duration
        trim_threshold_db = -48 if mode == AUDIO_ENHANCEMENT_AUTO else -50

        return {
            "mode": mode,
            "target_rms_db": round(target_rms_db, 2),
            "makeup_gain_db": round(effective_gain_db, 2),
            "gain_cap_db": round(gain_cap_db, 2),
            "noise_floor_db": noise_floor,
            "dynamic_gain": dyn_gain,
            "trim_enabled": trim_enabled,
            "trim_duration": round(trim_duration, 2),
            "trim_threshold_db": trim_threshold_db,
        }

    @classmethod
    def build_audio_enhancement_filter(
        cls,
        analysis: Dict[str, Any],
        mode: str,
        preserve_timeline: bool = False,
    ) -> Tuple[str, Dict[str, Any]]:
        settings = cls.compute_audio_profile_settings(analysis, mode)
        filters: List[str] = []
        if settings["trim_enabled"] and not preserve_timeline:
            filters.append(
                "silenceremove="
                f"start_periods=1:start_duration={settings['trim_duration']}:start_threshold={settings['trim_threshold_db']}dB:"
                f"stop_periods=-1:stop_duration={settings['trim_duration']}:stop_threshold={settings['trim_threshold_db']}dB"
            )
        filters.extend(
            [
                "highpass=f=80",
                "lowpass=f=9000",
                f"afftdn=nf={settings['noise_floor_db']}:nt=w",
                "acompressor=threshold=-27dB:ratio=2.2:attack=15:release=250:makeup=1.2",
                f"dynaudnorm=f=120:g={settings['dynamic_gain']}:p=0.95:m=8",
                f"volume={settings['makeup_gain_db']}dB",
                "alimiter=limit=0.93",
            ]
        )
        return ",".join(filters), settings

    def prepare_audio(
        self,
        filepath: str,
        enhancement_mode: str,
        callback_log: Callable[[str], None],
        callback_progress: Optional[Callable[[float, str], None]] = None,
        cancel_requested: Optional[Callable[[], bool]] = None,
        preserve_timeline: bool = False,
    ) -> PreparedAudio:
        normalized_mode = normalize_audio_enhancement_mode(enhancement_mode)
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

        should_enhance = normalized_mode in {
            AUDIO_ENHANCEMENT_ALWAYS,
            AUDIO_ENHANCEMENT_DIFFICULT,
        } or bool(analysis.get("should_enhance"))
        if normalized_mode == AUDIO_ENHANCEMENT_OFF:
            should_enhance = False

        if not should_enhance:
            analysis["enhanced"] = False
            analysis["processing_path"] = filepath
            if should_analyze:
                callback_log(
                    "Pretraitement audio ignore: le fichier reste exploitable sans retouche. "
                    f"RMS={analysis.get('rms_db')} dB, bruit={analysis.get('noise_floor_db')} dB."
                )
            else:
                callback_log("Pretraitement audio desactive pour ce fichier.")
            return PreparedAudio(
                source_path=filepath,
                processing_path=filepath,
                analysis=analysis,
            )

        if cancel_requested and cancel_requested():
            raise InterruptedError("Preparation audio interrompue avant amelioration.")

        temp_dir = tempfile.mkdtemp(prefix="whisper_pro_v9_5_")
        output_path = os.path.join(temp_dir, "audio_prepare.wav")
        filter_chain, profile_settings = self.build_audio_enhancement_filter(
            analysis,
            normalized_mode,
            preserve_timeline=preserve_timeline,
        )
        if preserve_timeline:
            profile_settings["trim_enabled"] = False
            analysis["timeline_preserved"] = True
        makeup_gain_db = float(profile_settings["makeup_gain_db"])
        analysis["ffmpeg_filter"] = filter_chain
        analysis["makeup_gain_db"] = makeup_gain_db
        analysis["profile_settings"] = profile_settings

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
        callback_log(
            f"Gain audio cible: +{makeup_gain_db:.1f} dB. "
            f"Trim={'oui' if profile_settings['trim_enabled'] else 'non'} "
            f"({analysis.get('leading_silence_seconds', 0.0):.1f}s/{analysis.get('trailing_silence_seconds', 0.0):.1f}s)."
        )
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
            error_detail = (
                ffmpeg_result.stderr or ffmpeg_result.stdout or "erreur inconnue"
            ).strip()
            raise RuntimeError(f"Echec du pretraitement audio FFmpeg: {error_detail}")

        analysis["enhanced"] = True
        analysis["processing_path"] = output_path
        try:
            post_analysis = self.analyze_audio_quality(output_path)
            analysis["post_analysis"] = {
                "quality": post_analysis.get("quality"),
                "score": post_analysis.get("score"),
                "rms_db": post_analysis.get("rms_db"),
                "noise_floor_db": post_analysis.get("noise_floor_db"),
                "clipping_ratio": post_analysis.get("clipping_ratio"),
                "snr_proxy_db": post_analysis.get("snr_proxy_db"),
                "leading_silence_seconds": post_analysis.get("leading_silence_seconds"),
                "trailing_silence_seconds": post_analysis.get("trailing_silence_seconds"),
            }
            callback_log(
                "Audio prepare en WAV mono 16 kHz pour la transcription. "
                f"RMS avant/apres: {analysis.get('rms_db')} dB -> {post_analysis.get('rms_db')} dB. "
                f"Bruit avant/apres: {analysis.get('noise_floor_db')} dB -> {post_analysis.get('noise_floor_db')} dB."
            )
        except Exception:
            callback_log("Audio prepare en WAV mono 16 kHz pour la transcription.")

        return PreparedAudio(
            source_path=filepath,
            processing_path=output_path,
            analysis=analysis,
            cleanup_targets=[temp_dir],
        )

    @staticmethod
    def build_segment_payload(
        start: float,
        end: float,
        text: str,
        avg_logprob: Optional[float] = None,
        no_speech_prob: Optional[float] = None,
        compression_ratio: Optional[float] = None,
    ) -> Dict[str, Any]:
        score = 1.0
        if avg_logprob is not None:
            score -= max(0.0, min(0.55, ((-0.7 - float(avg_logprob)) / 1.8) * 0.55))
        if no_speech_prob is not None:
            score -= max(0.0, min(0.35, float(no_speech_prob) * 0.5))
        if compression_ratio is not None and float(compression_ratio) > 2.0:
            score -= max(0.0, min(0.2, (float(compression_ratio) - 2.0) * 0.08))

        score = max(0.0, min(1.0, score))
        uncertain = (
            score < 0.45
            or (avg_logprob is not None and float(avg_logprob) < -1.0)
            or (no_speech_prob is not None and float(no_speech_prob) > 0.55)
        )
        payload = {
            "start": float(start),
            "end": float(end),
            "text": text,
            "speaker": None,
            "confidence_score": round(score, 3),
            "uncertain": uncertain,
        }
        if avg_logprob is not None:
            payload["avg_logprob"] = float(avg_logprob)
        if no_speech_prob is not None:
            payload["no_speech_prob"] = float(no_speech_prob)
        if compression_ratio is not None:
            payload["compression_ratio"] = float(compression_ratio)
        return payload

    @staticmethod
    def describe_uncertain_segments(segments: List[Dict[str, Any]]) -> str:
        uncertain_count = len(collect_uncertain_segments(segments))
        if uncertain_count == 0:
            return "Aucun passage incertain detecte."
        return f"{uncertain_count} passage(s) incertain(s) seront marques dans la sortie."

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
            return self._transcribe_faster(
                filepath, language, callback_log, callback_progress, cancel_requested
            )
        if self.current_engine_type == self.ENGINE_OPENAI_LOCAL:
            return self._transcribe_openai_local(
                filepath, language, callback_log, callback_progress, cancel_requested
            )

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
                self.build_segment_payload(
                    start=float(seg.start),
                    end=float(seg.end),
                    text=text,
                    avg_logprob=getattr(seg, "avg_logprob", None),
                    no_speech_prob=getattr(seg, "no_speech_prob", None),
                    compression_ratio=getattr(seg, "compression_ratio", None),
                )
            )
            if callback_progress and total_duration > 0:
                percent = min(float(seg.end) / total_duration, 0.98)
                callback_progress(percent, f"Transcription {int(percent * 100)}%")

        callback_log(f"Segments de transcription obtenus: {len(normalized_segments)}")
        callback_log(self.describe_uncertain_segments(normalized_segments))
        if not normalized_segments:
            callback_log("Aucun segment vocal retourne par Faster-Whisper.")
        if callback_progress:
            callback_progress(1.0, "Transcription terminee")
        return {
            "engine": self.current_engine_type,
            "model": self.current_model_name,
            "language": detected_language or language_arg or "auto",
            "duration_seconds": round(total_duration, 2),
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
            lambda: self.model_instance.transcribe(
                filepath, language=language_arg, fp16=(self.device == "cuda")
            ),
            callback_log,
        )
        if cancel_requested and cancel_requested():
            raise InterruptedError("Transcription interrompue apres le fichier en cours.")

        detected_language = result.get("language")
        if detected_language:
            callback_log(f"Langue detectee: {str(detected_language).upper()}")

        total_duration = 0.0
        normalized_segments: List[Dict[str, Any]] = []
        for seg in result.get("segments", []):
            text = str(seg.get("text", "")).strip()
            if not text:
                continue
            segment_end = float(seg.get("end", 0.0))
            total_duration = max(total_duration, segment_end)
            normalized_segments.append(
                self.build_segment_payload(
                    start=float(seg.get("start", 0.0)),
                    end=segment_end,
                    text=text,
                    avg_logprob=seg.get("avg_logprob"),
                    no_speech_prob=seg.get("no_speech_prob"),
                    compression_ratio=seg.get("compression_ratio"),
                )
            )

        callback_log(self.describe_uncertain_segments(normalized_segments))
        if callback_progress:
            callback_progress(1.0, "Transcription terminee")
        return {
            "engine": self.current_engine_type,
            "model": self.current_model_name,
            "language": detected_language or language_arg or "auto",
            "duration_seconds": round(total_duration, 2),
            "text": str(result.get("text", "")).strip()
            or build_transcript_text(normalized_segments),
            "segments": normalized_segments,
            "has_timestamps": True,
            "raw": result,
        }

    @staticmethod
    def get_extension_for_format(format_type: str) -> str:
        if (
            format_type == TranscriptionEngine.EXPORT_MD
            or format_type == TranscriptionEngine.EXPORT_REPORT
        ):
            return ".md"
        if format_type == TranscriptionEngine.EXPORT_JSON:
            return ".json"
        if format_type == TranscriptionEngine.EXPORT_SRT:
            return ".srt"
        return ".txt"

    def build_output_filepath(self, filepath: str, format_type: str) -> str:
        directory = os.path.dirname(filepath)
        source_stem = os.path.splitext(os.path.basename(filepath))[0]
        candidate_stem = source_stem
        if format_type == self.EXPORT_TXT_RAW:
            candidate_stem = f"{candidate_stem}__brut"
        if format_type == self.EXPORT_REPORT:
            candidate_stem = f"{candidate_stem}__compte-rendu"

        extension = self.get_extension_for_format(format_type)
        candidate_path = os.path.join(directory, f"{candidate_stem}{extension}")
        if not os.path.exists(candidate_path):
            return candidate_path

        counter = 2
        while True:
            candidate_path = os.path.join(directory, f"{candidate_stem}-{counter}{extension}")
            if not os.path.exists(candidate_path):
                return candidate_path
            counter += 1

    @staticmethod
    def build_export_metadata(result: Dict[str, Any], filepath: str) -> List[Tuple[str, str]]:
        audio = result.get("audio_preprocessing") or {}
        duration_seconds = float(result.get("duration_seconds") or 0.0)
        duration_label = (
            format_timestamp(duration_seconds, separator=".")
            if duration_seconds > 0
            else "inconnue"
        )
        audio_label = "Non"
        if audio.get("enhanced"):
            post = audio.get("post_analysis") or {}
            audio_label = (
                f"Oui ({audio.get('mode', 'auto')}, gain +{float(audio.get('makeup_gain_db', 0.0)):.1f} dB, "
                f"RMS {audio.get('rms_db', '?')} -> {post.get('rms_db', '?')} dB)"
            )
        elif audio:
            audio_label = f"Analysee sans retouche ({audio.get('mode', 'auto')})"

        return [
            ("Fichier source", os.path.basename(filepath)),
            ("Genere le", datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            ("Langue", str(result.get("language") or "auto")),
            ("Moteur", str(result.get("engine") or "?")),
            ("Modele", str(result.get("model") or "?")),
            ("Duree", duration_label),
            ("Pretraitement audio", audio_label),
            (
                "Passages incertains",
                str(len(collect_uncertain_segments(result.get("segments", []) or []))),
            ),
        ]

    def build_markdown_transcript(
        self, segments: List[Dict[str, Any]], fallback_text: str = ""
    ) -> str:
        paragraphs = build_readable_paragraphs(segments)
        if not paragraphs:
            return fallback_text.strip()

        lines: List[str] = []
        for paragraph in paragraphs:
            speaker = paragraph.get("speaker")
            timestamp = format_timestamp(float(paragraph["start"]), separator=".")
            label = f"**{speaker}**" if speaker else "**Texte**"
            uncertain = " _(incertain)_" if paragraph.get("uncertain") else ""
            lines.append(f"- `{timestamp}` {label}{uncertain}: {paragraph['text']}")
        return "\n".join(lines).strip()

    def build_structured_txt_export(self, result: Dict[str, Any], filepath: str) -> str:
        metadata = self.build_export_metadata(result, filepath)
        lines = ["TRANSCRIPTION", ""]
        lines.extend(f"{label}: {value}" for label, value in metadata)
        lines.extend(["", "TRANSCRIPT", ""])
        lines.append(
            build_text_export(
                result.get("segments", []) or [], fallback_text=str(result.get("text", ""))
            )
        )
        return "\n".join(lines).strip() + "\n"

    def build_raw_txt_export(self, result: Dict[str, Any]) -> str:
        return (
            str(result.get("text", "")).strip()
            or build_transcript_text(result.get("segments", []) or [])
        ) + "\n"

    def build_markdown_export(self, result: Dict[str, Any], filepath: str) -> str:
        metadata = self.build_export_metadata(result, filepath)
        transcript_md = self.build_markdown_transcript(
            result.get("segments", []) or [], fallback_text=str(result.get("text", ""))
        )
        uncertain_segments = collect_uncertain_segments(result.get("segments", []) or [])
        source_stem = os.path.splitext(os.path.basename(filepath))[0]

        lines = [f"# Transcription - {source_stem}", ""]
        for label, value in metadata:
            lines.append(f"- **{label}**: {value}")

        if uncertain_segments:
            lines.extend(["", "## Passages A Verifier", ""])
            for seg in uncertain_segments[:8]:
                timestamp = format_timestamp(float(seg.get("start", 0.0)), separator=".")
                lines.append(f"- `{timestamp}` {str(seg.get('text', '')).strip()}")

        lines.extend(["", "## Transcription", "", transcript_md])
        return "\n".join(lines).strip() + "\n"

    def build_report_export(self, result: Dict[str, Any], filepath: str) -> str:
        metadata = self.build_export_metadata(result, filepath)
        source_stem = os.path.splitext(os.path.basename(filepath))[0]
        lines = [f"# Compte rendu - {source_stem}", ""]
        for label, value in metadata:
            lines.append(f"- **{label}**: {value}")

        uncertain_segments = collect_uncertain_segments(result.get("segments", []) or [])
        if uncertain_segments:
            lines.extend(["", "## Vigilance", ""])
            lines.append(f"- {len(uncertain_segments)} passage(s) meriteront une relecture.")
        lines.extend(["", "## Transcription", ""])
        lines.append(
            self.build_markdown_transcript(
                result.get("segments", []) or [], fallback_text=str(result.get("text", ""))
            )
        )
        return "\n".join(lines).strip() + "\n"

    def export_file(self, result: Dict[str, Any], filepath: str, format_type: str) -> str:
        segments = result.get("segments", []) or []
        output_path = self.build_output_filepath(filepath, format_type)

        if format_type == self.EXPORT_TXT:
            content = self.build_structured_txt_export(result, filepath)
            with open(output_path, "w", encoding="utf-8") as file_obj:
                file_obj.write(content)
            return output_path

        if format_type == self.EXPORT_TXT_RAW:
            with open(output_path, "w", encoding="utf-8") as file_obj:
                file_obj.write(self.build_raw_txt_export(result))
            return output_path

        if format_type == self.EXPORT_MD:
            with open(output_path, "w", encoding="utf-8") as file_obj:
                file_obj.write(self.build_markdown_export(result, filepath))
            return output_path

        if format_type == self.EXPORT_REPORT:
            with open(output_path, "w", encoding="utf-8") as file_obj:
                file_obj.write(self.build_report_export(result, filepath))
            return output_path

        if format_type == self.EXPORT_SRT:
            if not segments or not result.get("has_timestamps"):
                raise ValueError("Le format SRT requiert des segments horodates.")

            with open(output_path, "w", encoding="utf-8") as file_obj:
                blocks = build_subtitle_blocks(segments)
                for index, seg in enumerate(blocks, start=1):
                    start = format_timestamp(float(seg["start"]), separator=",")
                    end = format_timestamp(float(seg["end"]), separator=",")
                    speaker = seg.get("speaker")
                    prefix = f"{speaker}: " if speaker else ""
                    text = str(seg["text"]).strip()
                    if seg.get("uncertain"):
                        text = f"{text} [incertain]"
                    file_obj.write(f"{index}\n{start} --> {end}\n{prefix}{text}\n\n")
            return output_path

        if format_type == self.EXPORT_JSON:
            export_payload = {
                "engine": result.get("engine"),
                "model": result.get("model"),
                "language": result.get("language"),
                "duration_seconds": result.get("duration_seconds"),
                "text": result.get("text"),
                "segments": segments,
                "has_timestamps": result.get("has_timestamps", False),
            }
            if result.get("audio_preprocessing") is not None:
                export_payload["audio_preprocessing"] = result["audio_preprocessing"]
            if result.get("raw") is not None:
                export_payload["provider_raw"] = result["raw"]

            with open(output_path, "w", encoding="utf-8") as file_obj:
                json.dump(export_payload, file_obj, indent=4, ensure_ascii=False)
            return output_path

        raise ValueError(f"Format de sortie non supporte: {format_type}")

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
        if (
            preferred_device == "cpu"
            and self.current_engine_type == self.ENGINE_OPENAI_LOCAL
            and self.openai_whisper_device == "cuda"
        ):
            callback_log(
                "Diarisation forcee sur CPU pour eviter la saturation GPU avec OpenAI Whisper."
            )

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
                callback_log(
                    "Memoire GPU insuffisante pour la diarisation. Nouvelle tentative sur CPU..."
                )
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
            callback_progress(
                0.05, f"Chargement audio diarisation ({diarization_device.upper()})..."
            )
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
            callback_progress(
                0.15, f"Calcul des embeddings interlocuteurs ({diarization_device.upper()})..."
            )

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

        labeled_segments = self._assign_speakers_to_segments(
            segments,
            partial_embeds,
            wav_slices,
            cluster_labels,
            cancel_requested,
            callback_progress,
        )
        callback_log(
            f"Interlocuteurs detectes: {len({seg.get('speaker') for seg in labeled_segments if seg.get('speaker')})}"
        )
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

        if best_score < 0.16:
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
    def _build_speaker_windows(
        wav_slices: List[slice], cluster_labels: Any, sample_rate: int
    ) -> List[Dict[str, Any]]:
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
        partial_embeds: Any,
        wav_slices: List[slice],
        cluster_labels: Any,
        cancel_requested: Optional[Callable[[], bool]] = None,
        callback_progress: Optional[Callable[[float, str], None]] = None,
    ) -> List[Dict[str, Any]]:
        if not segments or len(partial_embeds) == 0:
            return segments

        # 1. Calcul des centroïdes pour chaque cluster
        unique_clusters = np.unique(cluster_labels)
        centroids = {}
        for cluster_id in unique_clusters:
            mask = cluster_labels == cluster_id
            centroids[cluster_id] = np.mean(partial_embeds[mask], axis=0)

        # 2. Préparation des fenêtres d'embeddings pour une recherche rapide
        # On utilise une fréquence d'échantillonnage de 16000 (standard pour resemblyzer)
        embed_windows = []
        for i, wav_slice in enumerate(wav_slices):
            embed_windows.append(
                {
                    "start": wav_slice.start / 16000,
                    "end": wav_slice.stop / 16000,
                    "embed": partial_embeds[i],
                }
            )

        assigned_segments: List[Dict[str, Any]] = []
        duration_by_cluster: Dict[int, float] = {}

        for index, seg in enumerate(segments):
            if cancel_requested and cancel_requested():
                raise InterruptedError("Diarisation interrompue pendant l'assignation.")

            seg_start = float(seg.get("start", 0.0))
            seg_end = float(seg.get("end", seg_start))

            # Trouver les embeddings qui chevauchent ce segment
            overlapping_embeds = []
            for window in embed_windows:
                overlap_start = max(seg_start, window["start"])
                overlap_end = min(seg_end, window["end"])
                if overlap_end > overlap_start:
                    overlapping_embeds.append(window["embed"])

            # Si pas de chevauchement (segment très court ou gap), prendre le plus proche
            if not overlapping_embeds:
                midpoint = (seg_start + seg_end) / 2.0
                nearest = min(
                    embed_windows, key=lambda w: abs(((w["start"] + w["end"]) / 2.0) - midpoint)
                )
                segment_embed = nearest["embed"]
            else:
                segment_embed = np.mean(overlapping_embeds, axis=0)

            # Trouver le centroïde le plus proche (Similarité Cosinus)
            best_cluster = int(unique_clusters[0])
            best_sim = -1.0

            seg_norm = np.linalg.norm(segment_embed)
            if seg_norm > 1e-6:
                for cluster_id, centroid in centroids.items():
                    cent_norm = np.linalg.norm(centroid)
                    if cent_norm > 1e-6:
                        sim = np.dot(segment_embed, centroid) / (seg_norm * cent_norm)
                        if sim > best_sim:
                            best_sim = sim
                            best_cluster = int(cluster_id)

            copied = dict(seg)
            copied["speaker_cluster"] = best_cluster
            assigned_segments.append(copied)

            duration = max(0.0, seg_end - seg_start)
            duration_by_cluster[best_cluster] = (
                duration_by_cluster.get(best_cluster, 0.0) + duration
            )

            if callback_progress:
                local_progress = 0.7 + ((index + 1) / max(1, len(segments))) * 0.25
                callback_progress(local_progress, "Assignation des interlocuteurs...")

        # 3. Nommer les interlocuteurs par ordre d'importance (temps de parole)
        ordered_clusters = [
            cluster
            for cluster, _ in sorted(
                duration_by_cluster.items(), key=lambda item: item[1], reverse=True
            )
        ]
        cluster_to_name = {
            cluster: f"Interlocuteur {rank + 1}" for rank, cluster in enumerate(ordered_clusters)
        }

        for seg in assigned_segments:
            seg["speaker"] = cluster_to_name.get(seg["speaker_cluster"], "Interlocuteur ?")
            seg.pop("speaker_cluster", None)

        if callback_progress:
            callback_progress(1.0, "Diarisation terminee")
        return assigned_segments

    @staticmethod
    def _pick_cluster_for_segment(
        segment: Dict[str, Any], speaker_windows: List[Dict[str, Any]]
    ) -> int:
        # Cette méthode n'est plus utilisée mais gardée pour compatibilité si nécessaire
        return 0


class ModernApp(ctk.CTk):
    PRESET_FAST = "Rapide"
    PRESET_BALANCED = "Equilibre"
    PRESET_ACCURACY = "Precision"
    PRESET_MANUAL = "Manuel"

    def __init__(self) -> None:
        super().__init__()

        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")

        self.backend = TranscriptionEngine()
        self.config_data = ConfigManager.load()
        self.ui_language = normalize_ui_language(str(self.config_data.get("ui_language", "fr")))
        self.title(self.t("app_title"))
        self.geometry("1120x720")

        self.files_to_process: List[str] = []
        self.is_syncing_controls = False
        self.is_running = False
        self.audio_analysis_cache: Dict[str, Dict[str, Any]] = {}
        self.ui_queue: "queue.Queue[Tuple[str, Dict[str, Any]]]" = queue.Queue()
        self.cancel_requested = threading.Event()
        self.worker_thread: Optional[threading.Thread] = None
        self.var_resume = tk.BooleanVar(value=bool(self.config_data.get("resume_enabled", True)))
        self.var_diarization = tk.BooleanVar(
            value=bool(self.config_data.get("use_diarization", False)) and HAS_LOCAL_DIARIZATION
        )
        self.var_advanced_mode = tk.BooleanVar(
            value=bool(self.config_data.get("advanced_mode", False))
        )
        self.log_file_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), LOG_FILE_NAME)
        self.last_exported_paths: List[str] = []

        self.setup_ui()
        self.apply_ui_language()
        self.initialize_state()
        self.after(0, self.ensure_window_fits_content)
        self.after(100, self.process_ui_events)
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.write_log_line("=== Nouvelle session v9.5 ===")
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
        title_key: str,
        _subtitle: str,
        row: int,
        column: int,
    ) -> Any:
        section = ctk.CTkFrame(parent, corner_radius=8)
        section.grid(row=row, column=column, sticky="nsew", padx=5, pady=5)
        section.grid_columnconfigure(0, weight=1)

        title_label = ctk.CTkLabel(
            section,
            text=self.t(title_key),
            font=("Roboto", 14, "bold"),
            anchor="w",
        )
        title_label.grid(row=0, column=0, sticky="w", padx=12, pady=(8, 4))

        body = ctk.CTkFrame(section, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 8))
        body._section_title_key = title_key
        body._section_title_label = title_label
        return body

    def t(self, key: str, **kwargs: Any) -> str:
        translations = UI_TRANSLATIONS.get(self.ui_language, UI_TRANSLATIONS["fr"])
        text = translations.get(key, UI_TRANSLATIONS["fr"].get(key, key))
        if kwargs:
            return text.format(**kwargs)
        return text

    def get_ui_language_values(self) -> List[str]:
        return [UI_LANGUAGE_LABELS[code] for code in SUPPORTED_UI_LANGUAGES]

    def get_ui_language_label(self, language_code: str) -> str:
        return UI_LANGUAGE_LABELS.get(
            normalize_ui_language(language_code), UI_LANGUAGE_LABELS["fr"]
        )

    def get_ui_language_from_label(self, label: str) -> str:
        for code, display_label in UI_LANGUAGE_LABELS.items():
            if label == display_label:
                return code
        return normalize_ui_language(label)

    def get_preset_label_map(self) -> Dict[str, str]:
        return {
            self.PRESET_FAST: self.t("preset_fast"),
            self.PRESET_BALANCED: self.t("preset_balanced"),
            self.PRESET_ACCURACY: self.t("preset_accuracy"),
            self.PRESET_MANUAL: self.t("preset_manual"),
        }

    def get_preset_display_values(self) -> List[str]:
        label_map = self.get_preset_label_map()
        return [label_map[preset] for preset in self.get_preset_values()]

    def get_preset_label(self, preset: str) -> str:
        return self.get_preset_label_map().get(preset, preset)

    def get_preset_from_label(self, label: str) -> str:
        for preset, display_label in self.get_preset_label_map().items():
            if label == display_label:
                return preset
        if label in self.get_preset_values():
            return label
        return self.PRESET_MANUAL

    def get_selected_preset(self) -> str:
        return self.get_preset_from_label(self.cb_preset.get())

    def set_selected_preset(self, preset: str) -> None:
        self.cb_preset.set(self.get_preset_label(preset))

    def get_audio_mode_label_map(self) -> Dict[str, str]:
        return {
            AUDIO_ENHANCEMENT_AUTO: self.t("audio_mode_auto"),
            AUDIO_ENHANCEMENT_DIFFICULT: self.t("audio_mode_difficult"),
            AUDIO_ENHANCEMENT_ALWAYS: self.t("audio_mode_always"),
            AUDIO_ENHANCEMENT_OFF: self.t("audio_mode_off"),
        }

    def get_audio_mode_display_values(self) -> List[str]:
        label_map = self.get_audio_mode_label_map()
        return [label_map[mode] for mode in self.backend.get_audio_enhancement_modes()]

    def get_audio_mode_label(self, mode: str) -> str:
        return self.get_audio_mode_label_map().get(mode, mode)

    def get_audio_mode_from_label(self, label: str) -> str:
        for mode, display_label in self.get_audio_mode_label_map().items():
            if label == display_label:
                return mode
        if label in AUDIO_ENHANCEMENT_CHOICES:
            return label
        return AUDIO_ENHANCEMENT_AUTO

    def get_selected_audio_mode(self) -> str:
        return self.get_audio_mode_from_label(self.cb_audio_enhancement.get())

    def set_selected_audio_mode(self, mode: str) -> None:
        self.cb_audio_enhancement.set(self.get_audio_mode_label(mode))

    def get_export_format_label_map(self) -> Dict[str, str]:
        return {
            self.backend.EXPORT_MD: self.t("format_md"),
            self.backend.EXPORT_TXT: self.t("format_txt"),
            self.backend.EXPORT_TXT_RAW: self.t("format_txt_raw"),
            self.backend.EXPORT_REPORT: self.t("format_report"),
            self.backend.EXPORT_SRT: self.t("format_srt"),
            self.backend.EXPORT_JSON: self.t("format_json"),
        }

    def get_export_format_label(self, export_format: str) -> str:
        return self.get_export_format_label_map().get(export_format, export_format)

    def get_export_format_from_label(self, label: str) -> str:
        for export_format, display_label in self.get_export_format_label_map().items():
            if label == display_label:
                return export_format
        known_formats = list(self.get_export_format_label_map().keys())
        if label in known_formats:
            return label
        return self.backend.EXPORT_MD

    def get_selected_export_format(self) -> str:
        return self.get_export_format_from_label(self.cb_format.get())

    def set_selected_export_format(self, export_format: str) -> None:
        self.cb_format.set(self.get_export_format_label(export_format))

    def _get_status_key_for_label(self, label: str) -> Optional[str]:
        candidate_keys = [
            "waiting",
            "preparing",
            "processing_in_progress",
            "finished",
            "stopped",
            "error",
            "stop_requested_progress",
        ]
        for translations in UI_TRANSLATIONS.values():
            for key in candidate_keys:
                if label == translations.get(key):
                    return key
        return None

    def translate_runtime_status(self, status: str) -> str:
        if self.ui_language == "fr":
            return status

        exact_map = {
            "Analyse qualite audio...": self.t("runtime_audio_analysis"),
            "Amelioration audio...": self.t("runtime_audio_enhancement"),
            "Demarrage de la transcription...": self.t("runtime_transcription_start"),
            "Transcription terminee": self.t("runtime_transcription_done"),
            "Traitement du fichier...": self.t("runtime_file_processing"),
            "Clustering des interlocuteurs...": self.t("runtime_diarization_clustering"),
            "Assignation des interlocuteurs au texte...": self.t("runtime_diarization_assign_text"),
            "Assignation des interlocuteurs...": self.t("runtime_diarization_assign"),
            "Diarisation terminee": self.t("runtime_diarization_done"),
        }
        if status in exact_map:
            return exact_map[status]

        if status.startswith("Transcription ") and status.endswith("%"):
            return self.t("runtime_transcription_percent", percent=status.split(" ", 1)[1])

        diarization_load_match = re.match(
            r"^Chargement audio diarisation \(([^)]+)\)\.\.\.$", status
        )
        if diarization_load_match:
            return self.t("runtime_diarization_load_audio", device=diarization_load_match.group(1))

        diarization_embeddings_match = re.match(
            r"^Calcul des embeddings interlocuteurs \(([^)]+)\)\.\.\.$", status
        )
        if diarization_embeddings_match:
            return self.t(
                "runtime_diarization_embeddings", device=diarization_embeddings_match.group(1)
            )

        return status

    def get_audio_profile_key(self, analysis: Optional[Dict[str, Any]]) -> str:
        if not analysis or not analysis.get("available", False):
            return "estimate_profile_correct"

        score = float(analysis.get("score", 0.0) or 0.0)
        snr_proxy = float(analysis.get("snr_proxy_db", 16.0) or 16.0)
        clipping_ratio = float(analysis.get("clipping_ratio", 0.0) or 0.0)
        silence_ratio = float(analysis.get("silence_ratio", 0.0) or 0.0)
        speech_ratio = analysis.get("speech_ratio")
        speech_ratio_value = None if speech_ratio is None else float(speech_ratio)

        if (
            score >= 4.5
            or snr_proxy < 12.0
            or clipping_ratio > 0.003
            or (speech_ratio_value is not None and speech_ratio_value < 0.22)
        ):
            return "estimate_profile_difficult"
        if score <= 1.5 and snr_proxy >= 18.0 and clipping_ratio < 0.001 and silence_ratio < 0.35:
            return "estimate_profile_clean"
        return "estimate_profile_correct"

    @staticmethod
    def get_audio_profile_time_factor(profile_key: str) -> float:
        return {
            "estimate_profile_clean": 0.92,
            "estimate_profile_correct": 1.0,
            "estimate_profile_difficult": 1.22,
        }.get(profile_key, 1.0)

    @staticmethod
    def get_audio_profile_quality_delta(profile_key: str) -> float:
        return {
            "estimate_profile_clean": 3.0,
            "estimate_profile_correct": 0.0,
            "estimate_profile_difficult": -9.0,
        }.get(profile_key, 0.0)

    def get_default_analysis_for_profile(self, profile_key: str) -> Dict[str, Any]:
        if profile_key == "estimate_profile_clean":
            return {
                "available": False,
                "rms_db": -21.0,
                "speech_ratio": 0.55,
                "snr_proxy_db": 23.0,
                "leading_silence_seconds": 0.2,
                "trailing_silence_seconds": 0.2,
            }
        if profile_key == "estimate_profile_difficult":
            return {
                "available": False,
                "rms_db": -31.0,
                "speech_ratio": 0.18,
                "snr_proxy_db": 9.5,
                "leading_silence_seconds": 2.6,
                "trailing_silence_seconds": 1.8,
            }
        return {
            "available": False,
            "rms_db": -24.5,
            "speech_ratio": 0.36,
            "snr_proxy_db": 16.0,
            "leading_silence_seconds": 0.7,
            "trailing_silence_seconds": 0.6,
        }

    def get_cached_audio_analysis(self, filepath: str) -> Optional[Dict[str, Any]]:
        try:
            stat_result = os.stat(filepath)
        except OSError:
            return None

        signature = (int(stat_result.st_mtime), int(stat_result.st_size))
        cached = self.audio_analysis_cache.get(filepath)
        if cached and cached.get("signature") == signature:
            return cached.get("analysis")

        try:
            analysis = self.backend.analyze_audio_quality(filepath)
        except Exception as exc:
            analysis = {
                "available": False,
                "quality": "inconnue",
                "score": 0.0,
                "should_enhance": False,
                "reasons": [str(exc)],
            }

        self.audio_analysis_cache[filepath] = {"signature": signature, "analysis": analysis}
        return analysis

    def get_reference_audio_context(self) -> Dict[str, Any]:
        if not self.files_to_process:
            profile_key = "estimate_profile_correct"
            return {"analysis": None, "profile_key": profile_key, "reference_name": None}

        reference_path = self.files_to_process[0]
        analysis = self.get_cached_audio_analysis(reference_path)
        profile_key = self.get_audio_profile_key(analysis)
        return {
            "analysis": analysis,
            "profile_key": profile_key,
            "reference_name": os.path.basename(reference_path),
        }

    def get_quality_label(self, quality_score: float) -> str:
        if quality_score >= 93.0:
            return self.t("estimate_quality_excellent")
        if quality_score >= 88.0:
            return self.t("estimate_quality_very_good")
        if quality_score >= 80.0:
            return self.t("estimate_quality_good")
        if quality_score >= 70.0:
            return self.t("estimate_quality_correct")
        return self.t("estimate_quality_limited")

    def estimate_preprocessing_impact(
        self,
        mode: str,
        profile_key: str,
        analysis: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        severity_index = {
            "estimate_profile_clean": 0,
            "estimate_profile_correct": 1,
            "estimate_profile_difficult": 2,
        }.get(profile_key, 1)

        impact_table: Dict[str, List[Tuple[int, int, int, int]]] = {
            AUDIO_ENHANCEMENT_OFF: [(0, 0, 0, 0), (0, 0, 0, 0), (0, 0, 0, 0)],
            AUDIO_ENHANCEMENT_AUTO: [(0, 2, 0, 2), (1, 4, 2, 6), (3, 7, 4, 8)],
            AUDIO_ENHANCEMENT_ALWAYS: [(0, 1, 6, 10), (2, 5, 6, 10), (4, 9, 7, 12)],
            AUDIO_ENHANCEMENT_DIFFICULT: [(0, 1, 10, 15), (3, 6, 9, 14), (6, 12, 10, 16)],
        }
        q_low, q_high, t_low, t_high = impact_table.get(mode, impact_table[AUDIO_ENHANCEMENT_AUTO])[
            severity_index
        ]

        if mode == AUDIO_ENHANCEMENT_AUTO and analysis and not bool(analysis.get("should_enhance")):
            q_low, q_high = 0, min(2, q_high)
            t_low, t_high = 0, min(3, t_high)

        settings_source = (
            analysis
            if analysis and analysis.get("available")
            else self.get_default_analysis_for_profile(profile_key)
        )
        settings = self.backend.compute_audio_profile_settings(
            settings_source, mode if mode != AUDIO_ENHANCEMENT_OFF else AUDIO_ENHANCEMENT_AUTO
        )
        return {
            "q_low": q_low,
            "q_high": q_high,
            "t_low": t_low,
            "t_high": t_high,
            "trim": "on" if settings.get("trim_enabled") else "off",
            "gain_db": round(float(settings.get("makeup_gain_db", 0.0) or 0.0), 1),
            "noise_floor_db": int(settings.get("noise_floor_db", -24)),
        }

    def build_estimation_text(self) -> str:
        context = self.get_reference_audio_context()
        analysis = context["analysis"]
        profile_key = context["profile_key"]
        profile_label = self.t(profile_key)
        runtime_label = self.backend.get_runtime_device_label_for_engine(self.cb_engine.get())
        current_audio_mode = self.get_selected_audio_mode()
        current_audio_mode_label = self.get_audio_mode_label(current_audio_mode)
        current_engine = self.cb_engine.get()
        current_model = self.cb_model.get()

        lines = [
            self.t("estimate_machine", runtime=runtime_label),
            self.t(
                "estimate_selection",
                engine=current_engine,
                model=current_model,
                audio_mode=current_audio_mode_label,
            ),
        ]

        if analysis and analysis.get("available"):
            lines.append(
                self.t(
                    "estimate_reference_file",
                    name=context["reference_name"] or "?",
                    profile=profile_label,
                    score=f"{float(analysis.get('score', 0.0) or 0.0):.1f}",
                    snr=f"{float(analysis.get('snr_proxy_db', 0.0) or 0.0):.1f}",
                    silence=int(round(float(analysis.get("silence_ratio", 0.0) or 0.0) * 100.0)),
                )
            )
        elif context["reference_name"]:
            lines.append(self.t("estimate_reference_unavailable", profile=profile_label))
        else:
            lines.append(self.t("estimate_reference_none", profile=profile_label))

        lines.append(self.t("estimate_audio_shift"))
        lines.append("")
        lines.append(self.t("estimate_models_header"))

        selected_mode_impact = self.estimate_preprocessing_impact(
            current_audio_mode, profile_key, analysis
        )
        selected_time_multiplier = 1.0 + (
            (selected_mode_impact["t_low"] + selected_mode_impact["t_high"]) / 200.0
        )
        selected_quality_gain = (
            selected_mode_impact["q_low"] + selected_mode_impact["q_high"]
        ) / 2.0
        profile_time_factor = self.get_audio_profile_time_factor(profile_key)
        profile_quality_delta = self.get_audio_profile_quality_delta(profile_key)

        for engine_name in self.backend.get_available_engines():
            engine_profiles = MODEL_ESTIMATE_PROFILES.get(engine_name, {})
            for model_name in self.backend.get_models_for_engine(engine_name):
                model_profile = engine_profiles.get(model_name)
                if not model_profile:
                    continue
                runtime_device = self.backend.get_runtime_device_for_engine(engine_name)
                base_minutes = (
                    model_profile["minutes_cuda"]
                    if runtime_device == "cuda"
                    else model_profile["minutes_cpu"]
                )
                estimated_minutes = base_minutes * profile_time_factor * selected_time_multiplier
                minutes_low = max(1, int(round(estimated_minutes * 0.92)))
                minutes_high = max(minutes_low, int(round(estimated_minutes * 1.10)))
                quality_score = max(
                    45.0,
                    min(
                        99.0,
                        model_profile["quality"] + profile_quality_delta + selected_quality_gain,
                    ),
                )
                engine_short = "FW" if engine_name == self.backend.ENGINE_FASTER else "OAI"
                lines.append(
                    f"- {engine_short} {model_name}: {minutes_low}-{minutes_high} min | "
                    f"{int(round(quality_score))}/100 ({self.get_quality_label(quality_score)})"
                )

        lines.append("")
        lines.append(self.t("estimate_preprocessing_header"))
        for mode in self.backend.get_audio_enhancement_modes():
            impact = self.estimate_preprocessing_impact(mode, profile_key, analysis)
            lines.append(
                self.t(
                    "estimate_preprocessing_line",
                    mode=self.get_audio_mode_label(mode),
                    q_low=impact["q_low"],
                    q_high=impact["q_high"],
                    t_low=impact["t_low"],
                    t_high=impact["t_high"],
                    trim=impact["trim"],
                    gain=f"{impact['gain_db']:.1f}",
                    noise=impact["noise_floor_db"],
                )
            )

        return "\n".join(lines).strip()

    def refresh_estimation_view(self) -> None:
        estimation_text = self.build_estimation_text()
        self.txt_estimate.configure(state="normal")
        self.txt_estimate.delete("1.0", "end")
        self.txt_estimate.insert("end", estimation_text)
        self.txt_estimate.configure(state="disabled")

    def apply_ui_language(self) -> None:
        current_preset = self.config_data.get("preset", self.PRESET_FAST)
        if hasattr(self, "cb_preset"):
            current_preset = self.get_selected_preset()
        current_audio_mode = self.config_data.get("audio_enhancement_mode", AUDIO_ENHANCEMENT_AUTO)
        if hasattr(self, "cb_audio_enhancement"):
            current_audio_mode = self.get_selected_audio_mode()
        current_export_format = self.config_data.get("export_format", self.backend.EXPORT_MD)
        if hasattr(self, "cb_format"):
            current_export_format = self.get_selected_export_format()

        self.title(self.t("app_title"))
        self.lbl_settings_title.configure(text=self.t("settings_title"))
        self.lbl_ui_language.configure(text=self.t("ui_language"))
        self.cb_ui_language.configure(values=self.get_ui_language_values())
        self.cb_ui_language.set(self.get_ui_language_label(self.ui_language))
        self.switch_advanced.configure(text=self.t("advanced_mode"))

        for section in self.section_bodies:
            section._section_title_label.configure(text=self.t(section._section_title_key))

        self.lbl_preset.configure(text=self.t("preset"))
        self.lbl_transcript_language.configure(text=self.t("language"))
        self.lbl_engine_label.configure(text=self.t("engine"))
        self.lbl_model_label.configure(text=self.t("model"))
        self.lbl_audio_preprocessing.configure(text=self.t("preprocessing"))
        self.chk_diarization.configure(text=self.t("separate_speakers"))
        self.lbl_speakers_label.configure(text=self.t("speaker_count"))
        self.lbl_format.configure(text=self.t("format"))
        self.chk_resume.configure(text=self.t("ignore_existing_outputs"))

        self.cb_preset.configure(values=self.get_preset_display_values())
        self.set_selected_preset(current_preset)
        self.cb_audio_enhancement.configure(values=self.get_audio_mode_display_values())
        self.set_selected_audio_mode(str(current_audio_mode))
        self.refresh_export_choices(preferred_format=str(current_export_format))

        self.btn_add.configure(text=self.t("add_media"))
        self.btn_clear.configure(text=self.t("clear_list"))
        self.btn_run.configure(text=self.t("run_in_progress") if self.is_running else self.t("run"))
        self.btn_open_output.configure(text=self.t("open_transcription"))
        self.btn_open_folder.configure(text=self.t("open_folder"))
        self.btn_stop.configure(text=self.t("stop"))
        self.lbl_estimate_title.configure(text=self.t("estimate_title"))

        current_progress_label = self.lbl_progress.cget("text")
        status_key = self._get_status_key_for_label(str(current_progress_label))
        if status_key:
            self.lbl_progress.configure(text=self.t(status_key))
        elif not self.is_running:
            self.lbl_progress.configure(text=self.t("waiting"))

        self.refresh_file_list()
        self.refresh_hint()
        self.refresh_estimation_view()
        self.after(0, self.ensure_window_fits_content)

    def setup_ui(self) -> None:
        self.frame_config = ctk.CTkFrame(self, fg_color="transparent")
        self.frame_config.pack(fill="x", padx=12, pady=(12, 8))

        header_row = ctk.CTkFrame(self.frame_config, fg_color="transparent")
        header_row.pack(fill="x", pady=(0, 4))

        header_text = ctk.CTkFrame(header_row, fg_color="transparent")
        header_text.pack(side="left", fill="x", expand=True)
        self.lbl_settings_title = ctk.CTkLabel(
            header_text, text=self.t("settings_title"), font=("Roboto", 18, "bold")
        )
        self.lbl_settings_title.pack(anchor="w")

        header_controls = ctk.CTkFrame(header_row, fg_color="transparent")
        header_controls.pack(side="right", pady=(2, 0))

        self.lbl_ui_language = ctk.CTkLabel(
            header_controls, text=self.t("ui_language"), font=("Roboto", 11, "bold")
        )
        self.lbl_ui_language.pack(side="left", padx=(0, 6))

        self.cb_ui_language = ctk.CTkComboBox(
            header_controls,
            width=110,
            values=self.get_ui_language_values(),
            command=self.on_ui_language_change,
        )
        self.cb_ui_language.set(self.get_ui_language_label(self.ui_language))
        self.cb_ui_language.pack(side="left")

        self.switch_advanced = ctk.CTkSwitch(
            header_controls,
            text=self.t("advanced_mode"),
            variable=self.var_advanced_mode,
            onvalue=True,
            offvalue=False,
            command=self.on_advanced_mode_toggle,
        )
        self.switch_advanced.pack(side="left", padx=(12, 0))

        settings_grid = ctk.CTkFrame(self.frame_config, fg_color="transparent")
        settings_grid.pack(fill="x")
        for index in range(2):
            settings_grid.grid_columnconfigure(index, weight=1, uniform="settings")

        transcription_section = self.create_settings_section(
            settings_grid,
            "section_transcription",
            "Preset simple, reglages fins en mode avance.",
            row=0,
            column=0,
        )
        for index in range(2):
            transcription_section.grid_columnconfigure(index, weight=1)

        self.lbl_preset = ctk.CTkLabel(
            transcription_section, text=self.t("preset"), font=("Roboto", 12, "bold")
        )
        self.lbl_preset.grid(row=0, column=0, sticky="w", pady=(0, 4))
        self.lbl_transcript_language = ctk.CTkLabel(
            transcription_section, text=self.t("language"), font=("Roboto", 12, "bold")
        )
        self.lbl_transcript_language.grid(row=0, column=1, sticky="w", pady=(0, 4), padx=(10, 0))
        self.cb_preset = ctk.CTkComboBox(
            transcription_section,
            width=220,
            values=self.get_preset_display_values(),
            command=self.on_preset_change,
        )
        self.set_selected_preset(str(self.config_data.get("preset", self.PRESET_FAST)))
        self.cb_preset.grid(row=1, column=0, sticky="we")

        self.cb_lang = ctk.CTkComboBox(
            transcription_section,
            width=150,
            values=["auto", "fr", "en", "es", "de", "it", "pt", "nl", "ja"],
            command=lambda _choice=None: self.refresh_hint(),
        )
        self.cb_lang.set(self.config_data["language"])
        self.cb_lang.grid(row=1, column=1, sticky="we", padx=(10, 0))

        self.lbl_engine_label = ctk.CTkLabel(
            transcription_section, text=self.t("engine"), font=("Roboto", 12, "bold")
        )
        self.lbl_engine_label.grid(row=2, column=0, sticky="w", pady=(10, 4))
        self.lbl_model_label = ctk.CTkLabel(
            transcription_section, text=self.t("model"), font=("Roboto", 12, "bold")
        )
        self.lbl_model_label.grid(row=2, column=1, sticky="w", pady=(10, 4), padx=(10, 0))
        self.cb_engine = ctk.CTkComboBox(
            transcription_section,
            width=240,
            values=self.backend.get_available_engines(),
            command=self.on_engine_change,
        )
        self.cb_engine.set(self.config_data["engine"])
        self.cb_engine.grid(row=3, column=0, sticky="we")

        self.cb_model = ctk.CTkComboBox(
            transcription_section, width=210, values=["turbo"], command=self.on_model_change
        )
        self.cb_model.set(self.config_data["model_size"])
        self.cb_model.grid(row=3, column=1, sticky="we", padx=(10, 0))

        self.lbl_device = ctk.CTkLabel(
            transcription_section,
            text="",
            anchor="w",
            text_color="#2563EB",
            font=("Consolas", 11, "bold"),
        )
        self.lbl_device.grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 0))

        audio_section = self.create_settings_section(
            settings_grid,
            "section_audio",
            "Nettoyage sobre avant transcription.",
            row=0,
            column=1,
        )
        audio_section.grid_columnconfigure(0, weight=1)

        self.lbl_audio_preprocessing = ctk.CTkLabel(
            audio_section, text=self.t("preprocessing"), font=("Roboto", 12, "bold")
        )
        self.lbl_audio_preprocessing.grid(row=0, column=0, sticky="w", pady=(0, 4))
        self.cb_audio_enhancement = ctk.CTkComboBox(
            audio_section,
            width=240,
            values=self.get_audio_mode_display_values(),
            command=lambda _choice=None: self.refresh_hint(),
        )
        self.set_selected_audio_mode(
            normalize_audio_enhancement_mode(
                self.config_data.get("audio_enhancement_mode", AUDIO_ENHANCEMENT_AUTO)
            )
        )
        self.cb_audio_enhancement.grid(row=1, column=0, sticky="we")

        speakers_section = self.create_settings_section(
            settings_grid,
            "section_speakers",
            "Separation des voix si necessaire.",
            row=1,
            column=0,
        )
        speakers_section.grid_columnconfigure(0, weight=1)
        speakers_section.grid_columnconfigure(1, weight=1)

        self.chk_diarization = ctk.CTkCheckBox(
            speakers_section,
            text=self.t("separate_speakers"),
            variable=self.var_diarization,
            onvalue=True,
            offvalue=False,
            command=self.refresh_hint,
        )
        self.chk_diarization.grid(row=0, column=0, columnspan=2, sticky="w")

        self.lbl_speakers_label = ctk.CTkLabel(
            speakers_section, text=self.t("speaker_count"), font=("Roboto", 12, "bold")
        )
        self.lbl_speakers_label.grid(row=1, column=0, sticky="w", pady=(8, 4))
        self.cb_speakers = ctk.CTkComboBox(
            speakers_section,
            width=120,
            values=["Auto", "2", "3", "4", "5"],
            command=lambda _choice=None: self.refresh_hint(),
        )
        self.cb_speakers.set(self.config_data.get("speaker_count", "Auto"))
        self.cb_speakers.grid(row=2, column=0, sticky="w")

        output_section = self.create_settings_section(
            settings_grid,
            "section_output",
            "Format et reprise des fichiers deja traites.",
            row=1,
            column=1,
        )
        output_section.grid_columnconfigure(0, weight=1)

        self.lbl_format = ctk.CTkLabel(
            output_section, text=self.t("format"), font=("Roboto", 12, "bold")
        )
        self.lbl_format.grid(row=0, column=0, sticky="w", pady=(0, 4))
        self.cb_format = ctk.CTkComboBox(
            output_section,
            width=220,
            values=[self.get_export_format_label(self.backend.EXPORT_TXT)],
            command=lambda _choice=None: self.refresh_hint(),
        )
        self.set_selected_export_format(str(self.config_data["export_format"]))
        self.cb_format.grid(row=1, column=0, sticky="we")

        self.chk_resume = ctk.CTkCheckBox(
            output_section,
            text=self.t("ignore_existing_outputs"),
            variable=self.var_resume,
            onvalue=True,
            offvalue=False,
            command=self.refresh_hint,
        )
        self.chk_resume.grid(row=2, column=0, sticky="w", pady=(8, 0))

        self.section_bodies = [
            transcription_section,
            audio_section,
            speakers_section,
            output_section,
        ]

        if not HAS_LOCAL_DIARIZATION:
            self.chk_diarization.configure(state="disabled")
            self.cb_speakers.configure(state="disabled")

        self.frame_files = ctk.CTkFrame(self)
        self.frame_files.pack(fill="x", padx=12, pady=(0, 8))

        self.lbl_files = ctk.CTkLabel(
            self.frame_files,
            text=self.t("files_to_process_count", count=0),
            font=("Roboto", 14, "bold"),
        )
        self.lbl_files.pack(pady=(4, 2))

        self.txt_files = ctk.CTkTextbox(self.frame_files, state="disabled", height=64)
        self.txt_files.pack(fill="x", padx=8, pady=(2, 4))

        btn_box = ctk.CTkFrame(self.frame_files, fg_color="transparent")
        btn_box.pack(fill="x", pady=(0, 4))

        self.btn_add = ctk.CTkButton(
            btn_box,
            text=self.t("add_media"),
            command=self.add_files,
            fg_color="#2CC985",
            hover_color="#25A971",
        )
        self.btn_add.pack(side="left", padx=8)

        self.btn_clear = ctk.CTkButton(
            btn_box,
            text=self.t("clear_list"),
            command=self.clear_files,
            fg_color="#E74C3C",
            hover_color="#C0392B",
        )
        self.btn_clear.pack(side="right", padx=8)

        self.action_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.action_frame.pack(fill="x", padx=12, pady=(0, 8))

        self.btn_run = ctk.CTkButton(
            self.action_frame,
            text=self.t("run"),
            command=self.start_thread,
            height=40,
            font=("Roboto", 15, "bold"),
        )
        self.btn_run.pack(side="left", fill="x", expand=True)

        self.btn_open_output = ctk.CTkButton(
            self.action_frame,
            text=self.t("open_transcription"),
            command=self.open_last_output_file,
            width=168,
            height=40,
            state="disabled",
        )
        self.btn_open_output.pack(side="right", padx=(10, 0))

        self.btn_open_folder = ctk.CTkButton(
            self.action_frame,
            text=self.t("open_folder"),
            command=self.open_last_output_folder,
            width=146,
            height=40,
            state="disabled",
        )
        self.btn_open_folder.pack(side="right", padx=(10, 0))

        self.btn_stop = ctk.CTkButton(
            self.action_frame,
            text=self.t("stop"),
            command=self.request_stop,
            width=110,
            height=40,
            state="disabled",
            fg_color="#E67E22",
            hover_color="#CA6F1E",
        )
        self.btn_stop.pack(side="right", padx=(10, 0))

        self.frame_log = ctk.CTkFrame(self, height=170)
        self.frame_log.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.frame_log.grid_propagate(False)
        self.frame_log.grid_columnconfigure(0, weight=1)
        self.frame_log.grid_rowconfigure(0, weight=1)
        self.frame_log.grid_rowconfigure(2, weight=2)

        self.txt_log = ctk.CTkTextbox(self.frame_log, state="disabled", font=("Consolas", 11))
        self.txt_log.grid(row=0, column=0, sticky="nsew", padx=5, pady=(5, 4))

        self.lbl_estimate_title = ctk.CTkLabel(
            self.frame_log, text=self.t("estimate_title"), anchor="w", font=("Roboto", 12, "bold")
        )
        self.lbl_estimate_title.grid(row=1, column=0, sticky="ew", padx=5, pady=(0, 2))

        self.txt_estimate = ctk.CTkTextbox(self.frame_log, state="disabled", font=("Consolas", 10))
        self.txt_estimate.grid(row=2, column=0, sticky="nsew", padx=5, pady=(0, 4))

        self.lbl_progress = ctk.CTkLabel(self.frame_log, text=self.t("waiting"), anchor="w")
        self.lbl_progress.grid(row=3, column=0, sticky="ew", padx=5, pady=(0, 2))

        self.progress_bar = ctk.CTkProgressBar(self.frame_log, mode="determinate")
        self.progress_bar.grid(row=4, column=0, sticky="ew", padx=5, pady=(0, 5))
        self.progress_bar.set(0)
        self.update_advanced_mode_visibility()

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

        if event_type == "outputs":
            self.last_exported_paths = list(payload.get("paths", []))
            state = "normal" if self.last_exported_paths else "disabled"
            self.btn_open_output.configure(state=state)
            self.btn_open_folder.configure(state=state)
            return

        if event_type == "progress":
            value = max(0.0, min(1.0, float(payload.get("value", 0.0))))
            self.progress_bar.set(value)
            self.lbl_progress.configure(
                text=payload.get("status", self.t("processing_in_progress"))
            )
            return

        if event_type == "finish":
            self.set_running_state(False)
            self.progress_bar.set(float(payload.get("value", 1.0)))
            self.lbl_progress.configure(text=payload.get("status", self.t("finished")))
            summary = payload.get("summary", "")
            if summary:
                self.log(summary)

            if payload.get("error"):
                messagebox.showerror(self.t("error"), payload["error"])
            elif payload.get("cancelled"):
                messagebox.showwarning(
                    self.t("stopped"), payload.get("dialog", self.t("processing_interrupted"))
                )
            else:
                messagebox.showinfo(
                    self.t("success"), payload.get("dialog", self.t("processing_finished_success"))
                )

    def set_running_state(self, is_running: bool) -> None:
        self.is_running = is_running
        if is_running:
            self.btn_run.configure(state="disabled", text=self.t("run_in_progress"))
            self.btn_add.configure(state="disabled")
            self.btn_clear.configure(state="disabled")
            self.btn_stop.configure(state="normal")
            self.cb_ui_language.configure(state="disabled")
            self.switch_advanced.configure(state="disabled")
            self.cb_preset.configure(state="disabled")
            self.cb_engine.configure(state="disabled")
            self.cb_model.configure(state="disabled")
            self.cb_lang.configure(state="disabled")
            self.cb_format.configure(state="disabled")
            self.cb_audio_enhancement.configure(state="disabled")
            self.chk_resume.configure(state="disabled")
            self.chk_diarization.configure(state="disabled")
            self.cb_speakers.configure(state="disabled")
            self.btn_open_output.configure(state="disabled")
            self.btn_open_folder.configure(state="disabled")
        else:
            self.btn_run.configure(state="normal", text=self.t("run"))
            self.btn_add.configure(state="normal")
            self.btn_clear.configure(state="normal")
            self.btn_stop.configure(state="disabled")
            self.cb_ui_language.configure(state="normal")
            self.switch_advanced.configure(state="normal")
            self.cb_preset.configure(state="normal")
            self.cb_engine.configure(state="normal")
            self.cb_model.configure(state="normal")
            self.cb_lang.configure(state="normal")
            self.cb_format.configure(state="normal")
            self.cb_audio_enhancement.configure(state="normal")
            self.chk_resume.configure(state="normal")
            if HAS_LOCAL_DIARIZATION:
                self.chk_diarization.configure(state="normal")
                self.cb_speakers.configure(
                    state="normal" if self.var_diarization.get() else "disabled"
                )
            state = "normal" if self.last_exported_paths else "disabled"
            self.btn_open_output.configure(state=state)
            self.btn_open_folder.configure(state=state)
            self.update_advanced_mode_visibility()

    def on_ui_language_change(self, _choice: Optional[str] = None) -> None:
        selected_language = self.get_ui_language_from_label(self.cb_ui_language.get())
        if selected_language == self.ui_language:
            return
        self.ui_language = selected_language
        self.config_data["ui_language"] = selected_language
        self.apply_ui_language()
        self.save_settings()

    def add_files(self) -> None:
        files = filedialog.askopenfilenames(
            filetypes=[
                ("Media", "*.mp3 *.wav *.m4a *.mp4 *.mkv *.flac *.webm"),
                (self.t("filetype_all"), "*.*"),
            ]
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
        self.lbl_files.configure(
            text=self.t("files_to_process_count", count=len(self.files_to_process))
        )
        self.refresh_estimation_view()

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

        screen_width = max(1024, self.winfo_screenwidth())
        screen_height = max(720, self.winfo_screenheight())
        self.minsize(960, 640)
        max_width = max(960, screen_width - 60)
        max_height = max(640, screen_height - 60)
        target_width = min(max(1040, self.winfo_reqwidth() + 16), max_width)
        preferred_height_cap = min(max_height, 780)
        target_height = min(max(680, self.winfo_reqheight() + 16), preferred_height_cap)

        current_width = self.winfo_width()
        current_height = self.winfo_height()
        new_width = current_width
        new_height = current_height
        if current_width < target_width or current_width > max_width:
            new_width = min(max(current_width, target_width), max_width)
        if current_height < target_height or current_height > max_height:
            new_height = min(max(current_height, target_height), max_height)
        if new_width != current_width or new_height != current_height:
            self.geometry(f"{new_width}x{new_height}")

    def update_advanced_mode_visibility(self) -> None:
        visible = bool(self.var_advanced_mode.get())
        advanced_widgets = [
            self.lbl_engine_label,
            self.cb_engine,
            self.lbl_model_label,
            self.cb_model,
            self.lbl_device,
            self.chk_resume,
            self.lbl_speakers_label,
            self.cb_speakers,
        ]
        for widget in advanced_widgets:
            if visible:
                widget.grid()
            else:
                widget.grid_remove()
        self.after(0, self.ensure_window_fits_content)

    def on_advanced_mode_toggle(self) -> None:
        self.update_advanced_mode_visibility()
        self.refresh_hint()

    def open_last_output_file(self) -> None:
        if not self.last_exported_paths:
            return
        try:
            os.startfile(self.last_exported_paths[-1])  # type: ignore[attr-defined]
        except Exception as exc:
            messagebox.showerror(self.t("open_impossible"), str(exc))

    def open_last_output_folder(self) -> None:
        if not self.last_exported_paths:
            return
        try:
            os.startfile(os.path.dirname(self.last_exported_paths[-1]))  # type: ignore[attr-defined]
        except Exception as exc:
            messagebox.showerror(self.t("open_impossible"), str(exc))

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
            self.set_selected_preset(preset)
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
            self.set_selected_preset(inferred)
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

        preset = self.get_selected_preset()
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

    def refresh_export_choices(
        self, initial_load: bool = False, preferred_format: Optional[str] = None
    ) -> None:
        engine = self.cb_engine.get()
        model = self.cb_model.get()
        format_values = self.backend.get_export_formats_for(engine, model)

        selected_format = preferred_format or self.get_selected_export_format()
        if initial_load and self.config_data.get("export_format") in format_values:
            selected_format = self.config_data["export_format"]
        if selected_format not in format_values:
            selected_format = format_values[0]

        self.cb_format.configure(
            values=[self.get_export_format_label(format_name) for format_name in format_values]
        )
        self.set_selected_export_format(selected_format)

    def refresh_hint(self) -> None:
        engine = self.cb_engine.get()
        runtime_label = self.backend.get_runtime_device_label_for_engine(engine)
        self.lbl_device.configure(text=f"{self.t('execution_prefix')}: {runtime_label}")

        if self.worker_thread is None or not self.worker_thread.is_alive():
            if HAS_LOCAL_DIARIZATION:
                self.cb_speakers.configure(
                    state="normal" if self.var_diarization.get() else "disabled"
                )
        self.refresh_estimation_view()

    def save_settings(self) -> None:
        ConfigManager.save(
            {
                "preset": self.get_selected_preset(),
                "engine": self.cb_engine.get(),
                "model_size": self.cb_model.get(),
                "ui_language": self.ui_language,
                "language": self.cb_lang.get(),
                "export_format": self.get_selected_export_format(),
                "audio_enhancement_mode": self.get_selected_audio_mode(),
                "advanced_mode": bool(self.var_advanced_mode.get()),
                "resume_enabled": bool(self.var_resume.get()),
                "use_diarization": bool(self.var_diarization.get()),
                "speaker_count": self.cb_speakers.get(),
            }
        )

    def get_existing_output_paths(self, filepath: str, format_choice: str) -> List[str]:
        extension = self.backend.get_extension_for_format(format_choice)
        directory = os.path.dirname(filepath)
        stem = os.path.splitext(os.path.basename(filepath))[0]
        patterns = [
            os.path.join(directory, f"{stem}{extension}"),
            os.path.join(directory, f"{stem}__*{extension}"),
            os.path.join(directory, f"{stem}-*{extension}"),
        ]
        matches: List[str] = []
        for pattern in patterns:
            matches.extend(glob.glob(pattern))
        filtered: List[str] = []
        for path in matches:
            if not os.path.isfile(path):
                continue
            basename = os.path.basename(path).lower()
            is_report = "__compte-rendu" in basename
            is_raw_txt = "__brut" in basename
            if format_choice == self.backend.EXPORT_REPORT and not is_report:
                continue
            if format_choice == self.backend.EXPORT_MD and is_report:
                continue
            if format_choice == self.backend.EXPORT_TXT_RAW and not is_raw_txt:
                continue
            if format_choice == self.backend.EXPORT_TXT and is_raw_txt:
                continue
            filtered.append(path)
        return sorted(set(filtered))

    def start_thread(self) -> None:
        if not self.files_to_process:
            messagebox.showwarning(self.t("warning"), self.t("no_file_selected"))
            return

        if self.worker_thread and self.worker_thread.is_alive():
            messagebox.showwarning(self.t("warning"), self.t("processing_already_running"))
            return

        self.save_settings()
        self.cancel_requested.clear()
        self.progress_bar.set(0)
        self.lbl_progress.configure(text=self.t("preparing"))
        self.last_exported_paths = []
        self.btn_open_output.configure(state="disabled")
        self.btn_open_folder.configure(state="disabled")
        self.set_running_state(True)
        self.log(self.t("local_processing_started"))

        engine_choice = self.cb_engine.get()
        model_choice = self.cb_model.get()
        lang_choice = self.cb_lang.get()
        format_choice = self.get_selected_export_format()
        audio_enhancement_mode = self.get_selected_audio_mode()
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
            self.queue_ui_event("log", message=self.t("stop_requested_log"))
            self.queue_ui_event(
                "progress", value=self.progress_bar.get(), status=self.t("stop_requested_progress")
            )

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
            self.queue_ui_event("outputs", paths=[])
            self.backend.load_model(
                engine_choice,
                model_choice,
                lambda msg: self.queue_ui_event("log", message=f"[MODELE] {msg}"),
            )

            for index, filepath in enumerate(files_to_process, start=1):
                if self.cancel_requested.is_set():
                    raise InterruptedError("Traitement interrompu.")

                existing_outputs = self.get_existing_output_paths(filepath, format_choice)
                if resume_enabled and existing_outputs:
                    skipped += 1
                    last_overall_value = index / total_files
                    self.queue_ui_event(
                        "log",
                        message=f"[SORTIE] Ignore (deja present): {os.path.basename(existing_outputs[0])}",
                    )
                    self.queue_ui_event(
                        "progress",
                        value=last_overall_value,
                        status=self.t("progress_skipped", index=index, total=total_files),
                    )
                    continue

                self.queue_ui_event(
                    "log",
                    message=f"[FICHIER] --- {index}/{total_files} | {os.path.basename(filepath)} ---",
                )

                def on_file_progress(file_value: float, status: str) -> None:
                    nonlocal last_overall_value
                    overall = ((index - 1) + max(0.0, min(1.0, file_value))) / total_files
                    last_overall_value = overall
                    translated_status = self.translate_runtime_status(status)
                    self.queue_ui_event(
                        "progress",
                        value=overall,
                        status=f"{index}/{total_files} - {translated_status}",
                    )

                start_time = time.time()
                prepared_audio: Optional[PreparedAudio] = None
                exported_path: Optional[str] = None
                stage_times: Dict[str, float] = {}
                try:
                    audio_started = time.time()
                    prepared_audio = self.backend.prepare_audio(
                        filepath,
                        audio_enhancement_mode,
                        lambda msg: self.queue_ui_event("log", message=f"[AUDIO] {msg}"),
                        callback_progress=lambda value, status: on_file_progress(
                            value * 0.10, status
                        ),
                        cancel_requested=self.cancel_requested.is_set,
                    )
                    stage_times["audio"] = time.time() - audio_started
                    self.queue_ui_event(
                        "log", message=f"[AUDIO] Etape terminee en {stage_times['audio']:.2f}s."
                    )

                    transcription_started = time.time()
                    result = self.backend.transcribe(
                        prepared_audio.processing_path if prepared_audio else filepath,
                        lang_choice,
                        lambda msg: self.queue_ui_event("log", message=f"[TRANSCRIPTION] {msg}"),
                        callback_progress=lambda value, status: on_file_progress(
                            0.10 + (value * (0.58 if use_diarization else 0.72)),
                            status,
                        ),
                        cancel_requested=self.cancel_requested.is_set,
                    )
                    stage_times["transcription"] = time.time() - transcription_started
                    self.queue_ui_event(
                        "log",
                        message=f"[TRANSCRIPTION] Etape terminee en {stage_times['transcription']:.2f}s.",
                    )
                    result["audio_preprocessing"] = (
                        prepared_audio.analysis if prepared_audio else None
                    )
                    result["source_path"] = filepath
                    if self.cancel_requested.is_set():
                        raise InterruptedError("Traitement interrompu.")

                    if use_diarization:
                        try:
                            diarization_started = time.time()
                            labeled_segments = self.backend.diarize_segments(
                                prepared_audio.processing_path if prepared_audio else filepath,
                                result.get("segments", []),
                                speaker_count,
                                lambda msg: self.queue_ui_event(
                                    "log", message=f"[DIARISATION] {msg}"
                                ),
                                callback_progress=lambda value, status: on_file_progress(
                                    0.68 + (value * 0.18), status
                                ),
                                cancel_requested=self.cancel_requested.is_set,
                            )
                            stage_times["diarisation"] = time.time() - diarization_started
                            self.queue_ui_event(
                                "log",
                                message=f"[DIARISATION] Etape terminee en {stage_times['diarisation']:.2f}s.",
                            )
                            result["segments"] = labeled_segments
                            result["text"] = build_transcript_text(labeled_segments)
                        except InterruptedError:
                            raise
                        except Exception as diarization_error:
                            self.queue_ui_event(
                                "log",
                                message=f"[WARN][DIARISATION] Ignoree sur {os.path.basename(filepath)}: {diarization_error}",
                            )

                    export_started = time.time()
                    exported_path = self.backend.export_file(result, filepath, format_choice)
                    stage_times["export"] = time.time() - export_started
                    processed += 1
                    elapsed = time.time() - start_time
                    last_overall_value = index / total_files
                    self.queue_ui_event("outputs", paths=[exported_path] if exported_path else [])
                    self.queue_ui_event(
                        "log",
                        message=f"[EXPORT] Sortie ecrite: {os.path.basename(exported_path) if exported_path else '?'}",
                    )
                    self.queue_ui_event(
                        "log",
                        message=f"[EXPORT] Etape terminee en {stage_times.get('export', 0.0):.2f}s.",
                    )
                    uncertain_count = len(
                        collect_uncertain_segments(result.get("segments", []) or [])
                    )
                    word_count = len(str(result.get("text", "")).split())
                    step_summary = ", ".join(
                        f"{name}={duration:.1f}s" for name, duration in stage_times.items()
                    )
                    self.queue_ui_event(
                        "log",
                        message=(
                            f"[BILAN] {os.path.basename(filepath)} | mots={word_count} | "
                            f"incertains={uncertain_count} | etapes: {step_summary} | total={elapsed:.2f}s"
                        ),
                    )
                    self.queue_ui_event(
                        "progress",
                        value=last_overall_value,
                        status=self.t("progress_done", index=index, total=total_files),
                    )
                except InterruptedError:
                    raise
                except Exception as exc:
                    failed += 1
                    last_overall_value = index / total_files
                    self.queue_ui_event(
                        "log", message=f"[ERREUR] {os.path.basename(filepath)}: {exc}"
                    )
                    self.queue_ui_event(
                        "progress",
                        value=last_overall_value,
                        status=self.t("progress_error", index=index, total=total_files),
                    )
                finally:
                    if prepared_audio is not None:
                        prepared_audio.cleanup()

            summary = self.t("summary_counts", processed=processed, skipped=skipped, failed=failed)
            self.queue_ui_event(
                "finish",
                value=1.0,
                status=self.t("finished"),
                summary=summary,
                dialog=self.t("processing_finished_success"),
                cancelled=False,
            )
        except InterruptedError:
            summary = self.t(
                "summary_interrupted", processed=processed, skipped=skipped, failed=failed
            )
            self.queue_ui_event(
                "finish",
                value=last_overall_value,
                status=self.t("stopped"),
                summary=summary,
                dialog=self.t("processing_interrupted"),
                cancelled=True,
            )
        except Exception as exc:
            self.queue_ui_event("log", message=self.t("critical_error_log", error=exc))
            self.queue_ui_event(
                "finish",
                value=last_overall_value,
                status=self.t("error"),
                summary=self.t("critical_error_summary"),
                error=str(exc),
            )

    def on_close(self) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            should_close = messagebox.askyesno(
                self.t("close_title"),
                self.t("close_running_question"),
            )
            if not should_close:
                return
            self.cancel_requested.set()
        self.destroy()


if __name__ == "__main__":
    app = ModernApp()
    app.mainloop()
