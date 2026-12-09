"""Validation of client-supplied values used to build upload paths."""

import hashlib
import re
from pathlib import Path

from fastapi import HTTPException

ALLOWED_AUDIO_EXTENSIONS = ("mp3", "webm", "wav", "m4a", "ogg")
_UPLOAD_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
_UNSAFE_NAME_CHARS = re.compile(r"[^\w\- .]", re.UNICODE)


def validate_upload_id(upload_id: str) -> str:
    if not _UPLOAD_ID_RE.fullmatch(upload_id or ""):
        raise HTTPException(status_code=400, detail="uploadId inválido")
    return upload_id


def normalize_extension(extension: str) -> str:
    ext = (extension or "").strip().lstrip(".").lower()
    if ext not in ALLOWED_AUDIO_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Extensión de audio no soportada")
    return ext


def safe_audio_stem(nombre: str) -> str:
    """Return a file name stem that cannot contain path components or control characters."""
    name = re.split(r"[\\/]", nombre or "")[-1].lower()
    if "." in name:
        name = name.rsplit(".", 1)[0]
    name = _UNSAFE_NAME_CHARS.sub("_", name).strip(" .")
    return name or "audio"


def upload_dir_for(base_dir, user: dict, upload_id: str) -> Path:
    """Directory of an upload, namespaced per user so uploads cannot be shared or hijacked."""
    owner = user.get("email") or str(user.get("sub", ""))
    owner_key = hashlib.sha256(owner.encode()).hexdigest()[:16]
    return Path(base_dir) / owner_key / validate_upload_id(upload_id)
