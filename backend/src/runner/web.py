"""Web layer - FastAPI application with REST API endpoints."""

import functools
import logging
from fastapi import FastAPI, APIRouter, UploadFile, File, Form, HTTPException, BackgroundTasks, Depends
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
import os
from uuid import uuid4

from backend.src.web.auth.routes import router as auth_router
from backend.src.web.auth.dependencies import require_user
from backend.src.web.schemas import (
    ChatStreamIn, ConversationMessageIn, ProcessTextIn, RenameTranscriptionIn, SaveTranscriptionIn,
)
from backend.src.application.uploads import ChunkedUploadService
from backend.src.infrastructure.storage.upload_store import LocalUploadStore

from backend.src.application.audio_jobs import AudioJobService, ImmediateAudioService
from backend.src.web.csrf import csrf_origin_middleware
from backend.src.application.chat import ChatService
from backend.src.infrastructure.ai.gemini_chat import GeminiChat
from backend.src.application.history import TranscriptionHistoryService
from backend.src.domain.exceptions import InvalidRequestError, JobNotFoundError, PayloadTooLargeError, UploadNotFoundError
from backend.src.infrastructure.persistence.history import SQLAlchemyTranscriptionHistory
from backend.src.application.use_cases import ProcessAudioUseCase, ProcessTextUseCase
from backend.src.infrastructure.email.system_email_sender import SystemEmailNotifier
from backend.src.infrastructure.storage.audio_library import LocalAudioLibrary
from backend.src.infrastructure.dependency_injection import (
    create_transcription_service,
)
from backend.src.infrastructure.persistence.migrations import migrate_legacy_summaries
from backend.src.infrastructure.persistence import get_database_url, get_engine, get_session, init_db

# --- Database setup (shared configuration: infrastructure.persistence) ---
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)

DATABASE_URL = get_database_url()
engine = get_engine()
init_db()

@functools.lru_cache(maxsize=1)
def get_transcription_service():
    """Composition root: adapters are wired once and shared (the service holds no per-request state)."""
    return create_transcription_service()


@functools.lru_cache(maxsize=1)
def get_history_service() -> TranscriptionHistoryService:
    return TranscriptionHistoryService(SQLAlchemyTranscriptionHistory(get_session))


@functools.lru_cache(maxsize=1)
def get_audio_job_service() -> AudioJobService:
    return AudioJobService(
        history=get_history_service().history,
        library=LocalAudioLibrary("audios"),
        processor=ProcessAudioUseCase(get_transcription_service()),
        notifier=SystemEmailNotifier(),
    )


def _limit_bytes(env_name: str, default_mb: int) -> int:
    return int(float(os.getenv(env_name, default_mb)) * 1024 * 1024)


def get_immediate_service() -> ImmediateAudioService:
    return ImmediateAudioService(
        LocalAudioLibrary("audios"), ProcessAudioUseCase(get_transcription_service()), SystemEmailNotifier(),
        max_bytes=_limit_bytes("MAX_UPLOAD_MB", 500),
    )


def get_upload_service() -> ChunkedUploadService:
    # Not cached: UPLOADS_TEMP_DIR is read at import time and tests reload the module.
    return ChunkedUploadService(
        LocalUploadStore(UPLOADS_TEMP_DIR, "audios"),
        max_chunk_bytes=_limit_bytes("MAX_CHUNK_MB", 8),
        max_total_bytes=_limit_bytes("MAX_UPLOAD_MB", 500),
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
    migrate_legacy_summaries(engine)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",") if o.strip()],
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
UPLOADS_TEMP_DIR = os.getenv("UPLOADS_TEMP_DIR", "/tmp/audios_chunks")
Path(UPLOADS_TEMP_DIR).mkdir(parents=True, exist_ok=True)


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "ok", "service": "TranscriberApp API"}


@_api.post("/api/process-audio")
async def process_audio(
    file: UploadFile = File(...),
    mode: str = Form(...),
    email: str = Form(default=None),
):
    """Process a single audio file synchronously (transcription + summary)."""
    job_id = str(uuid4())
    try:
        data = await file.read(_limit_bytes("MAX_UPLOAD_MB", 500) + 1)
        result = get_immediate_service().run(file.filename, data, mode, email, job_id)
        return JSONResponse(
            status_code=200,
            content={
                "success": result["success"],
                "job_id": result.get("job_id"),
                "transcription": result.get("transcription"),
                "summary": result.get("summary"),
                "mode": result.get("mode"),
                "error": result.get("error"),
                "error_type": result.get("error_type"),
            },
        )
    except (InvalidRequestError, PayloadTooLargeError):
        raise
    except Exception as e:
        return JSONResponse(status_code=500, content={"success": False, "job_id": job_id, "error": str(e)})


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

        logger.info(f"[process-text] mode={mode} markdown_len={len(result.get('markdown') or '')} transcription_len={len(text)}")

        return JSONResponse(
            status_code=200,
            content={
                "success": result.get("status") == True or result.get("status") == "success",
                "job_id": result.get("job_id"),
                "transcription": result.get("transcription"),
                "markdown": result.get("markdown"),
                "mode": result.get("mode"),
                "error": result.get("error"),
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
    user: dict = Depends(require_user),
):
    """Receive one chunk of a large audio upload."""
    content = await chunk.read(_limit_bytes("MAX_CHUNK_MB", 8) + 1)
    received = get_upload_service().receive_chunk(
        owner_of(user), uploadId, chunkIndex, totalChunks, content, nombre, modo, email, extension,
    )
    return {"status": "chunk_received", "chunkIndex": chunkIndex, "uploadId": uploadId, "receivedSize": received}


@_api.post("/api/upload-complete")
async def upload_complete(
    background_tasks: BackgroundTasks,
    uploadId: str = Form(...),
    user: dict = Depends(require_user),
):
    """Assemble the chunks and start processing in background."""
    done = get_upload_service().complete(owner_of(user), uploadId)
    job_id = str(uuid4())
    background_tasks.add_task(
        process_audio_job, user=user, job_id=job_id, nombre=done.name, modo=done.mode, email=done.email,
    )
    return {"status": "processing", "job_id": job_id, "message": "Audio recibido. Procesamiento iniciado."}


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
        return {"job_id": job_id, "status": "processing"}
    return {
        "job_id": record.job_id,
        "status": record.status,
        "transcription": record.transcription_text,
        "summary": record.summary_output,
        "mode": record.mode,
        "error": record.error_message,
    }


def process_audio_job(user: dict, job_id: str, nombre: str, modo: str, email: str = None):
    """Background task: delegate to the audio job use case."""
    get_audio_job_service().run(owner_of(user), job_id, nombre, modo, email)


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

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("USE_MODEL", "gemini-2.5-flash-lite")

@functools.lru_cache(maxsize=1)
def get_chat_service() -> ChatService:
    return ChatService(GeminiChat(api_key=GEMINI_API_KEY, model=GEMINI_MODEL))


@_api.post("/api/chat/stream")
async def chat_stream(payload: ChatStreamIn):
    """Stream a chat response about a transcription."""
    chunks = get_chat_service().stream(payload.message, payload.transcription, payload.summaries, payload.history)
    return StreamingResponse(
        chunks,
        media_type="text/plain",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
    )


app.include_router(_api)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8002)
