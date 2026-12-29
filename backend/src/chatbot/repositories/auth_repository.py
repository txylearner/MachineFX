"""单账号与登录会话仓库：与聊天共用同一个 SQLite 文件，但使用独立表。"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from sqlalchemy import delete, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session as OrmSession

from ..core.exceptions import StorageError
from ..db.auth_models import AuthAccount, AuthBase, AuthSession
from ..db.engine import create_session_factory, get_engine, session_scope


@dataclass(frozen=True)
class AccountRecord:
    """对外只暴露查询所需的字段；password_hash 不会被日志或响应输出。"""

    id: int
    username: str
    password_hash: str
    created_at: str
    updated_at: str
    password_changed_at: str
    credential_version: int


@dataclass(frozen=True)
class SessionRecord:
    token_hash: str
    account_id: int
    csrf_token: str
    created_at: str
    last_seen_at: str
    expires_at: str
    credential_version: int


class SQLiteAuthRepository:
    """唯一账号与登录会话的读写；建表只发生在该仓库初始化时。"""

    def __init__(self, db_path: str = "chat.db") -> None:
        self._db_path = str(db_path)
        engine = get_engine(self._db_path)
        AuthBase.metadata.create_all(engine)
        self._session_factory = create_session_factory(engine)

    @contextmanager
    def _scope(self) -> Iterator[OrmSession]:
        try:
            with session_scope(self._session_factory) as session:
                yield session
        except SQLAlchemyError as exc:
            raise StorageError(f"登录数据读写失败：{type(exc).__name__}") from exc

    @staticmethod
    def _account(record: AuthAccount) -> AccountRecord:
        return AccountRecord(
            id=record.id,
            username=record.username,
            password_hash=record.password_hash,
            created_at=record.created_at,
            updated_at=record.updated_at,
            password_changed_at=record.password_changed_at,
            credential_version=record.credential_version,
        )

    @staticmethod
    def _session(record: AuthSession) -> SessionRecord:
        return SessionRecord(
            token_hash=record.token_hash,
            account_id=record.account_id,
            csrf_token=record.csrf_token,
            created_at=record.created_at,
            last_seen_at=record.last_seen_at,
            expires_at=record.expires_at,
            credential_version=record.credential_version,
        )

    def get_account(self) -> AccountRecord | None:
        with self._scope() as session:
            record = session.get(AuthAccount, 1)
            return self._account(record) if record is not None else None

    def create_account(self, *, username: str, password_hash: str, now_iso: str) -> None:
        """创建唯一账号（id 固定为 1，凭证版本从 1 开始）。"""
        with self._scope() as session:
            session.add(
                AuthAccount(
                    id=1,
                    username=username,
                    password_hash=password_hash,
                    created_at=now_iso,
                    updated_at=now_iso,
                    password_changed_at=now_iso,
                    credential_version=1,
                )
            )

    def update_password(
        self,
        *,
        password_hash: str,
        now_iso: str,
        expected_version: int | None = None,
    ) -> bool:
        """同一事务中更新密码哈希、递增凭证版本并删除全部会话。

        expected_version 非空时用于乐观并发控制（改密时传入读取到的版本）；
        CLI 管理员重置不传，强制更新。返回 False 表示账号不存在或版本已变化。
        """
        with self._scope() as session:
            record = session.get(AuthAccount, 1)
            if record is None:
                return False
            if (
                expected_version is not None
                and record.credential_version != expected_version
            ):
                return False
            record.password_hash = password_hash
            record.updated_at = now_iso
            record.password_changed_at = now_iso
            record.credential_version = record.credential_version + 1
            session.execute(delete(AuthSession))
            return True

    def create_session_if_version(
        self,
        *,
        token_hash: str,
        account_id: int,
        credential_version: int,
        csrf_token: str,
        created_at: str,
        last_seen_at: str,
        expires_at: str,
    ) -> bool:
        """仅当账号当前凭证版本与登录校验时一致，才在同一事务写入会话。

        若校验密码后、建会话前密码被改/被重置，版本已递增，返回 False（登录作废）。
        """
        with self._scope() as session:
            account = session.get(AuthAccount, account_id)
            if account is None or account.credential_version != credential_version:
                return False
            session.add(
                AuthSession(
                    token_hash=token_hash,
                    account_id=account_id,
                    csrf_token=csrf_token,
                    created_at=created_at,
                    last_seen_at=last_seen_at,
                    expires_at=expires_at,
                    credential_version=credential_version,
                )
            )
            return True

    def get_session(self, token_hash: str) -> SessionRecord | None:
        with self._scope() as session:
            record = session.get(AuthSession, token_hash)
            return self._session(record) if record is not None else None

    def touch_session(self, token_hash: str, last_seen_at: str) -> None:
        with self._scope() as session:
            session.execute(
                update(AuthSession)
                .where(AuthSession.token_hash == token_hash)
                .values(last_seen_at=last_seen_at)
            )

    def delete_session(self, token_hash: str) -> bool:
        with self._scope() as session:
            result = session.execute(
                delete(AuthSession).where(AuthSession.token_hash == token_hash)
            )
            return bool(result.rowcount)

    def delete_all_sessions(self) -> int:
        with self._scope() as session:
            result = session.execute(delete(AuthSession))
            return int(result.rowcount or 0)

    def delete_expired_sessions(self, now_iso: str) -> int:
        with self._scope() as session:
            result = session.execute(
                delete(AuthSession).where(AuthSession.expires_at <= now_iso)
            )
            return int(result.rowcount or 0)
