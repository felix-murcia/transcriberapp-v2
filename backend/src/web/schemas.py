"""Request bodies of the HTTP API (validated by FastAPI, documented in OpenAPI)."""
from typing import Any, Dict, List, Optional

from pydantic import BaseModel


class ProcessTextIn(BaseModel):
    text: Optional[str] = ""
    mode: Optional[str] = "resumen"
    filename: Optional[str] = "text_input"
    email: Optional[str] = None
    job_id: Optional[str] = None


class ParseTranscriptIn(BaseModel):
    filename: str = ""
    content: str = ""


class SaveTranscriptionIn(BaseModel):
    audio_filename: Optional[str] = "unknown"
    mode: Optional[str] = "resumen"
    transcription_text: Optional[str] = None
    summary_output: Optional[str] = ""
    email: Optional[str] = None
    job_id: Optional[str] = None
    audio_path: Optional[str] = None


class RenameTranscriptionIn(BaseModel):
    audio_filename: Optional[str] = ""


class ConversationMessageIn(BaseModel):
    job_id: str
    role: str
    content: str


class ChatStreamIn(BaseModel):
    job_id: str
    message: Optional[str] = ""
    include_transcription: bool = False
    history: Optional[List[Dict[str, Any]]] = None
