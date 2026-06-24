import os
import hashlib
from pathlib import Path
from typing import Optional, BinaryIO
import aiofiles
from app.config import get_settings

settings = get_settings()

# Ensure upload directory exists
UPLOAD_DIR = Path(settings.UPLOAD_DIR)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


class FileStorage:
    """Handles file uploads, storage, and retrieval."""

    @staticmethod
    def compute_hash(content: bytes) -> str:
        """Compute SHA-256 hash of file content for deduplication."""
        return hashlib.sha256(content).hexdigest()

    @staticmethod
    async def save_file(filename: str, content: bytes) -> str:
        """Save file to storage and return the storage path."""
        file_hash = FileStorage.compute_hash(content)
        # Store with hash prefix to avoid collisions
        ext = Path(filename).suffix
        storage_name = f"{file_hash}{ext}"
        storage_path = UPLOAD_DIR / storage_name

        async with aiofiles.open(storage_path, "wb") as f:
            await f.write(content)

        return str(storage_path)

    @staticmethod
    async def read_file(storage_path: str) -> bytes:
        """Read file from storage."""
        async with aiofiles.open(storage_path, "rb") as f:
            return await f.read()

    @staticmethod
    def delete_file(storage_path: str) -> bool:
        """Delete file from storage."""
        try:
            Path(storage_path).unlink(missing_ok=True)
            return True
        except Exception:
            return False

    @staticmethod
    def get_file_type(filename: str) -> str:
        """Determine file type from extension."""
        ext = Path(filename).suffix.lower()
        type_map = {
            ".pdf": "pdf",
            ".md": "markdown",
            ".markdown": "markdown",
            ".txt": "text",
            ".text": "text",
            ".py": "code",
            ".js": "code",
            ".ts": "code",
            ".java": "code",
            ".go": "code",
            ".rs": "code",
            ".cpp": "code",
            ".c": "code",
            ".h": "code",
            ".rb": "code",
            ".php": "code",
            ".swift": "code",
            ".kt": "code",
            ".scala": "code",
            ".r": "code",
            ".sql": "code",
            ".sh": "code",
            ".bash": "code",
            ".zsh": "code",
            ".ps1": "code",
            ".json": "code",
            ".yaml": "code",
            ".yml": "code",
            ".xml": "code",
            ".html": "code",
            ".css": "code",
            ".scss": "code",
            ".less": "code",
            ".docx": "docx",
            ".doc": "docx",
        }
        return type_map.get(ext, "other")
