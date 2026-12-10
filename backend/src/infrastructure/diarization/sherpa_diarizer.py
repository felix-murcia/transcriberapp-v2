"""Local speaker diarization with sherpa-onnx (pyannote segmentation + speaker embeddings, ONNX, CPU)."""
import logging
import subprocess
import threading
from pathlib import Path
from typing import Callable, List, Optional

from backend.src.domain.ports import SpeakerDiarizerPort
from backend.src.domain.speakers import SpeakerTurn

logger = logging.getLogger(__name__)


def decode_audio(path: str, sample_rate: int):
    """Mono float32 samples at ``sample_rate`` (what the engine expects), decoded with ffmpeg."""
    import numpy as np

    out = subprocess.run(
        ["ffmpeg", "-v", "quiet", "-i", path, "-vn", "-f", "f32le", "-ac", "1", "-ar", str(sample_rate), "-"],
        capture_output=True, check=True, timeout=1800,
    ).stdout
    return np.frombuffer(out, dtype=np.float32)


class SherpaSpeakerDiarizer(SpeakerDiarizerPort):
    def __init__(
        self, segmentation_model: str = "", embedding_model: str = "", threshold: float = 0.5,
        num_threads: int = 2, engine_factory: Optional[Callable[[], object]] = None,
        decoder: Callable = decode_audio,
    ):
        """``engine_factory``/``decoder`` are injectable for tests; by default the real models are loaded lazily."""
        self.segmentation_model, self.embedding_model = segmentation_model, embedding_model
        self.threshold, self.num_threads = threshold, num_threads
        self._factory = engine_factory or self._build_engine
        self._decoder = decoder
        self._engine = None
        self._lock = threading.Lock()

    def _build_engine(self):
        for model in (self.segmentation_model, self.embedding_model):
            if not Path(model).is_file():
                raise FileNotFoundError(f"Modelo de diarización no encontrado: {model}")
        import sherpa_onnx as so

        config = so.OfflineSpeakerDiarizationConfig(
            segmentation=so.OfflineSpeakerSegmentationModelConfig(
                pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(model=self.segmentation_model),
                num_threads=self.num_threads,
            ),
            embedding=so.SpeakerEmbeddingExtractorConfig(model=self.embedding_model, num_threads=self.num_threads),
            clustering=so.FastClusteringConfig(num_clusters=-1, threshold=self.threshold),
            min_duration_on=0.3,
            min_duration_off=0.5,
        )
        return so.OfflineSpeakerDiarization(config)

    def _get_engine(self):
        with self._lock:  # loading the models is costly: do it once, even with concurrent jobs
            if self._engine is None:
                self._engine = self._factory()
            return self._engine

    def diarize(self, audio_path: str) -> List[SpeakerTurn]:
        engine = self._get_engine()
        samples = self._decoder(audio_path, engine.sample_rate)
        result = engine.process(samples)
        if hasattr(result, "sort_by_start_time"):  # real engine returns a result object
            result = result.sort_by_start_time()
        turns = [SpeakerTurn(float(s.start), float(s.end), f"S{s.speaker}") for s in result]
        logger.info("[DIARIZATION] %d turnos, %d hablantes", len(turns), len({t.speaker for t in turns}))
        return turns
