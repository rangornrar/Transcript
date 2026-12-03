"""Configuration V10 tolérante aux anciennes préférences JSON."""

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path


def normalize_engine(value: object) -> str:
    normalized = str(value or "").strip().lower()
    if "faster" in normalized:
        return "faster-whisper"
    if "openai" in normalized:
        return "openai-whisper"
    if "transformers" in normalized:
        return "transformers"
    if normalized in {"whisper", "whisper local"} or "whisper" in normalized:
        # L'ancien libellé « whisper » désigne le paquet OpenAI Whisper.
        # Ne pas substituer silencieusement Faster-Whisper au choix de l'utilisateur.
        return "openai-whisper"
    return (
        normalized
        if normalized in {"auto", "faster-whisper", "openai-whisper", "transformers"}
        else "auto"
    )


@dataclass
class AppSettings:
    version: int = 10
    engine: str = "openai-whisper"
    model: str = "large-v3"
    language: str = "auto"
    diarization: bool = False
    preset: str = "Precision"
    ui_language: str = "fr"
    audio_enhancement_mode: str = "Auto (prudent)"
    resume_enabled: bool = True
    speaker_count: str = "Auto"
    export_format: str = "TXT (Brut)"
    advanced_mode: bool = False
    output_dir: str = ""
    theme: str = "dark"
    max_parallel_jobs: int = 1
    chunk_seconds: int = 900
    overlap_seconds: float = 1.5
    vocabulary: list[str] = field(default_factory=list)
    context: str = ""
    participants: list[str] = field(default_factory=list)
    second_pass_enabled: bool = True
    stereo_mode: str = "Auto"


class SettingsStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> AppSettings:
        if not self.path.exists():
            return AppSettings()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return AppSettings()
        translated = {
            "engine": normalize_engine(raw.get("engine", "auto")),
            "model": raw.get("model", raw.get("model_size")),
            "language": raw.get("language"),
            "diarization": raw.get("diarization", raw.get("use_diarization")),
            "preset": raw.get("preset"),
            "ui_language": raw.get("ui_language"),
            "audio_enhancement_mode": raw.get("audio_enhancement_mode"),
            "resume_enabled": raw.get("resume_enabled"),
            "speaker_count": raw.get("speaker_count"),
            "export_format": raw.get("export_format"),
            "advanced_mode": raw.get("advanced_mode"),
            "context": raw.get("context"),
            "participants": raw.get("participants"),
            "second_pass_enabled": raw.get("second_pass_enabled"),
            "stereo_mode": raw.get("stereo_mode"),
        }
        values = asdict(AppSettings())
        for key, value in translated.items():
            if value is not None and key in values:
                values[key] = value
        for key in values:
            if key in raw and key != "version" and key not in translated:
                values[key] = raw[key]
        return AppSettings(**values)

    def save(self, settings: AppSettings) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(self.path.suffix + ".tmp")
        temp.write_text(
            json.dumps(asdict(settings), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        temp.replace(self.path)
