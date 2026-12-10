"""process_text must take `save_files` per call instead of mutating shared state (A5)."""
from backend.src.application.use_cases import ProcessTextUseCase
from backend.src.domain.entities import TranscriptionJob
from backend.src.domain.services import TranscriptionService


class FakeFormatter:
    def __init__(self):
        self.saved = []

    def save_transcription(self, job_id, text):
        self.saved.append("transcription")

    def save_output(self, job_id, content, mode):
        self.saved.append("output")
        return "/out.md"

    def save_metrics(self, job_id, audio_name, summary, mode):
        return {}


class FakeRepo:
    def set_status(self, job_id, status):
        pass


class SpySummarizer:
    def __init__(self):
        self.service = None
        self.save_files_seen = None

    def summarize(self, text, mode):
        self.save_files_seen = self.service.save_files
        return "resumen"


def make_service(save_files=True):
    formatter, summarizer = FakeFormatter(), SpySummarizer()
    service = TranscriptionService(
        file_reader=None, validator=None, transcriber=None, summarizer=summarizer,
        formatter=formatter, job_repo=FakeRepo(), save_files=save_files,
    )
    summarizer.service = service
    return service, formatter, summarizer


def make_job():
    return TranscriptionJob(job_id="j", audio_filename="a.txt", audio_path=None, mode="resumen", email=None)


def test_process_text_can_skip_saving_per_call():
    service, formatter, _ = make_service(save_files=True)
    service.process_text(make_job(), "hola", save_files=False)
    assert formatter.saved == []


def test_process_text_defaults_to_service_setting():
    service, formatter, _ = make_service(save_files=True)
    service.process_text(make_job(), "hola")
    assert formatter.saved == ["transcription", "output"]


def test_use_case_does_not_mutate_shared_service_while_running():
    service, formatter, summarizer = make_service(save_files=True)
    ProcessTextUseCase(service).execute(text="hola", mode="resumen", filename="a.txt", save_files=False)
    assert summarizer.save_files_seen is True
    assert service.save_files is True
    assert formatter.saved == []


def test_domain_service_does_not_print(capsys):
    service, _, _ = make_service()
    service.process_text(make_job(), "hola")
    assert capsys.readouterr().out == ""


def test_process_audio_does_not_print(capsys):
    from backend.tests.test_validation_result import run
    from backend.src.domain.entities import ValidationResult
    service, job, _, _ = run(ValidationResult())
    service.process_audio(job)
    assert capsys.readouterr().out == ""


# --- a failed summary must not lose the (paid) transcription ---
import pytest

from backend.src.domain.exceptions import SummarizationError


class _Reader:
    def load(self, path):
        class _Audio:
            pass
        audio = _Audio()
        audio.path = path
        return audio


class _Validator:
    def validate(self, path):
        class _Ok:
            valid = True
        return _Ok()


class _Transcriber:
    def transcribe(self, path):
        return "texto transcrito", {}


class _FailingSummarizer:
    def summarize(self, text, mode):
        raise Exception("402 sin crédito")


def test_failed_summary_raises_an_error_that_carries_the_transcription():
    service = TranscriptionService(
        file_reader=_Reader(), validator=_Validator(), transcriber=_Transcriber(),
        summarizer=_FailingSummarizer(), formatter=FakeFormatter(), job_repo=FakeRepo(),
    )
    job = TranscriptionJob(job_id="j", audio_filename="a.mp3", audio_path="/a.mp3", mode="resumen", email=None)

    with pytest.raises(SummarizationError) as info:
        service.process_audio(job)

    assert info.value.transcription_text == "texto transcrito"
    assert "402 sin crédito" in str(info.value)


# --- speaker labelling (optional diarizer) ---
from backend.src.domain.speakers import SpeakerTurn


class _TimedTranscriber:
    def transcribe(self, path):
        return "hola buenas", {"segments": [
            {"start": 0.0, "end": 2.0, "text": "hola"}, {"start": 2.0, "end": 4.0, "text": "buenas"}]}


class _Diarizer:
    def __init__(self, turns=None, raises=None):
        self.turns, self.raises, self.paths = turns, raises, []

    def diarize(self, path):
        self.paths.append(path)
        if self.raises:
            raise self.raises
        return self.turns


class _RecordingSummarizer:
    def __init__(self):
        self.seen = None

    def summarize(self, text, mode):
        self.seen = text
        return "resumen"


def _audio_service(diarizer, transcriber=None):
    summarizer = _RecordingSummarizer()
    service = TranscriptionService(
        file_reader=_Reader(), validator=_Validator(), transcriber=transcriber or _TimedTranscriber(),
        summarizer=summarizer, formatter=FakeFormatter(), job_repo=FakeRepo(), diarizer=diarizer,
    )
    return service, summarizer


def _job(identify_speakers=True):
    return TranscriptionJob(job_id="j", audio_filename="a.mp3", audio_path="/a.mp3", mode="resumen", email=None,
                            identify_speakers=identify_speakers)


def test_with_a_diarizer_the_transcript_and_the_summary_input_are_labelled_by_speaker():
    diarizer = _Diarizer([SpeakerTurn(0, 2, "A"), SpeakerTurn(2, 4, "B")])
    service, summarizer = _audio_service(diarizer)
    job = _job()
    result = service.process_audio(job)
    assert result.transcription_text == "Hablante 1: hola\nHablante 2: buenas"
    assert summarizer.seen == result.transcription_text and diarizer.paths == ["/a.mp3"]


def test_a_failing_diarizer_falls_back_to_the_plain_transcript():
    service, summarizer = _audio_service(_Diarizer(raises=RuntimeError("sin modelo")))
    assert service.process_audio(_job()).transcription_text == "hola buenas"


def test_without_segments_or_turns_the_plain_transcript_is_kept():
    class Plain:
        def transcribe(self, path):
            return "solo texto", {}
    service, _ = _audio_service(_Diarizer([SpeakerTurn(0, 1, "A")]), transcriber=Plain())
    assert service.process_audio(_job()).transcription_text == "solo texto"
    service, _ = _audio_service(_Diarizer([]))
    assert service.process_audio(_job()).transcription_text == "hola buenas"


def test_without_a_diarizer_nothing_changes():
    service, _ = _audio_service(None)
    assert service.process_audio(_job()).transcription_text == "hola buenas"


# --- progress stages ---
class _Progress:
    def __init__(self):
        self.events = []

    def report(self, job_id, stage):
        self.events.append((job_id, stage))

    def clear(self, job_id):
        self.events.append((job_id, None))


def _progress_service(diarizer, progress, summarizer=None):
    return TranscriptionService(
        file_reader=_Reader(), validator=_Validator(), transcriber=_TimedTranscriber(),
        summarizer=summarizer or _RecordingSummarizer(), formatter=FakeFormatter(), job_repo=FakeRepo(),
        diarizer=diarizer, progress=progress,
    )


def test_the_service_reports_each_stage_and_clears_it_when_done():
    progress = _Progress()
    service = _progress_service(_Diarizer([SpeakerTurn(0, 4, "A")]), progress)
    service.process_audio(_job())
    assert progress.events == [
        ("j", "transcribing"), ("j", "identifying_speakers"), ("j", "summarizing"), ("j", None)]


def test_without_a_diarizer_the_speaker_stage_is_not_reported():
    progress = _Progress()
    _progress_service(None, progress).process_audio(_job())
    assert [e[1] for e in progress.events] == ["transcribing", "summarizing", None]


def test_the_stage_is_cleared_also_when_the_job_fails():
    progress = _Progress()
    service = _progress_service(None, progress, summarizer=_FailingSummarizer())
    with pytest.raises(SummarizationError):
        service.process_audio(_job())
    assert progress.events[-1] == ("j", None)


# --- implausible speaker counts ---
def test_too_many_speakers_is_a_clustering_failure_so_the_plain_transcript_is_kept():
    turns = [SpeakerTurn(0, 2, "A"), SpeakerTurn(2, 4, "B"), SpeakerTurn(4, 6, "C")]
    service, summarizer = _audio_service(_Diarizer(turns))
    service.max_speakers = 2
    assert service.process_audio(_job()).transcription_text == "hola buenas"


def test_up_to_the_limit_the_speakers_are_kept():
    service, _ = _audio_service(_Diarizer([SpeakerTurn(0, 2, "A"), SpeakerTurn(2, 4, "B")]))
    service.max_speakers = 2
    assert service.process_audio(_job()).transcription_text == "Hablante 1: hola\nHablante 2: buenas"


# --- speaker identification is opt-in per job ---
def test_a_job_that_did_not_ask_for_speakers_is_never_diarized():
    diarizer = _Diarizer([SpeakerTurn(0, 2, "A"), SpeakerTurn(2, 4, "B")])
    progress = _Progress()
    service = _progress_service(diarizer, progress)
    assert service.process_audio(_job(identify_speakers=False)).transcription_text == "hola buenas"
    assert diarizer.paths == [] and "identifying_speakers" not in [e[1] for e in progress.events]


def test_jobs_do_not_identify_speakers_unless_asked():
    assert TranscriptionJob("j", "a", "/a", "resumen", None).identify_speakers is False
