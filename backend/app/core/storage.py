"""File storage abstraction. Local disk now; an S3-compatible backend plugs in later.

Files are addressed only by random server-generated keys that are never exposed to
clients; every download goes through an authorised API endpoint.
"""

import uuid
from pathlib import Path
from typing import Protocol

from app.core.config import get_settings
from app.core.errors import AppError

ALLOWED = {
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "application/pdf": (b"%PDF-",),
}


class Storage(Protocol):
    def put(self, data: bytes) -> str: ...
    def get(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...


class LocalStorage:
    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        uuid.UUID(key)  # keys are uuids only: no path traversal possible
        return self.root / key[:2] / key

    def put(self, data: bytes) -> str:
        key = str(uuid.uuid4())
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return key

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


_storage: Storage | None = None


def get_storage() -> Storage:
    global _storage
    if _storage is None:
        _storage = LocalStorage(get_settings().storage_dir)
    return _storage


def validate_upload(data: bytes, declared_type: str | None, allowed: set[str]) -> str:
    """Returns the verified content type. The content, not the client's claim, decides."""
    if not data:
        raise AppError(422, "empty_file", "The file is empty")
    if len(data) > get_settings().max_upload_bytes:
        raise AppError(413, "file_too_large", "The file is larger than the allowed size")
    for ctype, magics in ALLOWED.items():
        if any(data.startswith(m) for m in magics):
            if ctype not in allowed:
                raise AppError(415, "unsupported_file_type", "This file type is not allowed here")
            return ctype
    raise AppError(415, "unsupported_file_type", "Only JPEG, PNG or PDF files are accepted")
