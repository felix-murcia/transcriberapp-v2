"""Chunked upload rules live in a use case behind UploadStorePort (C3)."""
import pytest

from backend.src.application.uploads import ChunkedUploadService
from backend.src.domain.exceptions import InvalidRequestError, PayloadTooLargeError, UploadNotFoundError


class FakeStore:
    def __init__(self):
        self.chunks, self.meta, self.assembled, self.discarded = {}, {}, [], []

    def purge_older_than(self, max_age_seconds):
        return 0

    def put_chunk(self, owner, upload_id, index, data):
        self.chunks.setdefault((owner, upload_id), {})[index] = data

    def put_metadata(self, owner, upload_id, meta):
        self.meta[(owner, upload_id)] = meta

    def exists(self, owner, upload_id):
        return (owner, upload_id) in self.chunks or (owner, upload_id) in self.meta

    def get_metadata(self, owner, upload_id):
        return self.meta.get((owner, upload_id))

    def stored_bytes(self, owner, upload_id):
        return sum(len(d) for d in self.chunks.get((owner, upload_id), {}).values())

    def received_indices(self, owner, upload_id):
        return sorted(self.chunks.get((owner, upload_id), {}))

    def chunk_count(self, owner, upload_id):
        return len(self.chunks.get((owner, upload_id), {}))

    def assemble(self, owner, upload_id, name, extension):
        self.assembled.append((owner, upload_id, name, extension))

    def discard(self, owner, upload_id):
        self.discarded.append((owner, upload_id))


@pytest.fixture
def svc():
    return ChunkedUploadService(FakeStore())


def first_chunk(svc, **kw):
    args = dict(owner="ana", upload_id="up-1", index=0, total=1, data=b"x", name="Reunión 1", mode="resumen", email=None, extension=".MP3")
    args.update(kw)
    return svc.receive_chunk(**args)


@pytest.mark.parametrize("bad", ["../x", "a/b", "", "x" * 65, "a b"])
def test_rejects_unsafe_upload_ids(svc, bad):
    with pytest.raises(InvalidRequestError):
        first_chunk(svc, upload_id=bad)


@pytest.mark.parametrize("bad", ["exe", "", "mp3/../x"])
def test_rejects_unsupported_extensions(svc, bad):
    with pytest.raises(InvalidRequestError):
        first_chunk(svc, extension=bad)


def test_first_chunk_stores_normalised_single_line_metadata(svc):
    first_chunk(svc, name="../../etc/Pass\nwd.mp3", mode="resumen\nx", email="a@x.com\nb")
    meta = dict(svc.store.meta[("ana", "up-1")])
    assert meta.pop("job_id")
    assert meta == {"extension": "mp3", "name": "pass_wd", "mode": "resumen x", "email": "a@x.com b", "total": "1",
                    "speakers": ""}


def test_complete_assembles_and_returns_job_data(svc):
    first_chunk(svc, email="a@x.com")
    done = svc.complete("ana", "up-1")
    assert (done.name, done.mode, done.email) == ("reunión 1", "resumen", "a@x.com")
    assert svc.store.assembled == [("ana", "up-1", done.job_id, "mp3")]


def test_complete_unknown_upload_is_not_found(svc):
    with pytest.raises(UploadNotFoundError):
        svc.complete("ana", "nope")


def test_other_owner_cannot_complete_an_upload(svc):
    first_chunk(svc)
    with pytest.raises(UploadNotFoundError):
        svc.complete("bob", "up-1")


def test_other_owner_cancelling_does_not_discard_the_upload(svc):
    first_chunk(svc)
    svc.cancel("bob", "up-1")
    assert svc.store.discarded == []


def test_cancelling_an_upload_that_does_not_exist_is_not_an_error(svc):
    svc.cancel("ana", "never-started")
    assert svc.store.discarded == []


def test_complete_without_metadata_or_chunks_is_invalid(svc):
    svc.store.put_chunk("ana", "up-2", 1, b"x")
    with pytest.raises(InvalidRequestError):
        svc.complete("ana", "up-2")
    svc.store.put_metadata("ana", "up-3", {"extension": "mp3", "name": "a", "mode": "resumen", "email": None})
    with pytest.raises(InvalidRequestError):
        svc.complete("ana", "up-3")


def test_complete_rejects_unknown_mode(svc):
    first_chunk(svc, mode="inventado")
    with pytest.raises(InvalidRequestError):
        svc.complete("ana", "up-1")


def test_cancel_discards(svc):
    first_chunk(svc)
    svc.cancel("ana", "up-1")
    assert svc.store.discarded == [("ana", "up-1")]


# --- size limits ---
def limited(max_chunk=10, max_total=25):
    return ChunkedUploadService(FakeStore(), max_chunk_bytes=max_chunk, max_total_bytes=max_total)


def test_chunk_over_the_per_chunk_limit_is_rejected_and_not_stored():
    svc = limited()
    with pytest.raises(PayloadTooLargeError):
        first_chunk(svc, data=b"x" * 11)
    assert not svc.store.exists("ana", "up-1")


def test_upload_exceeding_total_limit_is_rejected_and_discarded():
    svc = limited()
    first_chunk(svc, index=0, total=3, data=b"x" * 10)
    first_chunk(svc, index=1, total=3, data=b"x" * 10)
    with pytest.raises(PayloadTooLargeError):
        first_chunk(svc, index=2, total=3, data=b"x" * 6)
    assert svc.store.discarded == [("ana", "up-1")]


def test_replaying_the_same_chunk_index_does_not_inflate_the_total():
    svc = limited()
    for _ in range(5):
        first_chunk(svc, index=0, total=1, data=b"x" * 10)  # same slot overwritten


@pytest.mark.parametrize("index,total", [(-1, 3), (3, 3), (0, 0), (0, 10_000)])
def test_rejects_inconsistent_chunk_numbering(index, total):
    with pytest.raises(InvalidRequestError):
        first_chunk(limited(), index=index, total=total)


def test_starting_an_upload_sweeps_abandoned_ones():
    class Store(FakeStore):
        purged = []

        def purge_older_than(self, max_age_seconds):
            self.purged.append(max_age_seconds)
            return 0

    store = Store()
    ChunkedUploadService(store, stale_after_seconds=60).receive_chunk(
        "ana", "u1", 0, 2, b"x", name="a", mode="resumen", email="", extension="mp3")
    assert store.purged == [60]


def test_status_reports_received_chunks_and_is_empty_for_unknown_uploads(svc):
    assert svc.received("ana", "nuevo") == []
    first_chunk(svc)
    assert svc.received("ana", "up-1") == [0]


def test_status_rejects_unsafe_upload_ids(svc):
    with pytest.raises(InvalidRequestError):
        svc.received("ana", "../x")


def test_complete_rejects_an_upload_with_missing_chunks(svc):
    first_chunk(svc, index=0, total=3)
    first_chunk(svc, index=2, total=3)
    with pytest.raises(InvalidRequestError):
        svc.complete("ana", "up-1")
    assert svc.store.assembled == []


def test_complete_accepts_an_upload_with_every_chunk(svc):
    for i in range(3):
        first_chunk(svc, index=i, total=3)
    svc.complete("ana", "up-1")
    assert len(svc.store.assembled) == 1


# --- the job exists from the first chunk ---
class FakeHistory:
    def __init__(self):
        self.jobs, self.events = {}, []

    def start_job(self, owner, *, job_id, audio_filename, mode, email, status="pending"):
        self.jobs[job_id] = {"owner": owner, "name": audio_filename, "mode": mode, "email": email, "status": status}
        self.events.append(("start", job_id, status))

    def get(self, owner, job_id):
        job = self.jobs.get(job_id)
        if not job or job["owner"] != owner:
            return None
        return type("R", (), {"job_id": job_id, "status": job["status"]})

    def restart_job(self, job_id):
        self.jobs[job_id]["status"] = "processing"
        self.events.append(("processing", job_id))

    def delete(self, owner, job_id):
        self.events.append(("delete", job_id))
        return self.jobs.pop(job_id, None) is not None


@pytest.fixture
def tracked():
    history = FakeHistory()
    return ChunkedUploadService(FakeStore(), history=history), history


def test_first_chunk_registers_an_uploading_job_and_returns_its_id(tracked):
    svc, history = tracked
    job_id = first_chunk(svc, name="Reunión 1", email="a@x.com").job_id
    assert history.jobs[job_id] == {
        "owner": "ana", "name": "reunión 1", "mode": "resumen", "email": "a@x.com", "status": "uploading"}
    assert svc.store.meta[("ana", "up-1")]["job_id"] == job_id


def test_later_chunks_and_a_resent_first_chunk_keep_the_same_job(tracked):
    svc, history = tracked
    job_id = first_chunk(svc, index=0, total=2).job_id
    assert first_chunk(svc, index=1, total=2).job_id == job_id
    assert first_chunk(svc, index=0, total=2).job_id == job_id
    assert [e for e in history.events if e[0] == "start"] == [("start", job_id, "uploading")]


def test_a_job_deleted_meanwhile_is_registered_again_on_resume(tracked):
    svc, history = tracked
    job_id = first_chunk(svc, index=0, total=2).job_id
    history.jobs.clear()
    assert first_chunk(svc, index=1, total=2).job_id == job_id
    assert history.jobs[job_id]["status"] == "uploading"


def test_complete_marks_the_job_as_processing_before_returning(tracked):
    svc, history = tracked
    job_id = first_chunk(svc).job_id
    done = svc.complete("ana", "up-1")
    assert done.job_id == job_id and history.jobs[job_id]["status"] == "processing"
    assert svc.store.assembled == [("ana", "up-1", job_id, "mp3")]


def test_a_rejected_upload_leaves_no_job_behind(tracked):
    svc, history = tracked
    svc.max_chunk_bytes = 1
    with pytest.raises(PayloadTooLargeError):
        first_chunk(svc, data=b"xx")
    assert history.jobs == {}


def test_exceeding_the_total_limit_removes_the_job(tracked):
    svc, history = tracked
    svc.max_total_bytes = 1
    with pytest.raises(PayloadTooLargeError):
        first_chunk(svc, data=b"xx")
    assert history.jobs == {}


def test_cancel_removes_the_uploading_job_and_its_parts(tracked):
    svc, history = tracked
    first_chunk(svc)
    svc.cancel("ana", "up-1")
    assert history.jobs == {} and svc.store.discarded == [("ana", "up-1")]


def test_cancel_never_removes_a_job_that_already_left_the_uploading_state(tracked):
    svc, history = tracked
    job_id = first_chunk(svc).job_id
    history.jobs[job_id]["status"] = "processing"
    svc.cancel("ana", "up-1")
    assert job_id in history.jobs


def test_the_speaker_option_chosen_at_upload_time_survives_until_complete(svc):
    first_chunk(svc, identify_speakers=True)
    assert svc.complete("ana", "up-1").identify_speakers is True
    first_chunk(svc, upload_id="up-2")
    assert svc.complete("ana", "up-2").identify_speakers is False
