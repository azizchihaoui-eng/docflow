"""Uploaded files on disk, optionally backed by Postgres.

Free hosting (e.g. Render) wipes the container's disk on every restart or redeploy.
With STORE_FILES_IN_DB=true every upload is also saved in the stored_files table, and
ensure_file() writes it back to disk before anything reads it. Locally (Docker volume)
the setting stays off and nothing changes.
"""

import os

from sqlalchemy.orm import Session

from .config import settings
from .db import SessionLocal
from .models import StoredFile


def save_file(db: Session, path: str, content: bytes) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as f:
        f.write(content)
    if settings.store_files_in_db:
        db.merge(StoredFile(path=path, data=content))
        db.commit()


def ensure_file(path: str) -> str:
    """Return the path, restoring the file from Postgres first if the disk lost it."""
    if os.path.exists(path) or not settings.store_files_in_db:
        return path
    with SessionLocal() as db:
        row = db.get(StoredFile, path)
        if row is None:
            return path  # caller fails with the normal "file not found" error
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "wb") as f:
            f.write(row.data)
    return path


def delete_file(db: Session, path: str) -> None:
    if os.path.exists(path):
        os.remove(path)
    row = db.get(StoredFile, path)
    if row is not None:
        db.delete(row)
        db.commit()
