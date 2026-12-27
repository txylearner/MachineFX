"""把上传附件的文本合并进模型上下文的小工具。"""

from __future__ import annotations

from collections.abc import Iterable


def format_attachments(items: Iterable[tuple[str, str]]) -> str:
    """把 (文件名, 文本) 格式化成模型可读的上下文块。"""
    blocks: list[str] = []
    for name, text in items:
        text = (text or "").strip()
        if text:
            blocks.append(f"\n\n[附件：{name}]\n{text}")
    return "".join(blocks)
