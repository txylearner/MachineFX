"""文件服务：上传校验、文本提取、落盘、下载元数据与附件上下文。"""

from __future__ import annotations

import io
import os
import re
import uuid
import zipfile
from pathlib import Path
from typing import Any

from ..core.config import Settings
from ..core.context import format_attachments
from ..core.exceptions import InvalidUploadError
from ..repositories.file_repository import SQLiteFileRepository, public_file

UPLOAD_MIME = {
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
ARTIFACT_MIME = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".pdf": "application/pdf",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def safe_filename(name: str, default: str) -> str:
    """只保留文件名本身，去掉路径、控制字符并限制长度。"""
    raw = re.split(r"[\\/]", str(name or ""))[-1]
    raw = re.sub(r"[\x00-\x1f\x7f]", "", raw).strip()
    if not raw:
        raw = default
    path = Path(raw)
    stem = (path.stem[:80].strip(" .") or Path(default).stem)[:80]
    suffix = path.suffix[:12]
    return f"{stem}{suffix}"


class FileService:
    def __init__(self, repository: SQLiteFileRepository, settings: Settings) -> None:
        self._repository = repository
        self._settings = settings
        self._root = Path(settings.files_dir).expanduser()

    @property
    def max_upload_bytes(self) -> int:
        return self._settings.upload_max_bytes

    def _write(self, stored_name: str, data: bytes) -> Path:
        self._root.mkdir(parents=True, exist_ok=True)
        path = self._root / stored_name
        path.write_bytes(data)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return path

    def public_meta(self, record: dict[str, Any]) -> dict[str, Any]:
        return public_file(
            file_id=record["id"],
            kind=record["kind"],
            filename=record["filename"],
            mime_type=record["mime_type"],
            size_bytes=record["size_bytes"],
            created_at=record["created_at"],
        )

    @staticmethod
    def _zip_size(data: bytes) -> int:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                return sum(info.file_size for info in archive.infolist())
        except zipfile.BadZipFile as exc:
            raise InvalidUploadError("不是有效的 docx 文件") from exc

    def _extract_text(self, extension: str, data: bytes) -> str:
        if extension in {".txt", ".md"}:
            for encoding in ("utf-8-sig", "gb18030"):
                try:
                    return data.decode(encoding)
                except UnicodeDecodeError:
                    continue
            return data.decode("utf-8", errors="replace")
        if extension == ".docx":
            if self._zip_size(data) > 50 * 1024 * 1024:
                raise InvalidUploadError("docx 解压后内容过大")
            from docx import Document as DocxDocument

            try:
                document = DocxDocument(io.BytesIO(data))
            except Exception as exc:  # noqa: BLE001 - 第三方解析异常统一转 400
                raise InvalidUploadError("docx 文件解析失败") from exc
            parts = [
                paragraph.text.strip()
                for paragraph in document.paragraphs
                if paragraph.text.strip()
            ]
            for table in document.tables:
                for row in table.rows:
                    cells = [cell.text.strip() for cell in row.cells]
                    if any(cells):
                        parts.append(" | ".join(cells))
            return "\n".join(parts)
        raise InvalidUploadError("只支持上传 .txt、.md、.docx 文件")

    def save_upload(self, filename: str, data: bytes) -> dict[str, Any]:
        clean_name = safe_filename(filename, "upload.txt")
        extension = Path(clean_name).suffix.lower()
        if extension not in UPLOAD_MIME:
            raise InvalidUploadError("只支持上传 .txt、.md、.docx 文件")
        if not data:
            raise InvalidUploadError("上传文件为空")
        if len(data) > self._settings.upload_max_bytes:
            raise InvalidUploadError(
                f"文件过大，最大允许 {self._settings.upload_max_bytes // (1024 * 1024)} MB"
            )
        text = self._extract_text(extension, data)
        limit = self._settings.upload_max_chars
        text = text[:limit]
        file_id = uuid.uuid4().hex
        stored_name = f"{file_id}{extension}"
        path = self._write(stored_name, data)
        try:
            record = self._repository.create(
                file_id=file_id,
                kind="upload",
                filename=clean_name,
                stored_name=stored_name,
                mime_type=UPLOAD_MIME[extension],
                size_bytes=len(data),
                text_content=text,
            )
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return self.public_meta(record)

    def save_artifact(self, filename: str, mime_type: str, data: bytes) -> dict[str, Any]:
        clean_name = safe_filename(filename, "output.docx")
        extension = Path(clean_name).suffix.lower()
        if extension not in ARTIFACT_MIME:
            raise ValueError("不支持的产物类型")
        file_id = uuid.uuid4().hex
        stored_name = f"{file_id}{extension}"
        path = self._write(stored_name, data)
        try:
            record = self._repository.create(
                file_id=file_id,
                kind="artifact",
                filename=clean_name,
                stored_name=stored_name,
                mime_type=mime_type,
                size_bytes=len(data),
                text_content=None,
            )
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return self.public_meta(record)

    def attachment_context(self, file_ids: list[str] | None) -> tuple[str, list[str]]:
        """校验上传附件并返回（模型上下文, 去重后的文件 ID 列表）。"""
        ids = list(
            dict.fromkeys(
                str(file_id).strip()
                for file_id in (file_ids or [])
                if str(file_id).strip()
            )
        )
        if not ids:
            return "", []
        if len(ids) > self._settings.max_attachments:
            raise InvalidUploadError(f"最多支持 {self._settings.max_attachments} 个附件")
        items: list[tuple[str, str]] = []
        for file_id in ids:
            record = self._repository.get(file_id)
            if record is None or record["kind"] != "upload":
                raise InvalidUploadError("附件不存在或已失效")
            items.append((record["filename"], record["text_content"] or ""))
        return format_attachments(items), ids

    def get(self, file_id: str) -> dict[str, Any] | None:
        return self._repository.get(file_id)

    def path_for(self, record: dict[str, Any]) -> Path:
        return self._root / record["stored_name"]

    def link(self, file_ids: list[str], message_id: int) -> None:
        self._repository.link(file_ids, message_id)

    def get_public(self, file_id: str) -> dict[str, Any] | None:
        record = self._repository.get(file_id)
        return self.public_meta(record) if record is not None else None
