"""Chunked audio uploads: validation and flow rules; storage is behind UploadStorePort."""
import re
import uuid
from dataclasses import dataclass
from typing import Optional

from backend.src.domain.modes import SummaryMode
from backend.src.domain.exceptions import InvalidRequestError, PayloadTooLargeError, UploadNotFoundError

ALLOWED_AUDIO_EXTENSIONS = ("mp3", "webm", "wav", "m4a", "ogg")
VALID_MODES = tuple(m.value for m in SummaryMode)
_UPLOAD_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
_UNSAFE_NAME_CHARS = re.compile(r"[^\w\- .]", re.UNICODE)


def validate_upload_id(upload_id: str) -> str:
    if not _UPLOAD_ID_RE.fullmatch(upload_id or ""):
        raise InvalidRequestError("uploadId inválido")
    return upload_id


def normalize_extension(extension: str) -> str:
    ext = (extension or "").strip().lstrip(".").lower()
    if ext not in ALLOWED_AUDIO_EXTENSIONS:
        raise InvalidRequestError("Extensión de audio no soportada")
    return ext


def safe_audio_stem(name: str) -> str:
    """File name stem that cannot contain path components or control characters."""
    name = re.split(r"[\\/]", name or "")[-1].lower()
    if "." in name:
        name = name.rsplit(".", 1)[0]
    name = _UNSAFE_NAME_CHARS.sub("_", name).strip(" .")
    return name or "audio"


def _one_line(value: Optional[str]) -> str:
    return " ".join((value or "").split())


@dataclass(frozen=True)
class CompletedUpload:
    name: str
    mode: str
    email: Optional[str]
    job_id: str
    identify_speakers: bool = False


@dataclass(frozen=True)
class ReceivedChunk:
    size: int
    job_id: str


DEFAULT_STALE_SECONDS = 24 * 3600
MAX_CHUNKS = 1000
DEFAULT_MAX_CHUNK_BYTES = 8 * 1024 * 1024
DEFAULT_MAX_TOTAL_BYTES = 500 * 1024 * 1024


class ChunkedUploadService:
    def __init__(self, store, max_chunk_bytes=DEFAULT_MAX_CHUNK_BYTES, max_total_bytes=DEFAULT_MAX_TOTAL_BYTES,
                 stale_after_seconds=DEFAULT_STALE_SECONDS, history=None):
        """``history`` (TranscriptionHistoryPort, optional): the job exists from the first chunk, as «uploading»."""
        self.store = store
        self.history = history
        self.stale_after_seconds = stale_after_seconds
        self.max_chunk_bytes = max_chunk_bytes
        self.max_total_bytes = max_total_bytes

    def receive_chunk(
        self, owner, upload_id, index, total, data, name, mode, email, extension, identify_speakers=False,
    ) -> ReceivedChunk:
        validate_upload_id(upload_id)
        extension = normalize_extension(extension)
        if not 0 < total <= MAX_CHUNKS or not 0 <= index < total:
            raise InvalidRequestError("Numeración de chunks inválida")
        if len(data) > self.max_chunk_bytes:
            raise PayloadTooLargeError("Chunk demasiado grande")
        if index == 0:
            # A new upload is a cheap moment to drop the leftovers of abandoned ones.
            self.store.purge_older_than(self.stale_after_seconds)
            meta = {
                "extension": extension, "name": safe_audio_stem(name),
                "mode": _one_line(mode), "email": _one_line(email), "total": str(total),
                "speakers": "1" if identify_speakers else "",
            }
            meta["job_id"] = self._ensure_job(owner, upload_id, meta)
            self.store.put_metadata(owner, upload_id, meta)
        else:
            meta = self.store.get_metadata(owner, upload_id) or {}
            if meta.get("job_id"):  # the job may have been deleted meanwhile: bring it back
                self._ensure_job(owner, upload_id, meta)
        job_id = meta.get("job_id") or ""
        self.store.put_chunk(owner, upload_id, index, data)
        if self.store.stored_bytes(owner, upload_id) > self.max_total_bytes:
            self._drop(owner, upload_id, job_id)
            raise PayloadTooLargeError("El archivo supera el tamaño máximo permitido")
        return ReceivedChunk(len(data), job_id)

    def _ensure_job(self, owner, upload_id, meta) -> str:
        """Job id of this upload: the one already assigned if the first chunk is re-sent, else a new one."""
        previous = (self.store.get_metadata(owner, upload_id) or {}).get("job_id") or ""
        job_id = previous or str(uuid.uuid4())
        if self.history is not None and not self.history.get(owner, job_id):
            self.history.start_job(
                owner, job_id=job_id, audio_filename=meta["name"], mode=meta["mode"],
                email=meta["email"] or None, status="uploading",
            )
        return job_id

    def _drop(self, owner, upload_id, job_id) -> None:
        """Discard the staged parts and the job that was waiting for them (only while it is still «uploading»)."""
        self.store.discard(owner, upload_id)
        if self.history is not None and job_id:
            record = self.history.get(owner, job_id)
            if record is not None and record.status == "uploading":
                self.history.delete(owner, job_id)

    def complete(self, owner, upload_id, job_id=None) -> CompletedUpload:
        """Assemble the chunks into the stored audio, named after the job (the display name stays in the result).

        The job already exists since the first chunk; here it only moves to «processing». ``job_id`` is
        a fallback for uploads staged before jobs were created on upload."""
        self._require(owner, upload_id)
        meta = self.store.get_metadata(owner, upload_id)
        if not meta:
            raise InvalidRequestError("Metadata no encontrada")
        if self.store.chunk_count(owner, upload_id) == 0:
            raise InvalidRequestError("No se encontraron chunks")
        expected = int(meta["total"]) if (meta.get("total") or "").isdigit() else None
        if expected is not None and self.store.received_indices(owner, upload_id) != list(range(expected)):
            raise InvalidRequestError("Faltan chunks: la subida está incompleta")
        mode = meta.get("mode") or "resumen"
        if mode not in VALID_MODES:
            raise InvalidRequestError("Modo inválido")
        name = safe_audio_stem(meta.get("name") or upload_id)
        job_id = meta.get("job_id") or job_id or str(uuid.uuid4())
        self.store.assemble(owner, upload_id, job_id, normalize_extension(meta.get("extension") or "webm"))
        if self.history is not None:
            if not self.history.get(owner, job_id):  # legacy staging or a job deleted meanwhile
                self.history.start_job(owner, job_id=job_id, audio_filename=name, mode=mode,
                                       email=meta.get("email") or None, status="processing")
            else:
                self.history.restart_job(job_id)
        return CompletedUpload(name=name, mode=mode, email=meta.get("email") or None, job_id=job_id,
                               identify_speakers=meta.get("speakers") == "1")

    def received(self, owner, upload_id) -> list:
        """Chunk indices already stored, so an interrupted client can resume."""
        validate_upload_id(upload_id)
        return self.store.received_indices(owner, upload_id)

    def cancel(self, owner, upload_id) -> None:
        """Idempotent: cancelling an upload that has no stored data (never started, already gone) is a no-op."""
        validate_upload_id(upload_id)
        if self.store.exists(owner, upload_id):
            job_id = (self.store.get_metadata(owner, upload_id) or {}).get("job_id") or ""
            self._drop(owner, upload_id, job_id)

    def _require(self, owner, upload_id) -> None:
        validate_upload_id(upload_id)
        if not self.store.exists(owner, upload_id):
            raise UploadNotFoundError("Upload no encontrado")
