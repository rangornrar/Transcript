from pathlib import Path
from threading import Event
import math

from transcription_app.application.queue import JobQueue
from transcription_app.domain.models import JobStatus, Segment, TranscriptionJob
from transcription_app.infrastructure.persistence import ProjectStore


class FailingEngine:
    name = "fake"

    def available(self):
        return True, "fake"

    @staticmethod
    def runtime_device():
        return "CPU test"

    def transcribe(self, *_args, **_kwargs):
        raise AssertionError("Le moteur ne doit pas être rappelé lors d'une reprise")


class FakeEngine(FailingEngine):
    def transcribe(self, _source, _language, _model, progress, _cancel, _profile=None):
        progress(0.5)
        progress(1.0)
        return [Segment(0.0, 1.0, "Bonjour", confidence=0.9)]


class FakeDiarizer:
    def assign(self, _source, segments, *_args, **_kwargs):
        for segment in segments:
            segment.speaker = "SPEAKER_00"
            segment.speaker_id = "SPEAKER_00"
        return segments


class FakeRefiner:
    def __init__(self):
        self.called = False

    def refine(self, _engine, _source, segments, *_args, **_kwargs):
        self.called = True
        segments[0].alternatives = [segments[0].text, "Bonjour corrigé"]
        segments[0].text = "Bonjour corrigé"
        segments[0].uncertain = False
        return segments


def test_job_roundtrip_preserves_raw_and_manual_edits(tmp_path):
    source = tmp_path / "meeting.wav"
    source.touch()
    job = TranscriptionJob(source=source)
    job.raw_segments = [Segment(0, 1, "Brut")]
    job.segments = [Segment(0, 1, "Corrigé", "Alice", manually_edited=True)]
    job.context = "Contexte métier"
    job.participants = ["Alice", "Karim"]
    job.second_pass_enabled = True
    job.output_paths = [str(tmp_path / "meeting.txt")]

    restored = TranscriptionJob.from_dict(job.to_dict())

    assert restored.raw_segments[0].text == "Brut"
    assert restored.segments[0].manually_edited is True
    assert restored.output_paths == job.output_paths
    assert restored.context == "Contexte métier"
    assert restored.participants == ["Alice", "Karim"]


def test_job_restore_repairs_invalid_legacy_segment_timestamps(tmp_path):
    job = TranscriptionJob(source=tmp_path / "meeting.wav")
    payload = job.to_dict()
    payload["segments"] = [{"start": 12.5, "end": 9.0, "text": "Archive"}]

    restored = TranscriptionJob.from_dict(payload)

    assert restored.segments[0].start == 12.5
    assert restored.segments[0].end == 12.5
    assert restored.segments[0].text == "Archive"


def test_project_store_roundtrip(tmp_path):
    source = tmp_path / "meeting.wav"
    source.touch()
    store = ProjectStore(tmp_path / "projects.db")
    job = TranscriptionJob(source=source, status=JobStatus.COMPLETED)
    store.save_job(job)

    restored = store.load_job(job.id)

    assert restored is not None
    assert restored.id == job.id
    assert store.list_jobs()[0].status == JobStatus.COMPLETED
    listed, updated = store.list_jobs_with_updated()[0]
    assert listed.id == job.id
    assert updated > 0


def test_project_store_converts_numpy_scalars_in_audio_analysis(tmp_path):
    np = __import__("numpy")
    store = ProjectStore(tmp_path / "projects.db")
    job = TranscriptionJob(source=tmp_path / "meeting.wav")
    job.audio_analysis = {
        "channels_distinct": np.bool_(True),
        "energy_ratio": np.float32(0.5),
    }

    store.save_job(job)

    restored = store.load_job(job.id)
    assert restored is not None
    assert restored.audio_analysis == {
        "channels_distinct": True,
        "energy_ratio": 0.5,
    }


def test_queue_resume_skips_transcription_engine(tmp_path):
    source = tmp_path / "meeting.wav"
    source.touch()
    store = ProjectStore(tmp_path / "projects.db")
    engine = FailingEngine()
    queue = JobQueue(engine, store, lambda _job: None)
    job = TranscriptionJob(
        source=source,
        resume_enabled=True,
        audio_enhancement_mode="Desactive",
        exports=[],
        raw_segments=[Segment(0, 1, "Checkpoint")],
    )
    queue._cancel[job.id] = Event()

    queue._run(job, engine)

    assert job.status == JobStatus.COMPLETED
    assert job.segments[0].text == "Checkpoint"
    assert Path(job.output_paths[0]).name.startswith("meeting__brut")
    queue.shutdown()


def test_queue_creates_raw_checkpoint(tmp_path):
    source = tmp_path / "meeting.wav"
    source.touch()
    store = ProjectStore(tmp_path / "projects.db")
    engine = FakeEngine()
    queue = JobQueue(engine, store, lambda _job: None)
    job = TranscriptionJob(
        source=source,
        audio_enhancement_mode="Desactive",
        exports=["json"],
    )
    queue._cancel[job.id] = Event()

    queue._run(job, engine)

    assert job.status == JobStatus.COMPLETED
    assert job.raw_segments[0].text == "Bonjour"
    assert len(job.output_paths) == 2
    queue.shutdown()


def test_old_checkpoint_without_words_is_retranscribed_for_diarization(tmp_path):
    source = tmp_path / "meeting.wav"
    source.touch()
    store = ProjectStore(tmp_path / "projects.db")
    engine = FakeEngine()
    queue = JobQueue(engine, store, lambda _job: None)
    queue.diarizer = FakeDiarizer()
    job = TranscriptionJob(
        source=source,
        diarization=True,
        audio_enhancement_mode="Desactive",
        exports=[],
        raw_segments=[Segment(0, 1, "Ancien checkpoint")],
    )
    queue._cancel[job.id] = Event()

    queue._run(job, engine)

    assert job.raw_segments[0].text == "Bonjour"
    assert job.segments[0].speaker_id == "SPEAKER_00"
    queue.shutdown()


def test_queue_runs_targeted_second_pass_for_uncertain_segment(tmp_path):
    source = tmp_path / "meeting.wav"
    source.touch()
    store = ProjectStore(tmp_path / "projects.db")
    engine = FakeEngine()
    queue = JobQueue(engine, store, lambda _job: None)
    refiner = FakeRefiner()
    queue.refiner = refiner
    job = TranscriptionJob(
        source=source,
        audio_enhancement_mode="Desactive",
        second_pass_enabled=True,
        exports=[],
    )
    queue._cancel[job.id] = Event()

    queue._run(job, engine)

    assert refiner.called is True
    assert job.segments[0].text == "Bonjour corrigé"
    assert job.raw_segments[0].text == "Bonjour"
    assert job.refinement_complete is True
    queue.shutdown()


def test_queue_reports_missing_source_as_error(tmp_path):
    source = tmp_path / "missing.wav"
    store = ProjectStore(tmp_path / "projects.db")
    queue = JobQueue(FakeEngine(), store, lambda _job: None)
    job = TranscriptionJob(source=source, audio_enhancement_mode="Desactive", exports=[])
    queue._cancel[job.id] = Event()

    queue._run(job, queue.engine)

    assert job.status == JobStatus.ERROR
    assert job.stage == "Erreur"
    assert "missing.wav" in (job.error or "")
    queue.shutdown()


def test_queue_honors_cancellation_before_start(tmp_path):
    source = tmp_path / "missing.wav"
    store = ProjectStore(tmp_path / "projects.db")
    queue = JobQueue(FakeEngine(), store, lambda _job: None)
    job = TranscriptionJob(source=source, audio_enhancement_mode="Desactive", exports=[])
    token = Event()
    token.set()
    queue._cancel[job.id] = token

    queue._run(job, queue.engine)

    assert job.status == JobStatus.CANCELLED
    assert job.error is None
    queue.shutdown()


def test_progress_values_are_always_finite_and_bounded(tmp_path):
    store = ProjectStore(tmp_path / "projects.db")
    queue = JobQueue(FakeEngine(), store, lambda _job: None)
    job = TranscriptionJob(source=tmp_path / "meeting.wav")

    queue._progress(job, math.nan)
    assert job.progress == 0.14
    queue._progress(job, 2.0)
    assert job.progress == 0.69
    queue.shutdown()


def test_notification_callback_failure_does_not_escape_worker(tmp_path):
    store = ProjectStore(tmp_path / "projects.db")
    queue = JobQueue(FakeEngine(), store, lambda _job: (_ for _ in ()).throw(RuntimeError("UI")))
    job = TranscriptionJob(source=tmp_path / "meeting.wav")

    queue._notify(job)

    assert store.load_job(job.id) is not None
    queue.shutdown()
