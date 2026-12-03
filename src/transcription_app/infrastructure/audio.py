"""Préparation audio non destructive avec repli sûr sur la source."""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
import json
import shutil
import subprocess
import tempfile


@dataclass
class PreparedSource:
    source: Path
    processing_path: Path
    analysis: dict[str, object] = field(default_factory=dict)
    cleanup_targets: list[Path] = field(default_factory=list)
    channel_paths: list[Path] = field(default_factory=list)

    def cleanup(self) -> None:
        for target in self.cleanup_targets:
            if target.is_dir():
                shutil.rmtree(target, ignore_errors=True)
            elif target.exists():
                target.unlink(missing_ok=True)


class AudioPreprocessor:
    """Réutilise l'analyse V9.5 jusqu'à son remplacement par un module natif V10."""

    def prepare(
        self,
        source: Path,
        mode: str,
        log: Callable[[str], None],
        progress: Callable[[float], None],
        cancel: Callable[[], bool],
        stereo_mode: str = "Auto",
    ) -> PreparedSource:
        if mode in {"Desactive", "Désactivé", "Off"}:
            log("Prétraitement audio désactivé ; signal original utilisé.")
            result = PreparedSource(source, source)
        else:
            try:
                from transcript_pro_v9_5 import TranscriptionEngine as LegacyEngine

                prepared = LegacyEngine().prepare_audio(
                    str(source),
                    mode,
                    log,
                    lambda value, _message: progress(value),
                    cancel,
                    preserve_timeline=True,
                )
                result = PreparedSource(
                    source=source,
                    processing_path=Path(prepared.processing_path),
                    analysis=dict(prepared.analysis),
                    cleanup_targets=[Path(item) for item in prepared.cleanup_targets],
                )
            except InterruptedError:
                raise
            except Exception as exc:
                if mode == "Auto (prudent)":
                    log(f"Analyse audio indisponible ({exc}). Source originale conservée.")
                    result = PreparedSource(source, source, {"fallback_reason": str(exc)})
                else:
                    raise RuntimeError(f"Prétraitement audio impossible : {exc}") from exc

        if stereo_mode != "Mono" and not cancel():
            channel_paths, diagnostics, cleanup = self._prepare_distinct_channels(
                source, stereo_mode == "Séparer", log
            )
            result.analysis.update(diagnostics)
            if channel_paths:
                result.channel_paths = channel_paths
                result.cleanup_targets.append(cleanup)
        return result

    @staticmethod
    def _prepare_distinct_channels(
        source: Path,
        force: bool,
        log: Callable[[str], None],
    ) -> tuple[list[Path], dict[str, object], Path]:
        """Sépare deux canaux réellement distincts sans déplacer la chronologie."""
        empty_cleanup = Path()
        ffmpeg = shutil.which("ffmpeg")
        ffprobe = shutil.which("ffprobe")
        if not ffmpeg or not ffprobe:
            return [], {"channel_analysis": "FFmpeg/FFprobe indisponible"}, empty_cleanup
        probe = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=channels",
                "-of",
                "json",
                str(source),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        try:
            channels = int(json.loads(probe.stdout)["streams"][0]["channels"])
        except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError):
            return [], {"channel_analysis": "nombre de canaux indéterminé"}, empty_cleanup
        if channels != 2:
            return (
                [],
                {"channels": channels, "channel_analysis": "séparation non nécessaire"},
                empty_cleanup,
            )

        analysis = subprocess.run(
            [
                ffmpeg,
                "-v",
                "error",
                "-t",
                "600",
                "-i",
                str(source),
                "-f",
                "f32le",
                "-acodec",
                "pcm_f32le",
                "-ac",
                "2",
                "-ar",
                "8000",
                "pipe:1",
            ],
            capture_output=True,
            check=False,
        )
        if analysis.returncode != 0:
            return [], {"channels": 2, "channel_analysis": "décodage impossible"}, empty_cleanup
        try:
            import numpy as np

            samples = np.frombuffer(analysis.stdout, dtype="<f4").reshape(-1, 2)
            left, right = samples[:, 0], samples[:, 1]
            left_rms = float(np.sqrt(np.mean(np.square(left)) + 1e-12))
            right_rms = float(np.sqrt(np.mean(np.square(right)) + 1e-12))
            correlation = (
                float(np.corrcoef(left, right)[0, 1])
                if len(samples) > 10 and left_rms > 0.0005 and right_rms > 0.0005
                else 1.0
            )
            energy_ratio = min(left_rms, right_rms) / max(left_rms, right_rms, 1e-9)
            distinct = bool(force or (
                correlation < 0.72
                and left_rms > 0.0015
                and right_rms > 0.0015
                and energy_ratio > 0.08
            ))
            diagnostics: dict[str, object] = {
                "channels": 2,
                "channel_correlation": round(correlation, 3),
                "channel_energy_ratio": round(energy_ratio, 3),
                "channels_distinct": distinct,
            }
        except (ImportError, ValueError):
            distinct = bool(force)
            diagnostics = {"channels": 2, "channels_distinct": distinct}
        if not distinct:
            log("Deux canaux détectés mais contenu trop similaire : traitement mono conservé.")
            return [], diagnostics, empty_cleanup

        temp_dir = Path(tempfile.mkdtemp(prefix="transcript_channels_"))
        outputs = [temp_dir / "canal_1.wav", temp_dir / "canal_2.wav"]
        for index, output in enumerate(outputs):
            conversion = subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-v",
                    "error",
                    "-i",
                    str(source),
                    "-af",
                    f"pan=mono|c0=c{index},highpass=f=70,lowpass=f=7800",
                    "-ar",
                    "16000",
                    str(output),
                ],
                capture_output=True,
                check=False,
            )
            if conversion.returncode != 0 or not output.exists():
                shutil.rmtree(temp_dir, ignore_errors=True)
                return (
                    [],
                    {**diagnostics, "channel_analysis": "séparation impossible"},
                    empty_cleanup,
                )
        log("Canaux stéréo distincts : transcription séparée des deux pistes.")
        diagnostics["channel_analysis"] = "deux pistes transcrites séparément"
        return outputs, diagnostics, temp_dir
