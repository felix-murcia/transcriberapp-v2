"""Local-disk staging area for chunked uploads."""
import hashlib
import shutil
import time
from pathlib import Path
from typing import Optional

from backend.src.domain.ports import JobFilesPort, UploadStorePort

_META_FIELDS = ("extension", "name", "mode", "email", "total", "job_id", "speakers")


class LocalUploadStore(UploadStorePort, JobFilesPort):
    def __init__(self, base_dir, audio_dir="audios"):
        self.base_dir = Path(base_dir)
        self.audio_dir = Path(audio_dir)

    def _dir(self, owner: str, upload_id: str) -> Path:
        # upload_id was validated by the use case; the owner hash keeps users apart.
        return self.base_dir / hashlib.sha256(owner.encode()).hexdigest()[:16] / upload_id

    def put_chunk(self, owner, upload_id, index, data):
        d = self._dir(owner, upload_id)
        d.mkdir(parents=True, exist_ok=True)
        (d / f"chunk_{index:06d}").write_bytes(data)

    def put_metadata(self, owner, upload_id, meta):
        d = self._dir(owner, upload_id)
        d.mkdir(parents=True, exist_ok=True)
        # One value per line: values are already single-line.
        (d / "metadata.txt").write_text("\n".join(meta.get(k) or "" for k in _META_FIELDS))

    def exists(self, owner, upload_id):
        return self._dir(owner, upload_id).is_dir()

    def get_metadata(self, owner, upload_id) -> Optional[dict]:
        path = self._dir(owner, upload_id) / "metadata.txt"
        if not path.exists():
            return None
        lines = path.read_text().split("\n")
        return {k: (lines[i] if i < len(lines) else "") for i, k in enumerate(_META_FIELDS)}

    def _chunks(self, owner, upload_id):
        return sorted(self._dir(owner, upload_id).glob("chunk_*"), key=lambda p: int(p.stem.split("_")[1]))

    def stored_bytes(self, owner, upload_id):
        return sum(c.stat().st_size for c in self._chunks(owner, upload_id))

    def received_indices(self, owner, upload_id):
        d = self._dir(owner, upload_id)
        return [int(p.stem.split("_")[1]) for p in self._chunks(owner, upload_id)] if d.is_dir() else []

    def chunk_count(self, owner, upload_id):
        return len(self._chunks(owner, upload_id))

    def assemble(self, owner, upload_id, name, extension):
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        with (self.audio_dir / f"{name}.{extension}").open("wb") as out:
            for chunk in self._chunks(owner, upload_id):
                with chunk.open("rb") as src:
                    shutil.copyfileobj(src, out, 1024 * 1024)
        self.discard(owner, upload_id)

    def purge_older_than(self, max_age_seconds):
        if not self.base_dir.is_dir():
            return 0
        cutoff = time.time() - max_age_seconds
        purged = 0
        for owner_dir in self.base_dir.iterdir():
            for upload in owner_dir.iterdir() if owner_dir.is_dir() else ():
                if upload.is_dir() and upload.stat().st_mtime < cutoff:
                    shutil.rmtree(upload, ignore_errors=True)
                    purged += 1
        return purged

    def discard(self, owner, upload_id):
        shutil.rmtree(self._dir(owner, upload_id), ignore_errors=True)

    def delete_job_files(self, job_id: str) -> int:
        """Drop the staged parts of the upload that belongs to ``job_id`` (any owner)."""
        if not job_id or not self.base_dir.is_dir():
            return 0
        removed = 0
        for owner_dir in self.base_dir.iterdir():
            for upload in owner_dir.iterdir() if owner_dir.is_dir() else ():
                meta = upload / "metadata.txt"
                if not meta.is_file():
                    continue
                lines = meta.read_text().split("\n")
                if len(lines) > _META_FIELDS.index("job_id") and lines[_META_FIELDS.index("job_id")] == job_id:
                    shutil.rmtree(upload, ignore_errors=True)
                    removed += 1
        return removed
