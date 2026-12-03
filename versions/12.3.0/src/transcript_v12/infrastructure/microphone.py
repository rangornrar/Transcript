"""Capture micro locale avec file PCM bornée et écriture WAV hors callback audio."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path
import queue
import threading
import time
from typing import Any, Protocol
import wave


class MicrophoneUnavailable(RuntimeError):
    """Le support sounddevice n'est pas installé ou la capture a échoué."""


@dataclass(frozen=True, slots=True)
class MicrophoneConfig:
    sample_rate: int = 16_000
    channels: int = 1
    sample_width: int = 2
    block_frames: int = 1_600
    preview_seconds: float = 8.0
    queue_max_blocks: int = 160
    preview_queue_size: int = 2

    def __post_init__(self) -> None:
        if self.sample_rate != 16_000 or self.channels != 1 or self.sample_width != 2:
            raise ValueError("V12 enregistre obligatoirement en WAV PCM 16 kHz mono 16 bits")
        if self.block_frames <= 0 or self.preview_seconds <= 0:
            raise ValueError("Taille de bloc ou fenêtre d'aperçu invalide")
        if self.queue_max_blocks <= 0 or self.preview_queue_size <= 0:
            raise ValueError("Les files bornées doivent avoir une capacité positive")


class StreamFactory(Protocol):
    def __call__(self, callback: Callable[..., None]) -> Any: ...


class MicrophoneRecorder:
    """Enregistre un WAV final et publie les aperçus sur un thread dédié."""

    _PCM_STOP = object()
    _PREVIEW_STOP = object()

    def __init__(
        self,
        output_path: Path,
        *,
        config: MicrophoneConfig | None = None,
        on_preview: Callable[[bytes, float], None] | None = None,
        on_status: Callable[[str], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        stream_factory: StreamFactory | None = None,
    ) -> None:
        self.output_path = Path(output_path)
        self.config = config or MicrophoneConfig()
        self.on_preview = on_preview or (lambda _pcm, _offset: None)
        self.on_status = on_status or (lambda _message: None)
        self.on_error = on_error or (lambda _message: None)
        self._stream_factory = stream_factory
        self._pcm: queue.Queue[bytes | object] = queue.Queue(self.config.queue_max_blocks)
        self._previews: queue.Queue[tuple[bytes, float] | object] = queue.Queue(
            self.config.preview_queue_size
        )
        self._device_status: queue.Queue[str] = queue.Queue(maxsize=4)
        self._stop = threading.Event()
        self._finished = threading.Event()
        self._threads: list[threading.Thread] = []
        self._lock = threading.Lock()
        self._dropped_blocks = 0
        self._error: str | None = None

    @property
    def running(self) -> bool:
        return bool(self._threads) and not self._finished.is_set()

    @property
    def dropped_blocks(self) -> int:
        return self._dropped_blocks

    @property
    def error(self) -> str | None:
        return self._error

    def start(self) -> None:
        with self._lock:
            if self.running:
                raise RuntimeError("Un enregistrement est déjà en cours")
            if self._threads:
                raise RuntimeError("Cette instance a déjà été utilisée")
            if self._stream_factory is None and find_spec("sounddevice") is None:
                raise MicrophoneUnavailable(
                    "Microphone indisponible : module 'sounddevice' absent "
                    "(installer l'option microphone et PortAudio)"
                )
            self.output_path.parent.mkdir(parents=True, exist_ok=True)
            self._stop.clear()
            self._finished.clear()
            self._threads = [
                threading.Thread(target=self._writer_loop, name="microphone-writer", daemon=True),
                threading.Thread(target=self._preview_loop, name="microphone-preview", daemon=True),
                threading.Thread(target=self._capture_loop, name="microphone-capture", daemon=True),
            ]
            for thread in self._threads:
                thread.start()
        self.on_status("Enregistrement micro démarré")

    def stop(self, timeout: float = 10.0) -> Path:
        """Arrête une fois ou attend la fin; l'appel est idempotent."""

        self._stop.set()
        deadline = time.monotonic() + max(0.0, timeout)
        for thread in tuple(self._threads):
            remaining = max(0.0, deadline - time.monotonic())
            thread.join(remaining)
        alive = [thread.name for thread in self._threads if thread.is_alive()]
        if alive:
            raise TimeoutError("Arrêt micro incomplet : " + ", ".join(alive))
        if self._error:
            raise MicrophoneUnavailable(self._error)
        return self.output_path

    def _audio_callback(self, indata: Any, _frames: int, _time_info: Any, status: Any) -> None:
        if status:
            # Ne jamais exécuter un callback applicatif dans le callback audio.
            try:
                self._device_status.put_nowait(f"Microphone : {status}")
            except queue.Full:
                pass
        if self._stop.is_set():
            return
        block = bytes(indata)
        try:
            self._pcm.put_nowait(block)
        except queue.Full:
            self._dropped_blocks += 1

    def _capture_loop(self) -> None:
        try:
            factory = self._stream_factory or self._default_stream_factory
            with factory(self._audio_callback):
                self._stop.wait()
        except Exception as exc:  # erreur de périphérique rendue explicite
            self._set_error(f"Capture micro impossible : {exc}")
            self._stop.set()
        finally:
            self._put_control(self._pcm, self._PCM_STOP)

    def _writer_loop(self) -> None:
        preview_bytes = int(
            self.config.preview_seconds
            * self.config.sample_rate
            * self.config.channels
            * self.config.sample_width
        )
        pending = bytearray()
        written_bytes = 0
        try:
            with wave.open(str(self.output_path), "wb") as wav:
                wav.setnchannels(self.config.channels)
                wav.setsampwidth(self.config.sample_width)
                wav.setframerate(self.config.sample_rate)
                while True:
                    item = self._pcm.get()
                    self._drain_device_status()
                    if item is self._PCM_STOP:
                        break
                    block = bytes(item)
                    wav.writeframesraw(block)
                    pending.extend(block)
                    while len(pending) >= preview_bytes:
                        preview = bytes(pending[:preview_bytes])
                        del pending[:preview_bytes]
                        offset = written_bytes / (
                            self.config.sample_rate
                            * self.config.channels
                            * self.config.sample_width
                        )
                        self._offer_preview(preview, offset)
                        written_bytes += len(preview)
                if pending:
                    offset = written_bytes / (
                        self.config.sample_rate
                        * self.config.channels
                        * self.config.sample_width
                    )
                    self._offer_preview(bytes(pending), offset)
        except Exception as exc:
            self._set_error(f"Écriture WAV impossible : {exc}")
            self._stop.set()
        finally:
            self._put_control(self._previews, self._PREVIEW_STOP)

    def _preview_loop(self) -> None:
        try:
            while True:
                item = self._previews.get()
                if item is self._PREVIEW_STOP:
                    break
                pcm, offset = item
                try:
                    self.on_preview(pcm, offset)
                except Exception as exc:
                    self._safe_status(f"Aperçu micro ignoré : {exc}")
        finally:
            self._finished.set()
            if self._dropped_blocks:
                self._safe_status(
                    f"Enregistrement terminé avec {self._dropped_blocks} bloc(s) audio perdu(s)"
                )
            else:
                self._safe_status("Enregistrement micro terminé")

    def _default_stream_factory(self, callback: Callable[..., None]) -> Any:
        try:
            import sounddevice as sounddevice
        except ImportError as exc:
            raise MicrophoneUnavailable("Le module optionnel 'sounddevice' est absent") from exc
        return sounddevice.RawInputStream(
            samplerate=self.config.sample_rate,
            blocksize=self.config.block_frames,
            channels=self.config.channels,
            dtype="int16",
            callback=callback,
        )

    def _offer_preview(self, pcm: bytes, offset: float) -> None:
        try:
            self._previews.put_nowait((pcm, offset))
        except queue.Full:
            # Un callback lent ne doit bloquer ni la capture ni l'écriture WAV.
            try:
                self._previews.get_nowait()
            except queue.Empty:
                pass
            try:
                self._previews.put_nowait((pcm, offset))
            except queue.Full:
                pass

    @staticmethod
    def _put_control(target: queue.Queue[Any], marker: object) -> None:
        while True:
            try:
                target.put(marker, timeout=0.1)
                return
            except queue.Full:
                continue

    def _set_error(self, message: str) -> None:
        self._error = message
        try:
            self.on_error(message)
        except Exception:
            pass

    def _safe_status(self, message: str) -> None:
        try:
            self.on_status(message)
        except Exception:
            pass

    def _drain_device_status(self) -> None:
        while True:
            try:
                message = self._device_status.get_nowait()
            except queue.Empty:
                return
            self._safe_status(message)
