"""Chunked-upload endpoints must not be usable for path traversal (M6)."""
import importlib

import pytest
from fastapi.testclient import TestClient

from backend.src.web.auth.session import create_session_token

SECRET = "s" * 32


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    chunks = tmp_path / "work" / "chunks"
    monkeypatch.setenv("SESSION_SECRET", SECRET)
    monkeypatch.setenv("POSTGRES_URL", f"sqlite:///{tmp_path}/t.db")
    monkeypatch.setenv("UPLOADS_TEMP_DIR", str(chunks))
    from backend.src.runner import web
    web = importlib.reload(web)
    jobs = []
    monkeypatch.setattr(web, "process_audio_job", lambda **kw: jobs.append(kw))
    client = TestClient(web.app)
    client.cookies.set("session", create_session_token({"sub": "1", "email": "a@b.c", "username": "a"}, SECRET))
    return type("Env", (), {"web": web, "client": client, "root": tmp_path, "chunks": chunks, "jobs": jobs})


def send_chunk(env, upload_id="up-1", nombre="reunion", extension="mp3", modo="resumen"):
    return env.client.post(
        "/api/upload-chunk",
        data={"chunkIndex": "0", "totalChunks": "1", "uploadId": upload_id,
              "nombre": nombre, "modo": modo, "extension": extension},
        files={"chunk": ("chunk_0", b"audio-bytes")},
    )


def test_valid_upload_flow_still_works(env):
    assert send_chunk(env, upload_id="3f2b-uuid_1", nombre="reunión 1").status_code == 200
    assert env.client.post("/api/upload-complete", data={"uploadId": "3f2b-uuid_1"}).status_code == 200
    job = env.jobs[0]
    assert job["nombre"] == "reunión 1" and job["audio_key"] == job["job_id"]
    assert (env.root / "audios" / f"{job['job_id']}.mp3").read_bytes() == b"audio-bytes"
    assert env.jobs[0]["nombre"] == "reunión 1"


@pytest.mark.parametrize("bad_id", ["../escape", "..", "a/b", "a\\b", "", "x" * 65])
def test_upload_chunk_rejects_unsafe_upload_id(env, bad_id):
    assert send_chunk(env, upload_id=bad_id).status_code in (400, 404, 422)
    assert not (env.root / "work" / "escape").exists()
    assert not (env.root / "work" / "chunks" / ".." / "escape").exists()


def test_upload_cancel_cannot_delete_directories_outside_uploads(env):
    victim = env.root / "work" / "victim"
    victim.mkdir(parents=True)
    (victim / "keep.txt").write_text("x")
    resp = env.client.post("/api/upload-cancel", data={"uploadId": "../victim"})
    assert resp.status_code == 400
    assert (victim / "keep.txt").exists()


def test_upload_complete_rejects_unsafe_upload_id(env):
    (env.root / "work" / "victim").mkdir(parents=True)
    assert env.client.post("/api/upload-complete", data={"uploadId": "../victim"}).status_code == 400


@pytest.mark.parametrize("bad_ext", ["../../evil", "exe", "mp3/../x", ""])
def test_upload_chunk_rejects_unsupported_extension(env, bad_ext):
    assert send_chunk(env, extension=bad_ext).status_code in (400, 422)


def test_extension_is_normalised(env):
    assert send_chunk(env, extension=".MP3").status_code == 200
    env.client.post("/api/upload-complete", data={"uploadId": "up-1"})
    assert (env.root / "audios" / f"{env.jobs[0]['job_id']}.mp3").exists()


def test_nombre_cannot_escape_audios_directory(env):
    send_chunk(env, nombre="../../pwned.txt")
    assert env.client.post("/api/upload-complete", data={"uploadId": "up-1"}).status_code == 200
    assert (env.root / "audios" / f"{env.jobs[0]['job_id']}.mp3").exists()
    assert not (env.root.parent / "pwned.mp3").exists()
    assert "/" not in env.jobs[0]["nombre"] and ".." not in env.jobs[0]["nombre"]


def test_nombre_cannot_inject_metadata_lines(env):
    send_chunk(env, nombre="x\nejecutivo\nvictim@example.com", modo="resumen")
    env.client.post("/api/upload-complete", data={"uploadId": "up-1"})
    assert env.jobs[0]["modo"] == "resumen"
    assert env.jobs[0]["email"] is None


def other_user_client(env):
    other = TestClient(env.client.app)
    other.cookies.set("session", create_session_token({"sub": "2", "email": "b@b.c", "username": "b"}, SECRET))
    return other


def test_other_user_cannot_complete_someone_elses_upload(env):
    send_chunk(env)
    other = other_user_client(env)
    assert other.post("/api/upload-complete", data={"uploadId": "up-1"}).status_code == 404
    assert env.client.post("/api/upload-complete", data={"uploadId": "up-1"}).status_code == 200


def test_other_user_cannot_cancel_someone_elses_upload(env):
    send_chunk(env)
    other = other_user_client(env)
    assert other.post("/api/upload-cancel", data={"uploadId": "up-1"}).status_code == 200
    # The other user's cancel was a no-op: the owner can still complete the upload.
    assert env.client.post("/api/upload-complete", data={"uploadId": "up-1"}).status_code == 200


def test_cancelling_an_unknown_upload_is_idempotent(env):
    assert env.client.post("/api/upload-cancel", data={"uploadId": "never-started"}).status_code == 200


def test_other_user_chunks_with_same_upload_id_do_not_mix(env):
    send_chunk(env)
    other = other_user_client(env)
    other.post(
        "/api/upload-chunk",
        data={"chunkIndex": "1", "totalChunks": "2", "uploadId": "up-1",
              "nombre": "x", "modo": "resumen", "extension": "mp3"},
        files={"chunk": ("chunk_1", b"intruso")},
    )
    env.client.post("/api/upload-complete", data={"uploadId": "up-1"})
    assert (env.root / "audios" / f"{env.jobs[0]['job_id']}.mp3").read_bytes() == b"audio-bytes"


def test_oversized_chunk_gets_413(env, monkeypatch):
    monkeypatch.setenv("MAX_CHUNK_MB", "0")
    assert send_chunk(env, upload_id="big").status_code == 413


def test_oversized_process_audio_gets_413(env, monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_MB", "0")
    resp = env.client.post("/api/process-audio", data={"mode": "resumen"}, files={"file": ("a.mp3", b"abc")})
    assert resp.status_code == 413


def test_upload_status_lists_received_chunks_so_clients_can_resume(env):
    assert env.client.get("/api/upload-status/up-r").json() == {"uploadId": "up-r", "received": []}
    send_chunk(env, upload_id="up-r")
    assert env.client.get("/api/upload-status/up-r").json()["received"] == [0]


# --- the job exists since the first chunk ---
def test_first_chunk_creates_an_uploading_job_visible_to_the_client(env):
    body = send_chunk(env, upload_id="up-9", nombre="charla").json()
    job_id = body["jobId"]
    assert env.client.get(f"/api/status/{job_id}").json()["status"] == "uploading"
    listed = [t for t in env.client.get("/api/transcriptions").json() if t["job_id"] == job_id]
    assert listed and listed[0]["status"] == "uploading" and listed[0]["audio_filename"] == "charla"


def test_complete_keeps_the_same_job_and_it_is_processing_when_answering(env):
    job_id = send_chunk(env, upload_id="up-9").json()["jobId"]
    done = env.client.post("/api/upload-complete", data={"uploadId": "up-9"}).json()
    assert done["job_id"] == job_id
    assert env.client.get(f"/api/status/{job_id}").json()["status"] == "processing"
    assert env.jobs[0]["job_id"] == job_id


def test_cancel_removes_the_uploading_job(env):
    job_id = send_chunk(env, upload_id="up-9").json()["jobId"]
    assert env.client.post("/api/upload-cancel", data={"uploadId": "up-9"}).status_code == 200
    assert env.client.get(f"/api/status/{job_id}").status_code == 404


def test_unknown_job_status_is_404(env):
    assert env.client.get("/api/status/no-such-job").status_code == 404


def test_deleting_an_uploading_job_drops_its_staged_parts(env):
    job_id = send_chunk(env, upload_id="up-9").json()["jobId"]
    assert env.client.delete(f"/api/transcriptions/{job_id}").status_code == 200
    assert not any(env.chunks.rglob("chunk_*"))


def test_single_request_upload_registers_the_job_before_answering(env):
    res = env.client.post("/api/process-audio", data={"mode": "resumen"}, files={"file": ("charla.mp3", b"x")})
    job_id = res.json()["job_id"]
    assert env.client.get(f"/api/status/{job_id}").json()["status"] == "processing"


def test_status_exposes_the_stage_only_while_processing(env):
    job_id = send_chunk(env, upload_id="up-9").json()["jobId"]
    env.client.post("/api/upload-complete", data={"uploadId": "up-9"})
    env.web.get_transcription_service().progress.report(job_id, "identifying_speakers")
    assert env.client.get(f"/api/status/{job_id}").json()["stage"] == "identifying_speakers"
    env.web.get_history_service().history.fail_job(job_id, "x")
    assert env.client.get(f"/api/status/{job_id}").json()["stage"] is None


def test_the_speaker_option_chosen_with_the_first_chunk_reaches_the_job(env):
    env.client.post(
        "/api/upload-chunk",
        data={"chunkIndex": "0", "totalChunks": "1", "uploadId": "up-sp", "nombre": "r", "modo": "resumen",
              "extension": "mp3", "identifySpeakers": "true"},
        files={"chunk": ("chunk_0", b"x")},
    )
    env.client.post("/api/upload-complete", data={"uploadId": "up-sp"})
    send_chunk(env, upload_id="up-no")
    env.client.post("/api/upload-complete", data={"uploadId": "up-no"})
    assert [j["identify_speakers"] for j in env.jobs] == [True, False]
