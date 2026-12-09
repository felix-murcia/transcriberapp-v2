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
    s.put_metadata("ana", "u1", {"extension": "mp3", "name": "a", "mode": "resumen", "email": ""})
    assert s.get_metadata("ana", "u1") == {"extension": "mp3", "name": "a", "mode": "resumen", "email": ""}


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
