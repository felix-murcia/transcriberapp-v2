"""Disk adapter of UploadStorePort (C3)."""
from backend.src.infrastructure.storage.upload_store import LocalUploadStore


def store(tmp_path):
    return LocalUploadStore(tmp_path / "chunks", tmp_path / "audios")


def test_assemble_joins_chunks_in_numeric_order_and_removes_staging(tmp_path):
    s = store(tmp_path)
    for i in (10, 2, 0):
        s.put_chunk("ana", "u1", i, bytes([i]))
    s.assemble("ana", "u1", "reunion", "mp3")
    assert (tmp_path / "audios" / "reunion.mp3").read_bytes() == bytes([0, 2, 10])
    assert not s.exists("ana", "u1")


def test_owners_are_isolated(tmp_path):
    s = store(tmp_path)
    s.put_chunk("ana", "u1", 0, b"x")
    assert s.exists("ana", "u1") and not s.exists("bob", "u1")
    assert s.chunk_count("bob", "u1") == 0


def test_metadata_roundtrip_and_missing(tmp_path):
    s = store(tmp_path)
    assert s.get_metadata("ana", "u1") is None
    s.put_metadata("ana", "u1", {"extension": "mp3", "name": "a", "mode": "resumen", "email": "", "total": "3"})
    assert s.get_metadata("ana", "u1") == {
        "extension": "mp3", "name": "a", "mode": "resumen", "email": "", "total": "3", "job_id": "",
        "speakers": "",
    }


def test_metadata_keeps_the_job_the_upload_belongs_to(tmp_path):
    s = store(tmp_path)
    s.put_metadata("ana", "u1", {"extension": "mp3", "name": "a", "mode": "resumen", "email": "", "total": "3", "job_id": "job-9"})
    assert s.get_metadata("ana", "u1")["job_id"] == "job-9"


def test_delete_job_files_removes_the_staging_of_that_job_only(tmp_path):
    s = store(tmp_path)
    for owner, upload, job in (("ana", "u1", "job-1"), ("ana", "u2", "job-2"), ("bob", "u1", "job-3")):
        s.put_metadata(owner, upload, {"extension": "mp3", "name": "a", "mode": "resumen", "email": "", "total": "1", "job_id": job})
        s.put_chunk(owner, upload, 0, b"x")
    assert s.delete_job_files("job-1") == 1
    assert not s.exists("ana", "u1") and s.exists("ana", "u2") and s.exists("bob", "u1")


def test_delete_job_files_ignores_empty_ids_and_missing_dirs(tmp_path):
    s = store(tmp_path)
    assert s.delete_job_files("job-1") == 0
    s.put_metadata("ana", "u1", {"extension": "mp3", "name": "a", "mode": "resumen", "email": "", "total": "1"})
    assert s.delete_job_files("") == 0 and s.exists("ana", "u1")


def test_discard_removes_everything(tmp_path):
    s = store(tmp_path)
    s.put_chunk("ana", "u1", 0, b"x")
    s.discard("ana", "u1")
    assert not s.exists("ana", "u1")


def test_stored_bytes_sums_chunk_sizes(tmp_path):
    s = store(tmp_path)
    s.put_chunk("ana", "u1", 0, b"abc")
    s.put_chunk("ana", "u1", 1, b"de")
    assert s.stored_bytes("ana", "u1") == 5


def _age(path, seconds):
    import os, time
    t = time.time() - seconds
    os.utime(path, (t, t))


def test_purge_removes_only_stale_uploads_of_any_owner(tmp_path):
    s = store(tmp_path)
    s.put_chunk("ana", "old", 0, b"x")
    s.put_chunk("bob", "old2", 0, b"x")
    s.put_chunk("ana", "fresh", 0, b"x")
    _age(s._dir("ana", "old"), 7200)
    _age(s._dir("bob", "old2"), 7200)
    assert s.purge_older_than(3600) == 2
    assert not s.exists("ana", "old") and not s.exists("bob", "old2") and s.exists("ana", "fresh")


def test_purge_on_missing_base_dir_is_a_noop(tmp_path):
    assert store(tmp_path).purge_older_than(1) == 0


def test_received_indices_lists_stored_chunks_sorted(tmp_path):
    s = store(tmp_path)
    assert s.received_indices("ana", "u1") == []
    for i in (3, 0, 12):
        s.put_chunk("ana", "u1", i, b"x")
    assert s.received_indices("ana", "u1") == [0, 3, 12]


def test_metadata_keeps_the_speaker_option_and_reads_old_files_as_off(tmp_path):
    s = store(tmp_path)
    s.put_metadata("ana", "u1", {"extension": "mp3", "name": "n", "mode": "resumen", "email": "", "total": "1",
                                 "job_id": "j", "speakers": "1"})
    assert s.get_metadata("ana", "u1")["speakers"] == "1"
    path = next((tmp_path / "chunks").rglob("metadata.txt"))
    path.write_text("mp3\nn\nresumen\n\n1\nj")  # written before the option existed
    assert s.get_metadata("ana", "u1")["speakers"] == ""
