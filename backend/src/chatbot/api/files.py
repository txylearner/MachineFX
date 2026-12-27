'''文件接口：上传附件与下载生成产物。'''

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import FileResponse

from ..core.exceptions import InvalidUploadError, MissingFileError
from ..models.schemas import FileInfo
from ..services.file_service import UPLOAD_MIME, FileService
from .deps import get_file_service

router = APIRouter(tags=["文件"])


@router.post("/files", response_model=FileInfo, summary="上传附件（txt/md/docx）")
async def upload_file(
    file: UploadFile = File(...),
    service: FileService = Depends(get_file_service),
) -> FileInfo:
    filename = file.filename or "upload.txt"
    if Path(filename).suffix.lower() not in UPLOAD_MIME:
        raise InvalidUploadError("只支持上传 .txt、.md、.docx 文件")
    data = await file.read(service.max_upload_bytes + 1)
    meta = service.save_upload(filename, data)
    return FileInfo(**meta)


@router.get("/files/{file_id}/download", summary="下载附件或生成产物")
def download_file(
    file_id: str,
    service: FileService = Depends(get_file_service),
) -> FileResponse:
    record = service.get(file_id)
    if record is None:
        raise MissingFileError("文件不存在")
    path = service.path_for(record)
    if not path.is_file():
        raise MissingFileError("文件不存在")
    return FileResponse(path, media_type=record["mime_type"], filename=record["filename"])
