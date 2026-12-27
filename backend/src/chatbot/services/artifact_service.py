"""Agent 文件工具执行器：把 tool_call 参数交给生成器并落盘保存。"""

from __future__ import annotations

import re
from typing import Any

from .document_tools import build_docx, build_pdf, build_pptx, build_xlsx
from .file_service import ARTIFACT_MIME, FileService

DEFAULT_NAMES = {
    ".docx": "文档",
    ".pptx": "演示文稿",
    ".pdf": "文档",
    ".xlsx": "表格",
}


def artifact_filename(title: Any, extension: str) -> str:
    text = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]', "", str(title or "")).strip()
    text = re.sub(r"\s+", " ", text).strip(" .")[:80]
    if not text:
        text = DEFAULT_NAMES[extension]
    if text.lower().endswith(extension):
        text = text[: -len(extension)].rstrip(" .") or DEFAULT_NAMES[extension]
    return f"{text}{extension}"


class ArtifactService:
    def __init__(self, files: FileService) -> None:
        self._files = files

    def create_from_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        title = args.get("title") or ""
        if name == "create_docx":
            data = build_docx(title, args.get("sections"))
            extension = ".docx"
        elif name == "create_pptx":
            data = build_pptx(title, args.get("slides"))
            extension = ".pptx"
        elif name == "create_pdf":
            data = build_pdf(title, args.get("sections"))
            extension = ".pdf"
        elif name == "create_xlsx":
            data = build_xlsx(title, args.get("sheets"))
            extension = ".xlsx"
        else:
            raise ValueError(f"未知文件工具：{name}")
        filename = artifact_filename(title, extension)
        return self._files.save_artifact(filename, ARTIFACT_MIME[extension], data)
