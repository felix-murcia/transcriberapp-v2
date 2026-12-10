"""In-memory stage of the jobs being processed, shown to the user while they wait."""
import threading

from backend.src.infrastructure.job_progress import InMemoryJobProgress


def test_report_get_and_clear():
    progress = InMemoryJobProgress()
    assert progress.get("j1") is None
    progress.report("j1", "transcribing")
    progress.report("j1", "summarizing")
    assert progress.get("j1") == "summarizing"
    progress.clear("j1")
    assert progress.get("j1") is None
    progress.clear("j1")  # idempotent


def test_jobs_do_not_mix_and_it_is_thread_safe():
    progress = InMemoryJobProgress()
    threads = [threading.Thread(target=progress.report, args=(f"j{i}", f"s{i}")) for i in range(50)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert all(progress.get(f"j{i}") == f"s{i}" for i in range(50))
