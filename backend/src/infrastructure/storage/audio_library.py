"""Local directory holding the uploaded audios until they are processed."""
from pathlib import Path
from typing import Optional

from backend.src.domain.ports import AudioLibraryPort

SUPPORTED_EXTENSIONS = (".webm", ".mp3", ".wav", ".m4a", ".ogg")


class LocalAudioLibrary(AudioLibraryPort):
    def __init__(self, base_dir="audios"):
        self.base_dir = Path(base_dir)

    def find(self, name: str) -> Optional[str]:
        for ext in SUPPORTED_EXTENSIONS:
            candidate = self.base_dir / f"{name}{ext}"
            if candidate.exists():
                return str(candidate)
        return None

    def delete(self, path: str) -> None:
        Path(path).unlink()

    def save(self, name: str, extension: str, data: bytes) -> str:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        path = self.base_dir / f"{name}{extension}"
        path.write_bytes(data)
        return str(path)
