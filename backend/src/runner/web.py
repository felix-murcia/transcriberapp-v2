"""Web layer - FastAPI application with REST API endpoints."""

import functools
import logging
from fastapi import FastAPI, APIRouter, UploadFile, File, Form, HTTPException, BackgroundTasks, Request, Depends
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
import os
import shutil
import json
import httpx
import requests
from uuid import uuid4
from datetime import datetime

from backend.src.web.auth.routes import router as auth_router
from backend.src.web.auth.dependencies import require_user
from backend.src.web.schemas import (
    ChatStreamIn, ConversationMessageIn, ProcessTextIn, RenameTranscriptionIn, SaveTranscriptionIn,
)
from backend.src.web.uploads import normalize_extension, safe_audio_stem, upload_dir_for

from backend.src.application.history import TranscriptionHistoryService
from backend.src.domain.exceptions import InvalidRequestError, JobNotFoundError
from backend.src.infrastructure.persistence.history import SQLAlchemyTranscriptionHistory
from backend.src.application.use_cases import ProcessAudioUseCase, ProcessTextUseCase
from backend.src.infrastructure.email.system_email_sender import send_transcription_email
from backend.src.infrastructure.dependency_injection import (
    create_transcription_service,
)
from backend.src.infrastructure.ai.prompts import label_for
from backend.src.infrastructure.ai.gemini_api import gemini_headers, gemini_url
from backend.src.infrastructure.persistence.migrations import migrate_legacy_summaries
from backend.src.infrastructure.persistence import get_database_url, get_engine, get_session, init_db
from backend.src.infrastructure.persistence.repositories import (
    UserRepository, TranscriptionRepository, TranscriptionModeRepository, ConversationRepository
)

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


def owner_of(user: dict) -> str:
    """Stable owner key of the authenticated user (same one used for the local user row)."""
    return user.get("email") or f"{user.get('sub')}@oauth"


def get_db():
    return get_session()


def get_or_create_user(db, user: dict) -> int:
    """Return the local user_id for the authenticated user, creating it if needed."""
    email = owner_of(user)
    repo = UserRepository(db)
    local = repo.get_by_email(email)
    if not local:
        local = repo.create(email=email, hashed_password="")
        db.commit()
    return local.id

# Create FastAPI app
app = FastAPI(
    title="TranscriberApp API",
    description="API for audio transcription and text summarization",
    version="1.0.0",
)


@app.exception_handler(JobNotFoundError)
async def _job_not_found(_request, _exc):
    return JSONResponse(status_code=404, content={"detail": "Not found"})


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
    background_tasks: BackgroundTasks = None,
):
    """
    Process an audio file for transcription and summarization.

    Args:
        file: Audio file (.mp3, .webm, etc.)
        mode: Summarization mode (tecnico, ejecutivo, etc.)
        email: Optional email for notifications
        background_tasks: FastAPI background tasks

    Returns:
        JSON with job_id, transcription, and summary
    """
    job_id = str(uuid4())

    try:
        # Validate file
        if not file.filename:
            raise HTTPException(status_code=400, detail="No file provided")

        # Get file extension
        file_ext = Path(file.filename).suffix.lower()
        if file_ext not in ['.mp3', '.webm', '.wav', '.m4a', '.ogg']:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported audio format: {file_ext}"
            )

        # Create temporary file
        temp_dir = Path("audios")
        temp_dir.mkdir(exist_ok=True)

        temp_path = temp_dir / f"{job_id}{file_ext}"

        # Save uploaded file
        contents = await file.read()
        with open(temp_path, "wb") as f:
            f.write(contents)

        # Create use case and execute
        transcription_service = get_transcription_service()
        use_case = ProcessAudioUseCase(transcription_service)

        result = use_case.execute(
            audio_path=str(temp_path),
            mode=mode,
            email=email,
            job_id=job_id,
        )

        success = result.get("status") == True or result.get("status") == "success"
        if success and email:
            try:
                send_transcription_email(
                    recipient=email,
                    transcription=result.get("transcription", ""),
                    summary=result.get("summary", ""),
                    mode=mode,
                    job_id=job_id,
                )
            except Exception as e:
                logger.error(f"[EMAIL] No enviado: {e}")

        return JSONResponse(
            status_code=200,
            content={
                "success": success,
                "job_id": result.get("job_id"),
                "transcription": result.get("transcription"),
                "summary": result.get("summary"),
                "mode": result.get("mode"),
                "error": result.get("error"),
                "error_type": result.get("error_type"),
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
                "error_type": "processing_error",
            }
        )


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
    """
    Upload a chunk of an audio file for large file support.

    Args:
        chunk: Binary chunk data
        chunkIndex: Index of this chunk (0-based)
        totalChunks: Total number of chunks
        uploadId: Unique upload session ID
        nombre: Desired filename for the audio
        modo: Processing mode
        email: Optional email for notifications
        extension: File extension

    Returns:
        JSON with upload status
    """
    extension = normalize_extension(extension)
    upload_dir = upload_dir_for(UPLOADS_TEMP_DIR, user, uploadId)
    upload_dir.mkdir(parents=True, exist_ok=True)

    # Save metadata on first chunk (values are single-line to keep the format unambiguous)
    if chunkIndex == 0:
        one_line = lambda v: " ".join((v or "").split())
        (upload_dir / "metadata.txt").write_text(
            f"{extension}\n{safe_audio_stem(nombre)}\n{one_line(modo)}\n{one_line(email)}\n{totalChunks}"
        )

    # Save chunk
    chunk_path = upload_dir / f"chunk_{chunkIndex:06d}"
    content = await chunk.read()
    chunk_path.write_bytes(content)

    return {
        "status": "chunk_received",
        "chunkIndex": chunkIndex,
        "uploadId": uploadId,
        "receivedSize": len(content),
    }


@_api.post("/api/upload-complete")
async def upload_complete(
    background_tasks: BackgroundTasks,
    uploadId: str = Form(...),
    user: dict = Depends(require_user),
):
    """
    Complete a chunked upload by assembling all chunks.

    Args:
        uploadId: Unique upload session ID

    Returns:
        JSON with processing status and job_id
    """
    upload_dir = upload_dir_for(UPLOADS_TEMP_DIR, user, uploadId)

    if not upload_dir.exists():
        raise HTTPException(status_code=404, detail="Upload no encontrado")

    # Read metadata
    metadata_path = upload_dir / "metadata.txt"
    if not metadata_path.exists():
        raise HTTPException(status_code=400, detail="Metadata no encontrada")

    metadata = metadata_path.read_text().strip().split("\n")
    extension = normalize_extension(metadata[0] if len(metadata) > 0 else "webm")
    nombre = metadata[1] if len(metadata) > 1 else uploadId
    modo = metadata[2] if len(metadata) > 2 else "resumen"
    email = metadata[3] if len(metadata) > 3 and metadata[3] else None

    # Find and sort chunk files
    chunk_files = sorted(
        upload_dir.glob("chunk_*"),
        key=lambda p: int(p.stem.split("_")[1])
    )

    if not chunk_files:
        raise HTTPException(status_code=400, detail="No se encontraron chunks")

    # Validate mode
    valid_modes = ["resumen", "tecnico", "refinamiento", "ejecutivo", "bullet",
                   "comparative", "product_manager", "project_manager", "quality_assurance"]
    if modo not in valid_modes:
        raise HTTPException(status_code=400, detail="Modo inválido")

    # Assemble file
    audios_dir = Path("audios")
    audios_dir.mkdir(exist_ok=True)

    safe_name = safe_audio_stem(nombre)
    audio_path = audios_dir / f"{safe_name}.{extension}"

    with audio_path.open("wb") as outfile:
        for chunk_file in chunk_files:
            outfile.write(chunk_file.read_bytes())

    # Cleanup
    shutil.rmtree(upload_dir, ignore_errors=True)

    # Start processing
    job_id = str(uuid4())
    background_tasks.add_task(
        process_audio_job,
        user=user,
        job_id=job_id,
        nombre=safe_name,
        modo=modo,
        email=email,
    )

    return {
        "status": "processing",
        "job_id": job_id,
        "message": "Audio recibido. Procesamiento iniciado.",
    }


@_api.post("/api/upload-cancel")
async def upload_cancel(uploadId: str = Form(...), user: dict = Depends(require_user)):
    """
    Cancel a chunked upload session.

    Args:
        uploadId: Unique upload session ID

    Returns:
        JSON with cancellation status
    """
    upload_dir = upload_dir_for(UPLOADS_TEMP_DIR, user, uploadId)

    if not upload_dir.exists():
        raise HTTPException(status_code=404, detail="Upload no encontrado")

    shutil.rmtree(upload_dir)

    return {
        "status": "cancelled",
        "uploadId": uploadId,
        "message": "Upload cancelado.",
    }


@_api.get("/api/status/{job_id}")
def get_status(job_id: str, user: dict = Depends(require_user)):
    """Get the status of a processing job from the database."""
    db = get_db()
    try:
        repo = TranscriptionRepository(db)
        tr = repo.get_by_job_id_for_user(job_id, get_or_create_user(db, user))
        if not tr:
            return {"job_id": job_id, "status": "processing"}
        return {
            "job_id": tr.job_id,
            "status": tr.status,
            "transcription": tr.transcription_text,
            "summary": tr.summary_output,
            "mode": tr.mode,
            "error": tr.error_message,
        }
    finally:
        db.close()


def process_audio_job(user: dict, job_id: str, nombre: str, modo: str, email: str = None):
    """Process audio job in background and persist result to DB."""
    db = get_db()
    try:
        user_id = get_or_create_user(db, user)
        tr_repo = TranscriptionRepository(db)

        # Register job as pending
        tr_repo.create(
            user_id=user_id,
            job_id=job_id,
            audio_filename=nombre,
            audio_path=None,
            mode=modo,
            email=email,
        )
        db.commit()

        # Find the audio file
        audios_dir = Path("audios")
        audio_path = None
        for ext in ['.webm', '.mp3', '.wav', '.m4a', '.ogg']:
            p = audios_dir / f"{nombre}{ext}"
            if p.exists():
                audio_path = p
                break

        if not audio_path:
            raise Exception(f"Audio file not found: {nombre}")

        transcription_service = get_transcription_service()
        use_case = ProcessAudioUseCase(transcription_service)
        result = use_case.execute(audio_path=str(audio_path), mode=modo, email=email, job_id=job_id)

        logger.debug("[JOB %s] resultado con claves: %s", job_id, sorted(result) if isinstance(result, dict) else type(result).__name__)

        if result.get("status") == "error" or result.get("error"):
            tr_repo.update_status(job_id, "failed", error_message=result.get("error", "Unknown error"))
        else:
            tr_repo.update_status(
                job_id,
                "completed",
                transcription_text=result.get("transcription"),
                summary_output=result.get("summary"),
            )
        db.commit()

        # Enviar email si se proporcionó dirección
        if email and result.get("status") != "error":
            try:
                send_transcription_email(
                    recipient=email,
                    transcription=result.get("transcription", ""),
                    summary=result.get("summary", ""),
                    mode=modo,
                    job_id=job_id,
                )
            except Exception as e:
                logger.warning(f"[JOB {job_id}] Email no enviado: {e}")

        # Eliminar audio original para liberar espacio
        try:
            audio_path.unlink()
            logger.info(f"[JOB {job_id}] Audio eliminado: {audio_path}")
        except Exception as e:
            logger.error(f"[JOB {job_id}] No se pudo eliminar audio: {e}")

    except Exception as e:
        logger.exception(f"[JOB {job_id}] Fallo procesando el audio")
        try:
            tr_repo.update_status(job_id, "failed", error_message=str(e))
            db.commit()
        except Exception:
            logger.exception(f"[JOB {job_id}] No se pudo marcar el job como fallido")
    finally:
        db.close()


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

def _build_system_instruction(transcription: str, summaries: dict) -> str:
    parts = [
        "Eres un asistente experto en análisis de contenido de audio.",
        "Tu función es responder preguntas sobre una transcripción y los resúmenes que se han generado a partir de ella.",
        "",
        "REGLAS ESTRICTAS:",
        "- Responde SIEMPRE basándote exclusivamente en el contenido proporcionado a continuación.",
        "- Si el usuario pregunta por un modo concreto (técnico, ejecutivo, bullet, etc.), trabaja con ese resumen específico.",
        "- Si pregunta por la transcripción, trabaja con el texto original.",
        "- Si la pregunta es ambigua, usa todos los contextos disponibles y aclara de cuál extraes la respuesta.",
        "- No inventes ni añadas información que no esté en el contexto.",
        "- Sé preciso, directo y útil. Evita respuestas vagas o genéricas.",
        "- Responde en el mismo idioma que el usuario.",
        "",
        "═" * 60,
        "CONTENIDO DE REFERENCIA",
        "═" * 60,
    ]

    if transcription:
        parts += ["", "TRANSCRIPCIÓN COMPLETA:", "─" * 40, transcription]

    if summaries:
        parts += ["", "RESÚMENES GENERADOS:", "─" * 40]
        for mode, summary in summaries.items():
            if summary:
                label = label_for(mode)
                parts += [f"\n## {label}:", summary]

    parts += ["", "═" * 60]
    return "\n".join(parts)


@_api.post("/api/chat/stream")
async def chat_stream(payload: ChatStreamIn):
    """Stream a chat response from Gemini given transcription context."""
    message = payload.message or ""
    transcription = payload.transcription or ""
    summaries = payload.summaries or {}
    history = payload.history or []

    if not message:
        raise HTTPException(status_code=400, detail="message is required")

    system_instruction = _build_system_instruction(transcription, summaries)

    # Build conversation history (exclude current message, it's in `message`)
    contents = []
    for h in history[:-1]:
        role = "model" if h["role"] == "assistant" else "user"
        contents.append({"role": role, "parts": [{"text": h["content"]}]})
    contents.append({"role": "user", "parts": [{"text": message}]})

    url = gemini_url(GEMINI_MODEL, "streamGenerateContent", sse=True)
    body = {
        "systemInstruction": {"parts": [{"text": system_instruction}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 4096},
    }

    async def generate():
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                async with client.stream("POST", url, headers=gemini_headers(GEMINI_API_KEY), json=body) as resp:
                    if resp.status_code != 200:
                        yield f"[Error Gemini: {resp.status_code}]"
                        return
                    async for line in resp.aiter_lines():
                        if not line.startswith("data: "):
                            continue
                        data_str = line[6:]
                        if data_str == "[DONE]":
                            break
                        try:
                            data = json.loads(data_str)
                            text = (
                                data.get("candidates", [{}])[0]
                                .get("content", {})
                                .get("parts", [{}])[0]
                                .get("text", "")
                            )
                            if text:
                                yield text
                        except (ValueError, KeyError, IndexError, AttributeError):
                            logger.debug("Línea SSE de Gemini no interpretable")
        except Exception:
            # str(e) puede incluir la URL con la clave de API: no se expone al cliente.
            logger.exception("Fallo en el streaming del chat")
            yield "\n[Error: no se pudo completar la respuesta]"

    return StreamingResponse(
        generate(),
        media_type="text/plain",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
    )


app.include_router(_api)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8002)
