"""单账号登录门禁的持久化模型（独立 Base，不改动旧会话/项目表）。

- auth_account：整个实例只允许一行（id = 1），由 ``CHECK (id = 1)`` 约束；
- auth_sessions：浏览器登录会话，只保存随机令牌的 SHA-256，不保存明文令牌。

表由 AuthRepository 初始化时自动创建；已有 chat.db 不需要手工迁移。
"""

from __future__ import annotations

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class AuthBase(DeclarativeBase):
    """登录门禁专属元数据；与聊天、项目和文件表分开，互不影响。"""


class AuthAccount(AuthBase):
    """唯一本地账号；密码只保存 scrypt 哈希。"""

    __tablename__ = "auth_account"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_auth_account_singleton"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[str] = mapped_column(Text, nullable=False)
    password_changed_at: Mapped[str] = mapped_column(Text, nullable=False)
    # 凭证版本：改密/重置时 +1；会话绑定创建时的版本，用于消除并发登录/改密的撤销竞态。
    credential_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class AuthSession(AuthBase):
    """一次浏览器登录；token_hash 为主键，退出/改密时直接删除。"""

    __tablename__ = "auth_sessions"
    __table_args__ = (
        Index("idx_auth_sessions_account", "account_id"),
        Index("idx_auth_sessions_expires", "expires_at"),
    )

    token_hash: Mapped[str] = mapped_column(Text, primary_key=True)
    account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("auth_account.id", ondelete="CASCADE"),
        nullable=False,
    )
    csrf_token: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(Text, nullable=False)
    last_seen_at: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[str] = mapped_column(Text, nullable=False)
    credential_version: Mapped[int] = mapped_column(Integer, nullable=False)
