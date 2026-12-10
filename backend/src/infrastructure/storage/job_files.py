"""Removes everything a job left on disk, found by the job id its files are named after."""
import logging
import shutil
from pathlib import Path
from typing import Iterable

from backend.src.domain.job_files import safe_part
from backend.src.domain.ports import JobFilesPort

logger = logging.getLogger(__name__)


class LocalJobFiles(JobFilesPort):
    def __init__(self, directories: Iterable):
        self.directories = [Path(d) for d in directories]

    def delete_job_files(self, job_id: str) -> int:
        safe_id = safe_part(job_id)
        if not safe_id:  # nothing safe to match on: never touch anything
            return 0
        removed = 0
        for directory in self.directories:
            if not directory.is_dir():
                continue
            for entry in directory.iterdir():
                # <job_id>.<ext> or <job_id>-<suffix>...
                if not (entry.name.startswith(f"{safe_id}.") or entry.name.startswith(f"{safe_id}-")):
                    continue
                if entry.is_dir():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink(missing_ok=True)
                removed += 1
        logger.info("Borrados %d ficheros del trabajo %s", removed, safe_id)
        return removed


class CompositeJobFiles(JobFilesPort):
    """Several places where a job leaves files; one failing never stops the others."""

    def __init__(self, *parts: JobFilesPort):
        self.parts = parts

    def delete_job_files(self, job_id: str) -> int:
        removed = 0
        for part in self.parts:
            try:
                removed += part.delete_job_files(job_id)
            except Exception:
                logger.exception("No se pudieron borrar ficheros del trabajo %s", job_id)
        return removed
