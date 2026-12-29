"""单账号登录门禁：密码哈希、登录会话与登录限流。

安全约定：
- 整个实例只允许一个本地账号；不提供注册或账号管理 API，账号由服务器 CLI 创建/重置；
- 密码使用标准库 scrypt 哈希（随机盐、参数写入哈希串），数据库不保存明文；
- 登录态使用服务端会话：Cookie 只放随机令牌，数据库只存 SHA-256；
- 退出、改密、重置密码都会撤销会话，密码修改/重置后必须重新登录。
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import math
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from ..core.config import Settings
from ..core.exceptions import (
    InvalidPasswordError,
    PasswordPolicyError,
    ServiceUnavailableError,
)
from ..repositories.auth_repository import SQLiteAuthRepository

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128
MAX_USERNAME_LENGTH = 32
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,32}$")
SESSION_COOKIE_NAME = "mfx_session"
CSRF_HEADER_NAME = "X-CSRF-Token"

_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
_SCRYPT_MAX_N = 262144
_SESSION_TOUCH_SECONDS = 60
# 单进程同时最多做 2 次 scrypt（约 128 MiB）；防止并发登录洪水把 2GB 服务器内存打满。
_SCRYPT_SLOTS = threading.BoundedSemaphore(2)
_HASH_RE = re.compile(
    r"^scrypt\$n=(\d+),r=(\d+),p=(\d+)\$([A-Za-z0-9_-]+)\$([A-Za-z0-9_-]+)$"
)


class AccountSetupError(Exception):
    """CLI 账号初始化/重置失败；消息可以直接展示给运维。"""


@dataclass(frozen=True)
class AuthContext:
    """一次已通过校验的登录态；csrf_token 只用于请求头比对。"""

    username: str
    csrf_token: str
    token_hash: str


@dataclass(frozen=True)
class LoginResult:
    """登录成功后的内部结果；token 只写入 HttpOnly Cookie，不进响应 JSON。"""

    username: str
    token: str
    csrf_token: str
    max_age_seconds: int


def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _scrypt_digest(
    password: str, salt: bytes, *, n: int, r: int, p: int, dklen: int
) -> bytes:
    memory = 128 * n * r
    maxmem = max(256 * 1024 * 1024, memory * 2)
    with _SCRYPT_SLOTS:
        return hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=dklen,
            maxmem=maxmem,
        )


def hash_password(password: str, *, n: int) -> str:
    """生成带随机盐和参数的 scrypt 哈希串，例如 scrypt$n=65536,r=8,p=1$...。"""
    if n < 1024 or n > _SCRYPT_MAX_N or (n & (n - 1)):
        raise ValueError("scrypt 参数 n 必须是 1024–262144 之间的 2 的幂")
    salt = secrets.token_bytes(16)
    digest = _scrypt_digest(
        password, salt, n=n, r=_SCRYPT_R, p=_SCRYPT_P, dklen=_SCRYPT_DKLEN
    )
    return f"scrypt$n={n},r={_SCRYPT_R},p={_SCRYPT_P}${_b64e(salt)}${_b64e(digest)}"


def verify_password(password: str, encoded: str) -> bool:
    """校验密码；任何格式错误都按“不匹配”处理，不向调用方泄露细节。"""
    match = _HASH_RE.fullmatch(encoded or "")
    if match is None:
        return False
    try:
        n, r, p = (int(match.group(index)) for index in (1, 2, 3))
        if (
            n < 1024
            or n > _SCRYPT_MAX_N
            or (n & (n - 1))
            or r != _SCRYPT_R
            or p != _SCRYPT_P
        ):
            return False
        salt = _b64d(match.group(4))
        expected = _b64d(match.group(5))
        if len(salt) < 8 or len(expected) != _SCRYPT_DKLEN:
            return False
        actual = _scrypt_digest(password, salt, n=n, r=r, p=p, dklen=len(expected))
    except (ValueError, TypeError, binascii.Error):
        return False
    return hmac.compare_digest(actual, expected)


def validate_username(raw: str) -> str:
    username = (raw or "").strip()
    if not USERNAME_RE.fullmatch(username):
        raise AccountSetupError("登录名需为 1–32 位字母、数字或 . _ -，且不能包含空格")
    return username


def validate_password(password: str, *, username: str = "") -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise PasswordPolicyError(f"密码至少需要 {MIN_PASSWORD_LENGTH} 位")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise PasswordPolicyError(f"密码不能超过 {MAX_PASSWORD_LENGTH} 位")
    if password != password.strip():
        raise PasswordPolicyError("密码首尾不能包含空白字符")
    if username and password.casefold() == username.casefold():
        raise PasswordPolicyError("密码不能与登录名相同")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse_iso(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class LoginThrottle:
    """按来源 IP 记录登录/改密失败次数（单进程内存实现，重启后清零）。

    每个“尝试”在开始验证前就以原子 `begin()` 预占额度，成功才 `reset()`；
    失败或并发中的请求都计入额度，因此无法用并发请求绕过窗口上限。
    为防大量伪造 IP 造成内存增长，最多保留 `max_keys` 个活跃键；满时先清理过期键，
    再淘汰最早插入的键（被淘汰的键会重新获得尝试额度）。
    """

    def __init__(
        self,
        max_attempts: int,
        window_seconds: int,
        *,
        clock: Callable[[], float] = time.monotonic,
        max_keys: int = 4096,
    ) -> None:
        self._max = max(1, int(max_attempts))
        self._window = max(1.0, float(window_seconds))
        self._clock = clock
        self._max_keys = max(1, int(max_keys))
        self._lock = threading.Lock()
        self._failures: dict[str, deque[float]] = {}

    def _prune_locked(self, key: str, now: float) -> deque[float]:
        attempts = self._failures.get(key)
        if not attempts:
            return deque()
        cutoff = now - self._window
        while attempts and attempts[0] <= cutoff:
            attempts.popleft()
        if not attempts:
            self._failures.pop(key, None)
        return attempts

    def _make_room_locked(self, now: float, incoming_key: str) -> None:
        if incoming_key in self._failures:
            return
        if len(self._failures) < self._max_keys:
            return
        for stale in list(self._failures):
            self._prune_locked(stale, now)
        while len(self._failures) >= self._max_keys:
            oldest = next(iter(self._failures))
            self._failures.pop(oldest, None)

    def _wait_locked(self, attempts: deque[float], now: float) -> int:
        if len(attempts) < self._max:
            return 0
        return max(1, math.ceil(self._window - (now - attempts[0])))

    def retry_after(self, key: str) -> int:
        """只读检查：返回还需等待的秒数；0 表示当前可尝试。"""
        now = self._clock()
        with self._lock:
            attempts = self._prune_locked(key, now)
            return self._wait_locked(attempts, now)

    def begin(self, key: str) -> tuple[bool, int]:
        """原子预占一次尝试额度。返回 (是否允许, 需等待秒数)。

        允许后无论校验成功或失败都占了一个名额：失败保持占用；
        成功由调用方 `reset(key)` 清空；非凭据类异常由调用方 `release(key)` 归还。
        """
        now = self._clock()
        with self._lock:
            attempts = self._prune_locked(key, now)
            wait = self._wait_locked(attempts, now)
            if wait:
                return False, wait
            self._make_room_locked(now, key)
            if not attempts:
                attempts = deque()
                self._failures[key] = attempts
            attempts.append(now)
            return True, 0

    def release(self, key: str) -> None:
        """归还未完成校验的预占名额（用于密码策略错误/非凭据类异常）。"""
        with self._lock:
            attempts = self._failures.get(key)
            if not attempts:
                return
            attempts.pop()
            if not attempts:
                self._failures.pop(key, None)

    def record_failure(self, key: str) -> None:
        """直接记一次失败（兼容旧调用/单元测试）；不计入并发预留语义。"""
        now = self._clock()
        with self._lock:
            attempts = self._prune_locked(key, now)
            self._make_room_locked(now, key)
            if not attempts:
                attempts = deque()
                self._failures[key] = attempts
            attempts.append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


class AuthService:
    """单账号认证的全部业务逻辑，路由层只负责 Cookie 与 HTTP 状态码。"""

    def __init__(self, repository: SQLiteAuthRepository, settings: Settings) -> None:
        self._repo = repository
        self._settings = settings
        self._scrypt_n = int(settings.auth_scrypt_n)
        self._dummy_hash: str | None = None

    # ---------- 账号管理（CLI 使用） ----------

    def is_initialized(self) -> bool:
        return self._repo.get_account() is not None

    def get_username(self) -> str | None:
        account = self._repo.get_account()
        return account.username if account is not None else None

    def initialize_account(self, username: str, password: str) -> str:
        account_name = validate_username(username)
        if self._repo.get_account() is not None:
            raise AccountSetupError("登录账号已存在；如需重置密码请使用 reset-password")
        validate_password(password, username=account_name)
        now_iso = _iso(_now())
        self._repo.create_account(
            username=account_name,
            password_hash=hash_password(password, n=self._scrypt_n),
            now_iso=now_iso,
        )
        return account_name

    def reset_password(self, password: str) -> str:
        account = self._repo.get_account()
        if account is None:
            raise AccountSetupError("尚未初始化登录账号；请先运行 init")
        validate_password(password, username=account.username)
        updated = self._repo.update_password(
            password_hash=hash_password(password, n=self._scrypt_n),
            now_iso=_iso(_now()),
        )
        if not updated:
            raise AccountSetupError("账号状态已变化，请重试")
        return account.username

    # ---------- 登录、校验与退出 ----------

    def _ensure_dummy_hash(self) -> str:
        if self._dummy_hash is None:
            self._dummy_hash = hash_password(secrets.token_urlsafe(24), n=self._scrypt_n)
        return self._dummy_hash

    def authenticate(self, username: str, password: str) -> LoginResult | None:
        account = self._repo.get_account()
        if account is None:
            # 未初始化时也做一次等价哈希，避免通过响应时间判断账号是否存在
            verify_password(password, self._ensure_dummy_hash())
            return None
        password_ok = verify_password(password, account.password_hash)
        username_ok = hmac.compare_digest(
            (username or "").encode("utf-8"), account.username.encode("utf-8")
        )
        if not (password_ok and username_ok):
            return None

        now = _now()
        max_age_seconds = self._settings.auth_max_age_days * 86400
        raw_token = secrets.token_urlsafe(32)
        csrf_token = secrets.token_urlsafe(32)
        now_iso = _iso(now)
        self._repo.delete_expired_sessions(now_iso)
        created = self._repo.create_session_if_version(
            token_hash=_token_hash(raw_token),
            account_id=account.id,
            credential_version=account.credential_version,
            csrf_token=csrf_token,
            created_at=now_iso,
            last_seen_at=now_iso,
            expires_at=_iso(now + timedelta(seconds=max_age_seconds)),
        )
        if not created:
            # 校验密码后、写入会话前，密码已被修改/重置；本次登录作废（由调用方统一返回 401）。
            return None
        return LoginResult(
            username=account.username,
            token=raw_token,
            csrf_token=csrf_token,
            max_age_seconds=max_age_seconds,
        )

    def validate_session(self, token: str | None) -> AuthContext | None:
        if not token or len(token) > 256:
            return None
        token_hash = _token_hash(token)
        record = self._repo.get_session(token_hash)
        if record is None:
            return None
        now = _now()
        try:
            last_seen = _parse_iso(record.last_seen_at)
            expires_at = _parse_iso(record.expires_at)
        except ValueError:
            self._repo.delete_session(token_hash)
            return None
        idle_deadline = last_seen + timedelta(minutes=self._settings.auth_idle_minutes)
        if now >= expires_at or now >= idle_deadline:
            self._repo.delete_session(token_hash)
            return None
        account = self._repo.get_account()
        if (
            account is None
            or account.id != record.account_id
            or account.credential_version != record.credential_version
        ):
            self._repo.delete_session(token_hash)
            return None
        if (now - last_seen).total_seconds() >= _SESSION_TOUCH_SECONDS:
            self._repo.touch_session(token_hash, _iso(now))
        return AuthContext(
            username=account.username,
            csrf_token=record.csrf_token,
            token_hash=token_hash,
        )

    def revoke_session(self, token_hash: str) -> None:
        self._repo.delete_session(token_hash)

    def revoke_token(self, token: str | None) -> None:
        if token:
            self._repo.delete_session(_token_hash(token))

    def change_password(self, current_password: str, new_password: str) -> None:
        account = self._repo.get_account()
        if account is None:
            raise ServiceUnavailableError("尚未初始化登录账号，请联系管理员")
        validate_password(new_password, username=account.username)
        if not verify_password(current_password, account.password_hash):
            raise InvalidPasswordError("当前密码不正确")
        if hmac.compare_digest(
            new_password.encode("utf-8"), current_password.encode("utf-8")
        ):
            raise PasswordPolicyError("新密码不能与当前密码相同")
        updated = self._repo.update_password(
            password_hash=hash_password(new_password, n=self._scrypt_n),
            now_iso=_iso(_now()),
            expected_version=account.credential_version,
        )
        if not updated:
            # 并发改密/重置已先完成；本次不覆盖新密码，要求重新登录。
            raise InvalidPasswordError("密码状态已变化，请重新登录后再试")
        # update_password 在同一事务内递增凭证版本并删除全部会话，前端必须重新登录
