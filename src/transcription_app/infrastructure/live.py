"""Capture microphone et transcription quasi temps réel."""

from collections.abc import Callable
from pathlib import Path
import queue
import tempfile
import threading
import wave

from transcription_app.domain.models import Segment
from transcription_app.infrastructure.quality import AccuracyProfile
from transcription_app.infrastructure.transcription import TranscriptionEngine


class LiveTranscriber:
    """Enregistre sans interruption et transcrit par fenêtres indépendantes.

    Whisper n'est pas un moteur streaming natif : les fenêtres donnent donc un
    retour immédiat, puis le fichier complet est retranscrit à l'arrêt pour la
    version finale la plus cohérente.
    """

    sample_rate = 16_000
    chunk_seconds = 8

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._capture_done = threading.Event()
        self._chunks: queue.Queue[tuple[int, bytes] | None] = queue.Queue()
        self._threads: list[threading.Thread] = []
        self._output: Path | None = None
        self._engine: TranscriptionEngine | None = None
        self._language = "auto"
        self._model = "large-v3"
        self._profile: AccuracyProfile | None = None
        self._on_text: Callable[[str, bool], None] = lambda _text, _final: None
        self._on_status: Callable[[str], None] = lambda _message: None
        self._on_error: Callable[[str], None] = lambda _message: None
        self._on_finished: Callable[[Path, list[Segment]], None] = lambda _path, _segments: None

    @property
    def running(self) -> bool:
        return bool(self._threads) and not self._capture_done.is_set()

    def start(
        self,
        output: Path,
        engine: TranscriptionEngine,
        language: str,
        model: str,
        profile: AccuracyProfile,
        on_text: Callable[[str, bool], None],
        on_status: Callable[[str], None],
        on_error: Callable[[str], None],
        on_finished: Callable[[Path, list[Segment]], None],
    ) -> None:
        if self._threads:
            raise RuntimeError("Un enregistrement est déjà en cours")
        try:
            import sounddevice  # noqa: F401
        except ImportError as exc:
            raise RuntimeError("Le mode Direct nécessite la dépendance optionnelle sounddevice") from exc

        self._output = output
        self._engine = engine
        self._language = language
        self._model = model
        self._profile = profile
        self._on_text = on_text
        self._on_status = on_status
        self._on_error = on_error
        self._on_finished = on_finished
        self._stop.clear()
        self._capture_done.clear()
        self._output.parent.mkdir(parents=True, exist_ok=True)
        self._threads = [
            threading.Thread(target=self._record, name="live-record", daemon=True),
            threading.Thread(target=self._transcribe_loop, name="live-transcribe", daemon=True),
        ]
        for thread in self._threads:
            thread.start()

    def stop(self) -> None:
        if self._threads:
            self._stop.set()

    def _record(self) -> None:
        import sounddevice as sd

        audio_queue: queue.Queue[bytes | None] = queue.Queue()

        def callback(indata, _frames, _time, status) -> None:
            if status:
                self._on_status(f"Micro : {status}")
            audio_queue.put(bytes(indata))

        try:
            with wave.open(str(self._output), "wb") as audio_file:
                audio_file.setnchannels(1)
                audio_file.setsampwidth(2)
                audio_file.setframerate(self.sample_rate)
                with sd.RawInputStream(
                    samplerate=self.sample_rate,
                    blocksize=1600,
                    channels=1,
                    dtype="int16",
                    callback=callback,
                ):
                    self._on_status("Enregistrement micro en cours")
                    pending = bytearray()
                    index = 0
                    chunk_bytes = self.chunk_seconds * self.sample_rate * 2
                    while not self._stop.is_set() or not audio_queue.empty():
                        try:
                            data = audio_queue.get(timeout=0.2)
                        except queue.Empty:
                            continue
                        audio_file.writeframes(data)
                        pending.extend(data)
                        while len(pending) >= chunk_bytes:
                            self._chunks.put((index, bytes(pending[:chunk_bytes])))
                            del pending[:chunk_bytes]
                            index += 1
                    if pending:
                        self._chunks.put((index, bytes(pending)))
        except Exception as exc:
            self._on_error(f"Capture micro impossible : {exc}")
        finally:
            self._capture_done.set()
            self._chunks.put(None)

    def _transcribe_loop(self) -> None:
        segments: list[Segment] = []
        try:
            preview_model = "turbo" if self._model == "large-v3" else self._model
            self._on_status(
                f"Chargement du modèle d’aperçu {preview_model} · le fichier final utilisera {self._model}"
            )
            with tempfile.TemporaryDirectory(prefix="transcript_live_") as directory:
                while True:
                    item = self._chunks.get()
                    if item is None:
                        break
                    index, data = item
                    chunk_path = Path(directory) / f"chunk_{index:05d}.wav"
                    with wave.open(str(chunk_path), "wb") as chunk_file:
                        chunk_file.setnchannels(1)
                        chunk_file.setsampwidth(2)
                        chunk_file.setframerate(self.sample_rate)
                        chunk_file.writeframes(data)
                    self._on_status(
                        f"Transcription de la fenêtre {index + 1} · {self.chunk_seconds} secondes"
                    )
                    chunk_segments = self._engine.transcribe(
                        chunk_path,
                        self._language,
                        preview_model,
                        lambda _progress: None,
                        lambda: False,
                        self._profile,
                    )
                    offset = index * self.chunk_seconds
                    for segment in chunk_segments:
                        segment.start += offset
                        segment.end += offset
                        for word in segment.words:
                            word.start += offset
                            word.end += offset
                        segments.append(segment)
                    if chunk_segments:
                        self._on_text(" ".join(item.text for item in chunk_segments), False)
                    else:
                        self._on_status(
                            f"Fenêtre {index + 1} traitée · aucune parole détectée"
                        )
                if self._output and self._output.exists() and not self._capture_failed():
                    self._on_status("Finalisation de la transcription complète…")
                    segments = self._engine.transcribe(
                        self._output,
                        self._language,
                        self._model,
                        lambda _progress: None,
                        lambda: False,
                        self._profile,
                    )
                    self._on_text("\n".join(item.text for item in segments), True)
            if self._output:
                self._on_finished(self._output, segments)
        except Exception as exc:
            self._on_error(f"Transcription directe impossible : {exc}")
        finally:
            self._threads = []

    def _capture_failed(self) -> bool:
        return bool(self._capture_done.is_set() and self._output and not self._output.exists())
