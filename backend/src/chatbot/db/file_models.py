"""上传附件与生成产物的 ORM 表（独立于会话表的 Base）。

独立 Base 是为了保持旧库兼容测试的承诺：只构造会话仓库时不会多建表；
文件仓库初始化时才创建 files 表，旧 chat.db 的 sessions/messages 原样保留。
"""

from __future__ import annotations

from sqlalchemy import Index, Integer, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class FileBase(DeclarativeBase):
    """文件相关表的元数据基类。"""


class StoredFile(FileBase):
    """文件元数据：上传附件或服务端生成的产物。"""

    __tablename__ = "files"
    __table_args__ = (Index("idx_files_message", "message_id"),)

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)  # upload / artifact
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    stored_name: Mapped[str] = mapped_column(Text, nullable=False)
    mime_type: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    text_content: Mapped[str | None] = mapped_column(Text, nullable=True)
    message_id: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    created_at: Mapped[str] = mapped_column(Text, nullable=False)
