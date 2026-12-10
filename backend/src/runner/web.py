"""Web layer - FastAPI application with REST API endpoints."""

import functools
import logging
from fastapi import FastAPI, APIRouter, UploadFile, File, Form, HTTPException, BackgroundTasks, Depends
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path

from starlette.concurrency import run_in_threadpool
from uuid import uuid4

from backend.src.web.auth.routes import router as auth_router
from backend.src.web.auth.dependencies import require_user
from backend.src.web.schemas import (
    ChatStreamIn, ConversationMessageIn, ParseTranscriptIn, ProcessTextIn, RenameTranscriptionIn, SaveTranscriptionIn,
)
from backend.src.application.uploads import ChunkedUploadService
from backend.src.domain.transcript_import import parse_transcript
from backend.src.infrastructure.storage.upload_store import LocalUploadStore

from backend.src.application.audio_jobs import AudioJobService, AudioIntakeService
from backend.src.application.summary_retry import SummaryRetryService
from backend.src.infrastructure.settings import Settings
from backend.src.web.csrf import csrf_origin_middleware
from backend.src.application.chat import ChatService
from backend.src.infrastructure.ai.providers import create_chat
from backend.src.application.history import TranscriptionHistoryService
from backend.src.domain.exceptions import InvalidRequestError, JobNotFoundError, PayloadTooLargeError, UploadNotFoundError
from backend.src.infrastructure.persistence.history import SQLAlchemyTranscriptionHistory
from backend.src.application.use_cases import ProcessAudioUseCase, ProcessTextUseCase
from backend.src.infrastructure.email.system_email_sender import SystemEmailNotifier
from backend.src.infrastructure.storage.audio_library import LocalAudioLibrary
from backend.src.infrastructure.storage.job_files import CompositeJobFiles, LocalJobFiles
from backend.src.infrastructure.dependency_injection import (
    create_transcription_service,
)
from backend.src.infrastructure.persistence.migrations import migrate_legacy_summaries
from backend.src.infrastructure.persistence import get_engine, get_session, init_db

logging.basicConfig(level=Settings.from_env().log_level)
logger = logging.getLogger(__name__)

AUDIO_DIR = "audios"

init_db()  # composition root: schema exists before the first request

@functools.lru_cache(maxsize=1)
def get_transcription_service():
    """Composition root: adapters are wired once and shared (the service holds no per-request state)."""
    return create_transcription_service(get_settings())


@functools.lru_cache(maxsize=1)
def get_history_service() -> TranscriptionHistoryService:
    base = Path(get_settings().app_base_dir)
    files = CompositeJobFiles(
        LocalJobFiles([AUDIO_DIR, base / "transcripts", base / "outputs", base / "outputs" / "metrics"]),
        LocalUploadStore(UPLOADS_TEMP_DIR, AUDIO_DIR),  # parts of an upload still in progress
    )
    return TranscriptionHistoryService(SQLAlchemyTranscriptionHistory(get_session), files)


@functools.lru_cache(maxsize=1)
def get_audio_job_service() -> AudioJobService:
    return AudioJobService(
        history=get_history_service().history,
        library=LocalAudioLibrary(AUDIO_DIR),
        processor=ProcessAudioUseCase(get_transcription_service()),
        notifier=SystemEmailNotifier(),
        max_concurrent=get_settings().max_concurrent_jobs,
    )


def get_summary_retry_service() -> SummaryRetryService:
    return SummaryRetryService(
        history=get_history_service().history,
        text_processor=ProcessTextUseCase(get_transcription_service()),
    )


def get_settings() -> Settings:
    """Configuration snapshot; read per call so services built later see current values."""
    return Settings.from_env()


def get_intake_service() -> AudioIntakeService:
    return AudioIntakeService(LocalAudioLibrary(AUDIO_DIR), max_bytes=get_settings().max_upload_bytes)


def get_upload_service() -> ChunkedUploadService:
    # Not cached: UPLOADS_TEMP_DIR is read at import time and tests reload the module.
    return ChunkedUploadService(
        LocalUploadStore(UPLOADS_TEMP_DIR, AUDIO_DIR),
        max_chunk_bytes=get_settings().max_chunk_bytes,
        max_total_bytes=get_settings().max_upload_bytes,
        history=get_history_service().history,
    )


def owner_of(user: dict) -> str:
    """Stable owner key of the authenticated user (same one used for the local user row)."""
    return user.get("email") or f"{user.get('sub')}@oauth"


# Create FastAPI app
app = FastAPI(
    title="TranscriberApp API",
    description="API for audio transcription and text summarization",
    version="1.0.0",
)


@app.exception_handler(JobNotFoundError)
async def _job_not_found(_request, _exc):
    return JSONResponse(status_code=404, content={"detail": "Not found"})


@app.exception_handler(UploadNotFoundError)
async def _upload_not_found(_request, exc):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(PayloadTooLargeError)
async def _payload_too_large(_request, exc):
    return JSONResponse(status_code=413, content={"detail": str(exc)})


@app.exception_handler(InvalidRequestError)
async def _invalid_request(_request, exc):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.on_event("startup")
def run_startup_migrations() -> None:
    migrate_legacy_summaries(get_engine())


@app.on_event("startup")
def recover_interrupted_jobs_on_startup() -> None:
    get_history_service().recover_interrupted_jobs()

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(get_settings().cors_allowed_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Auth routes (login/callback/check/logout) — no auth required on these
app.middleware("http")(csrf_origin_middleware)
app.include_router(auth_router)

# Router for protected endpoints — all require logged_in cookie
_api = APIRouter(dependencies=[Depends(require_user)])

# Directorio temporal para chunks
UPLOADS_TEMP_DIR = get_settings().uploads_temp_dir
Path(UPLOADS_TEMP_DIR).mkdir(parents=True, exist_ok=True)


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "ok", "service": "TranscriberApp API"}


@_api.post("/api/process-audio")
async def process_audio(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    mode: str = Form(...),
    email: str = Form(default=None),
    identifySpeakers: bool = Form(default=False),
    user: dict = Depends(require_user),
):
    """Accept one audio and start processing in background; the client polls /api/status/{job_id}."""
    job_id = str(uuid4())
    data = await file.read(get_settings().max_upload_bytes + 1)
    get_intake_service().receive(file.filename, data, job_id)
    get_audio_job_service().register(owner_of(user), job_id, Path(file.filename).stem, mode, email)
    background_tasks.add_task(
        process_audio_job, user=user, job_id=job_id, nombre=Path(file.filename).stem, modo=mode, email=email,
        audio_key=job_id, identify_speakers=identifySpeakers,
    )
    return {"success": True, "status": "processing", "job_id": job_id}


@_api.post("/api/retry-summary/{job_id}")
async def retry_summary(job_id: str, background_tasks: BackgroundTasks, user: dict = Depends(require_user)):
    """Retry only the summary of a failed job, reusing its stored transcription (no new transcription cost)."""
    get_summary_retry_service().start(owner_of(user), job_id)
    background_tasks.add_task(retry_summary_job, user=user, job_id=job_id)
    return {"success": True, "status": "processing", "job_id": job_id}


@_api.post("/api/retry-audio/{job_id}")
async def retry_audio(job_id: str, background_tasks: BackgroundTasks, user: dict = Depends(require_user)):
    """Reprocess a failed job with the audio still stored on the server (no new upload)."""
    get_audio_job_service().retry_start(owner_of(user), job_id)
    background_tasks.add_task(retry_audio_job, user=user, job_id=job_id)
    return {"success": True, "status": "processing", "job_id": job_id}


@_api.post("/api/parse-transcript")
async def parse_transcript_file(payload: ParseTranscriptIn, user: dict = Depends(require_user)):
    """Clean a transcript exported by Teams/Zoom/Meet (VTT/SRT/text) so it can skip transcription."""
    parsed = parse_transcript(payload.content, payload.filename)
    if not parsed.text:
        raise HTTPException(status_code=400, detail="El archivo no contiene texto")
    return {"text": parsed.text, "speakers": parsed.speakers}


@_api.post("/api/process-text")
async def process_text(payload: ProcessTextIn):
    """
    Process text for summarization.

    Args:
        text: Input text to summarize
        mode: Summarization mode
        filename: Optional filename for reference
        email: Optional email for notifications

    Returns:
        JSON with job_id, transcription, and summary
    """
    job_id = payload.job_id or str(uuid4())
    text = (payload.text or "").strip()
    mode = payload.mode or "resumen"
    filename = payload.filename or "text_input"
    email = payload.email or None

    try:
        if not text:
            raise HTTPException(status_code=400, detail="No text provided")

        transcription_service = get_transcription_service()
        use_case = ProcessTextUseCase(transcription_service)

        result = use_case.execute(
            text=text,
            mode=mode,
            filename=filename,
            email=email,
            job_id=job_id,
        )

        logger.info(f"[process-text] mode={mode} markdown_len={len(result.summary_output or '')} transcription_len={len(text)}")

        return JSONResponse(
            status_code=200,
            content={
                "success": result.success,
                "job_id": result.job_id,
                "transcription": result.transcription_text,
                "markdown": result.summary_output,
                "mode": result.mode,
                "error": result.error,
            }
        )

    except HTTPException:
        raise
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={
                "success": False,
                "job_id": job_id,
                "error": str(e),
            }
        )


@_api.post("/api/upload-chunk")
async def upload_chunk(
    chunk: UploadFile = File(...),
    chunkIndex: int = Form(...),
    totalChunks: int = Form(...),
    uploadId: str = Form(...),
    nombre: str = Form(...),
    modo: str = Form(...),
    email: str = Form(default=None),
    extension: str = Form(...),
    identifySpeakers: bool = Form(default=False),
    user: dict = Depends(require_user),
):
    """Receive one chunk of a large audio upload."""
    content = await chunk.read(get_settings().max_chunk_bytes + 1)
    received = get_upload_service().receive_chunk(
        owner_of(user), uploadId, chunkIndex, totalChunks, content, nombre, modo, email, extension,
        identify_speakers=identifySpeakers,
    )
    return {
        "status": "chunk_received", "chunkIndex": chunkIndex, "uploadId": uploadId,
        "receivedSize": received.size, "jobId": received.job_id,
    }


@_api.post("/api/upload-complete")
async def upload_complete(
    background_tasks: BackgroundTasks,
    uploadId: str = Form(...),
    user: dict = Depends(require_user),
):
    """Assemble the chunks and start processing in background."""
    done = await run_in_threadpool(get_upload_service().complete, owner_of(user), uploadId)
    job_id = done.job_id
    background_tasks.add_task(
        process_audio_job, user=user, job_id=job_id, nombre=done.name, modo=done.mode, email=done.email,
        audio_key=job_id, identify_speakers=done.identify_speakers,
    )
    return {"status": "processing", "job_id": job_id, "message": "Audio recibido. Procesamiento iniciado."}


@_api.get("/api/upload-status/{upload_id}")
async def upload_status(upload_id: str, user: dict = Depends(require_user)):
    """Chunks already received for an upload (empty if none), used to resume interrupted uploads."""
    return {"uploadId": upload_id, "received": get_upload_service().received(owner_of(user), upload_id)}


@_api.post("/api/upload-cancel")
async def upload_cancel(uploadId: str = Form(...), user: dict = Depends(require_user)):
    """Cancel a chunked upload session."""
    get_upload_service().cancel(owner_of(user), uploadId)
    return {"status": "cancelled", "uploadId": uploadId, "message": "Upload cancelado."}


@_api.get("/api/status/{job_id}")
def get_status(job_id: str, user: dict = Depends(require_user)):
    """Get the status of a processing job."""
    record = get_history_service().find(owner_of(user), job_id)
    if record is None:
        raise JobNotFoundError(job_id)
    return {
        "job_id": record.job_id,
        "status": record.status,
        "transcription": record.transcription_text,
        "summary": record.summary_output,
        "mode": record.mode,
        "error": record.error_message,
        "stage": get_transcription_service().progress.get(record.job_id) if record.status == "processing" else None,
    }


def process_audio_job(
    user: dict, job_id: str, nombre: str, modo: str, email: str = None, audio_key: str = None,
    identify_speakers: bool = False,
):
    """Background task: delegate to the audio job use case."""
    get_audio_job_service().run(
        owner_of(user), job_id, nombre, modo, email, audio_key=audio_key, identify_speakers=identify_speakers,
    )


def retry_audio_job(user: dict, job_id: str):
    """Background task: process again the stored audio of a failed job."""
    get_audio_job_service().retry_run(owner_of(user), job_id)


def retry_summary_job(user: dict, job_id: str):
    """Background task: summarize the stored transcription of a failed job."""
    get_summary_retry_service().run(owner_of(user), job_id)


# =============================================================================
# Transcription history endpoints (replaces IndexedDB)
# =============================================================================

@_api.post("/api/transcriptions")
def save_transcription(payload: SaveTranscriptionIn, user: dict = Depends(require_user)):
    """Persist a completed transcription.

    All processings under the same audio_filename are grouped into one record;
    each mode's summary is stored separately.
    """
    job_id = get_history_service().save(
        owner_of(user),
        job_id=payload.job_id,
        audio_filename=payload.audio_filename or "unknown",
        mode=payload.mode or "resumen",
        transcription_text=payload.transcription_text,
        summary_output=payload.summary_output or "",
        email=payload.email,
        audio_path=payload.audio_path,
    )
    return {"ok": True, "job_id": job_id}


def _iso(value):
    return value.isoformat() if value else None


@_api.get("/api/transcriptions")
def list_transcriptions(user: dict = Depends(require_user)):
    """List the authenticated user's transcriptions."""
    return [
        {
            "job_id": t.job_id,
            "audio_filename": t.audio_filename,
            "mode": t.mode,
            "status": t.status,
            "summaries": t.summaries,
            "created_at": _iso(t.created_at),
        }
        for t in get_history_service().list(owner_of(user))
    ]


@_api.get("/api/transcriptions/{job_id}")
def get_transcription(job_id: str, user: dict = Depends(require_user)):
    """Get a single transcription with full content."""
    t = get_history_service().get(owner_of(user), job_id)
    return {
        "job_id": t.job_id,
        "audio_filename": t.audio_filename,
        "mode": t.mode,
        "status": t.status,
        "transcription_text": t.transcription_text,
        "summary_output": t.summary_output,
        "summaries": t.summaries,
        "created_at": _iso(t.created_at),
    }


@_api.patch("/api/transcriptions/{job_id}")
def rename_transcription(job_id: str, payload: RenameTranscriptionIn, user: dict = Depends(require_user)):
    """Rename a transcription (audio_filename)."""
    get_history_service().rename(owner_of(user), job_id, payload.audio_filename or "")
    return {"ok": True}


@_api.delete("/api/transcriptions/{job_id}")
def delete_transcription(job_id: str, user: dict = Depends(require_user)):
    """Delete a transcription."""
    get_history_service().delete(owner_of(user), job_id)
    return {"ok": True}


# =============================================================================
# Conversation endpoints
# =============================================================================

@_api.post("/api/conversations")
def add_conversation_message(payload: ConversationMessageIn, user: dict = Depends(require_user)):
    """Add a message to a transcription's conversation."""
    get_history_service().add_message(owner_of(user), payload.job_id, payload.role, payload.content)
    return {"ok": True}


@_api.get("/api/conversations/{job_id}")
def get_conversation(job_id: str, user: dict = Depends(require_user)):
    """Get all messages for a transcription's conversation."""
    return [{"role": m.role, "content": m.content} for m in get_history_service().conversation(owner_of(user), job_id)]


# =============================================================================
# Chat streaming endpoint
# =============================================================================


@functools.lru_cache(maxsize=1)
def get_chat_service() -> ChatService:
    return ChatService(create_chat(get_settings()), get_history_service())


@_api.post("/api/chat/stream")
async def chat_stream(payload: ChatStreamIn, user: dict = Depends(require_user)):
    """Stream a chat response about a transcription."""
    chunks = get_chat_service().stream(
        owner_of(user), payload.job_id, payload.message, payload.history, payload.include_transcription)
    return StreamingResponse(
        chunks,
        media_type="text/plain",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
    )


app.include_router(_api)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8002)
