"""Local speaker diarization adapter: engine and audio decoding are injected, so no models are needed."""
import pytest

from backend.src.domain.speakers import SpeakerTurn
from backend.src.infrastructure.diarization.sherpa_diarizer import SherpaSpeakerDiarizer


class Seg:
    def __init__(self, start, end, speaker):
        self.start, self.end, self.speaker = start, end, speaker


class Engine:
    sample_rate = 16000

    def __init__(self, segments):
        self.segments, self.received = segments, None

    def process(self, samples):
        self.received = samples
        return self.segments


def make(segments, decoded=b"samples"):
    engine = Engine(segments)
    built = []

    def factory():
        built.append(1)
        return engine

    return SherpaSpeakerDiarizer(engine_factory=factory, decoder=lambda path, rate: decoded), engine, built


def test_segments_become_speaker_turns_with_readable_ids():
    diarizer, engine, _ = make([Seg(0.0, 2.5, 1), Seg(2.5, 4.0, 0)])
    assert diarizer.diarize("/a.mp3") == [SpeakerTurn(0.0, 2.5, "S1"), SpeakerTurn(2.5, 4.0, "S0")]
    assert engine.received == b"samples"


def test_the_engine_is_loaded_once_and_only_on_first_use():
    diarizer, _, built = make([Seg(0, 1, 0)])
    assert built == []
    diarizer.diarize("/a.mp3")
    diarizer.diarize("/b.mp3")
    assert built == [1]


def test_the_audio_is_decoded_at_the_engine_sample_rate():
    rates = []
    engine = Engine([])
    diarizer = SherpaSpeakerDiarizer(engine_factory=lambda: engine, decoder=lambda p, r: rates.append(r) or b"")
    assert diarizer.diarize("/a.mp3") == []
    assert rates == [16000]


def test_missing_model_files_fail_with_a_clear_message(tmp_path):
    diarizer = SherpaSpeakerDiarizer(segmentation_model=str(tmp_path / "no.onnx"), embedding_model=str(tmp_path / "no2.onnx"))
    with pytest.raises(FileNotFoundError, match="no.onnx"):
        diarizer.diarize("/a.mp3")


# --- wiring from settings ---
from backend.src.infrastructure.dependency_injection import _create_diarizer
from backend.src.infrastructure.settings import Settings


def _models(tmp_path):
    seg, emb = tmp_path / "seg.onnx", tmp_path / "emb.onnx"
    seg.write_bytes(b"x")
    emb.write_bytes(b"x")
    return {"DIARIZATION_SEGMENTATION_MODEL": str(seg), "DIARIZATION_EMBEDDING_MODEL": str(emb)}


def test_diarization_is_on_automatically_when_the_models_are_installed(tmp_path):
    diarizer = _create_diarizer(Settings.from_env(_models(tmp_path)))
    assert isinstance(diarizer, SherpaSpeakerDiarizer)


def test_diarization_is_off_automatically_without_models(tmp_path):
    env = {"DIARIZATION_SEGMENTATION_MODEL": str(tmp_path / "a"), "DIARIZATION_EMBEDDING_MODEL": str(tmp_path / "b")}
    assert _create_diarizer(Settings.from_env(env)) is None


def test_it_can_be_forced_off_or_on(tmp_path):
    assert _create_diarizer(Settings.from_env({**_models(tmp_path), "DIARIZATION_ENABLED": "false"})) is None
    forced = _create_diarizer(Settings.from_env({"DIARIZATION_ENABLED": "true"}))
    assert isinstance(forced, SherpaSpeakerDiarizer)  # missing models then fail at use, with a clear message


def test_the_clustering_threshold_is_configurable(tmp_path):
    diarizer = _create_diarizer(Settings.from_env({**_models(tmp_path), "DIARIZATION_THRESHOLD": "0.7"}))
    assert diarizer.threshold == 0.7


def test_defaults_are_tuned_so_a_single_speaker_is_not_split_and_cpu_is_used():
    settings = Settings.from_env({})
    assert settings.diarization_threshold == 0.7
    assert settings.diarization_threads == 4


def test_threads_are_configurable_and_reach_the_adapter(tmp_path):
    diarizer = _create_diarizer(Settings.from_env({**_models(tmp_path), "DIARIZATION_THREADS": "6"}))
    assert diarizer.num_threads == 6
