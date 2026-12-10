"""In-memory progress of the jobs being processed (process-local: a restart fails running jobs anyway)."""
import threading
from typing import Dict, Optional

from backend.src.domain.ports import JobProgressPort


class InMemoryJobProgress(JobProgressPort):
    def __init__(self):
        self._stages: Dict[str, str] = {}
        self._lock = threading.Lock()

    def report(self, job_id: str, stage: str) -> None:
        with self._lock:
            self._stages[job_id] = stage

    def get(self, job_id: str) -> Optional[str]:
        with self._lock:
            return self._stages.get(job_id)

    def clear(self, job_id: str) -> None:
        with self._lock:
            self._stages.pop(job_id, None)
