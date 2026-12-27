"""文件元数据仓库：SQLite 的 files 表（与会话仓库共用同一个数据库文件）。"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session as OrmSession

from ..core.clock import utc_now_iso
from ..core.exceptions import StorageError
from ..db.engine import create_session_factory, get_engine, session_scope
from ..db.file_models import FileBase, StoredFile


def public_file(
    *, file_id: str, kind: str, filename: str, mime_type: str, size_bytes: int, created_at: str
) -> dict[str, Any]:
    """给 API/前端用的文件元数据：不暴露磁盘路径与提取出的正文。"""
    return {
        "id": file_id,
        "kind": kind,
        "name": filename,
        "mime_type": mime_type,
        "size": size_bytes,
        "download_url": f"/api/files/{file_id}/download",
        "created_at": created_at,
    }


def _record_to_dict(record: StoredFile) -> dict[str, Any]:
    return {
        "id": record.id,
        "kind": record.kind,
        "filename": record.filename,
        "stored_name": record.stored_name,
        "mime_type": record.mime_type,
        "size_bytes": record.size_bytes,
        "text_content": record.text_content,
        "message_id": record.message_id,
        "created_at": record.created_at,
    }


class SQLiteFileRepository:
    """文件元数据的读写；建表只发生在该仓库初始化时。"""

    def __init__(self, db_path: str = "chat.db") -> None:
        self._db_path = str(db_path)
        engine = get_engine(self._db_path)
        FileBase.metadata.create_all(engine)
        self._session_factory = create_session_factory(engine)

    @contextmanager
    def _scope(self) -> Iterator[OrmSession]:
        try:
            with session_scope(self._session_factory) as session:
                yield session
        except SQLAlchemyError as exc:
            raise StorageError(f"文件数据库操作失败：{type(exc).__name__}") from exc

    def create(
        self,
        *,
        file_id: str,
        kind: str,
        filename: str,
        stored_name: str,
        mime_type: str,
        size_bytes: int,
        text_content: str | None = None,
        message_id: int | None = None,
        created_at: str | None = None,
    ) -> dict[str, Any]:
        now = created_at or utc_now_iso()
        with self._scope() as session:
            session.add(
                StoredFile(
                    id=file_id,
                    kind=kind,
                    filename=filename,
                    stored_name=stored_name,
                    mime_type=mime_type,
                    size_bytes=size_bytes,
                    text_content=text_content,
                    message_id=message_id,
                    created_at=now,
                )
            )
        return {
            "id": file_id,
            "kind": kind,
            "filename": filename,
            "stored_name": stored_name,
            "mime_type": mime_type,
            "size_bytes": size_bytes,
            "text_content": text_content,
            "message_id": message_id,
            "created_at": now,
        }

    def get(self, file_id: str) -> dict[str, Any] | None:
        with self._scope() as session:
            record = session.get(StoredFile, file_id)
            return _record_to_dict(record) if record is not None else None

    def link(self, file_ids: Iterable[str], message_id: int) -> None:
        ids = list(dict.fromkeys(file_id for file_id in file_ids if file_id))
        if not ids:
            return
        with self._scope() as session:
            session.execute(
                update(StoredFile)
                .where(StoredFile.id.in_(ids))
                .values(message_id=message_id)
            )

    def public_meta(self, file_id: str) -> dict[str, Any] | None:
        record = self.get(file_id)
        if record is None:
            return None
        return public_file(
            file_id=record["id"],
            kind=record["kind"],
            filename=record["filename"],
            mime_type=record["mime_type"],
            size_bytes=record["size_bytes"],
            created_at=record["created_at"],
        )
