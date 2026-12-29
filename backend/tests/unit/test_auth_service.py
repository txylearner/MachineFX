"""单账号门禁核心单元测试：哈希、策略、限流、账号生命周期与 CLI。"""

from __future__ import annotations

import pytest

from chatbot.cli import account as account_cli
from chatbot.core.config import get_settings
from chatbot.core.exceptions import PasswordPolicyError
from chatbot.repositories.auth_repository import SQLiteAuthRepository
from chatbot.services.auth_service import (
    AccountSetupError,
    AuthService,
    LoginThrottle,
    hash_password,
    validate_password,
    validate_username,
    verify_password,
)


def _service() -> AuthService:
    settings = get_settings()
    return AuthService(SQLiteAuthRepository(settings.db_path), settings)


def test_scrypt_hash_format_roundtrip_and_invalid_inputs() -> None:
    encoded = hash_password("correct-horse-battery", n=1024)

    assert encoded.startswith("scrypt$n=1024,r=8,p=1$")
    assert verify_password("correct-horse-battery", encoded) is True
    assert verify_password("wrong-horse-battery", encoded) is False
    assert hash_password("correct-horse-battery", n=1024) != encoded  # 每次随机盐
    assert verify_password("x", "") is False
    assert verify_password("x", "plain-text") is False
    assert verify_password("x", "scrypt$n=1000,r=8,p=1$aaaa$bbbb") is False
    assert verify_password("x", "scrypt$n=1024,r=7,p=1$aaaa$bbbb") is False
    with pytest.raises(ValueError):
        hash_password("x", n=1000)


def test_password_and_username_policy() -> None:
    validate_password("twelve-chars")  # 12 位本身合法
    validate_username("admin_01")
    with pytest.raises(PasswordPolicyError, match="至少需要 12 位"):
        validate_password("elevenchars")
    with pytest.raises(PasswordPolicyError, match="不能超过 128 位"):
        validate_password("x" * 129)
    with pytest.raises(PasswordPolicyError, match="首尾"):
        validate_password(" twelve-chars")
    with pytest.raises(PasswordPolicyError, match="登录名"):
        validate_password("Administrator01", username="administrator01")
    with pytest.raises(AccountSetupError):
        validate_username("has space")
    with pytest.raises(AccountSetupError):
        validate_username("a" * 33)


def test_account_lifecycle_and_single_account_rule() -> None:
    service = _service()
    assert service.is_initialized() is False
    assert service.authenticate("admin", "whatever-password") is None

    assert service.initialize_account("admin", "correct-horse-battery") == "admin"
    assert service.is_initialized() is True
    with pytest.raises(AccountSetupError, match="已存在"):
        service.initialize_account("other", "another-long-password")

    login = service.authenticate("admin", "correct-horse-battery")
    assert login is not None
    assert login.username == "admin"
    assert service.validate_session(login.token) is not None
    assert service.validate_session("not-a-real-token") is None
    assert service.authenticate("admin", "wrong-password") is None
    assert service.authenticate("other", "correct-horse-battery") is None

    service.revoke_token(login.token)
    assert service.validate_session(login.token) is None

    # 重置密码会撤销所有会话；旧密码失效、新密码可登录。
    second = service.authenticate("admin", "correct-horse-battery")
    assert second is not None
    assert service.reset_password("new-password-2026") == "admin"
    assert service.validate_session(second.token) is None
    assert service.authenticate("admin", "correct-horse-battery") is None
    assert service.authenticate("admin", "new-password-2026") is not None


def test_password_update_is_atomic_and_binds_credential_version() -> None:
    settings = get_settings()
    repo = SQLiteAuthRepository(settings.db_path)
    service = AuthService(repo, settings)
    service.initialize_account("admin", "correct-horse-battery")
    account = repo.get_account()
    assert account is not None
    assert account.credential_version == 1

    old_login = service.authenticate("admin", "correct-horse-battery")
    assert old_login is not None
    now = "2099-01-01T00:00:00+00:00"

    # 乐观并发：版本不符时不覆盖密码、不撤销现有会话。
    assert repo.update_password(
        password_hash="not-used",
        now_iso=now,
        expected_version=account.credential_version + 1,
    ) is False
    assert service.validate_session(old_login.token) is not None

    # 更新密码哈希 + 递增凭证版本 + 删除全部会话在同一事务完成。
    new_hash = hash_password("new-password-2026", n=settings.auth_scrypt_n)
    assert repo.update_password(
        password_hash=new_hash,
        now_iso=now,
        expected_version=account.credential_version,
    ) is True
    assert service.validate_session(old_login.token) is None

    # 模拟并发登录在改密后才尝试落库：旧凭证版本不能再创建会话。
    late = repo.create_session_if_version(
        token_hash="a" * 64,
        account_id=1,
        credential_version=account.credential_version,
        csrf_token="csrf",
        created_at=now,
        last_seen_at=now,
        expires_at=now,
    )
    assert late is False
    fresh = service.authenticate("admin", "new-password-2026")
    assert fresh is not None
    assert service.validate_session(fresh.token) is not None


def test_login_throttle_window_reset_and_isolation() -> None:
    now = [100.0]
    throttle = LoginThrottle(2, 10, clock=lambda: now[0])

    assert throttle.retry_after("1.2.3.4") == 0
    throttle.record_failure("1.2.3.4")
    assert throttle.retry_after("1.2.3.4") == 0
    throttle.record_failure("1.2.3.4")
    assert throttle.retry_after("1.2.3.4") == 10
    assert throttle.retry_after("5.6.7.8") == 0  # 不同来源互不影响
    now[0] += 4
    assert throttle.retry_after("1.2.3.4") == 6
    now[0] += 6
    assert throttle.retry_after("1.2.3.4") == 0

    throttle.record_failure("1.2.3.4")
    throttle.record_failure("1.2.3.4")
    throttle.reset("1.2.3.4")
    assert throttle.retry_after("1.2.3.4") == 0

    # begin() 原子预占：并发请求在第一次失败记录前也不能超过上限。
    atomic = LoginThrottle(2, 10, clock=lambda: 5.0)
    assert atomic.begin("ip")[0] is True
    assert atomic.begin("ip")[0] is True
    allowed, wait = atomic.begin("ip")
    assert allowed is False and wait == 10
    atomic.release("ip")  # 归还一个未完成名额
    assert atomic.begin("ip")[0] is True
    atomic.reset("ip")
    assert atomic.begin("ip")[0] is True

    # 活跃键数量有上限：满时淘汰最早键，避免伪造大量 IP 无限占内存。
    capped = LoginThrottle(1, 10, clock=lambda: 5.0, max_keys=2)
    for ip in ("a", "b", "c"):
        assert capped.begin(ip)[0] is True
    assert capped.begin("a")[0] is True  # a 被淘汰后可重新尝试；字典仍然有界


def test_cli_init_status_and_reset(monkeypatch, capsys) -> None:
    passwords = iter(
        [
            "first-cli-password-2026",
            "first-cli-password-2026",
            "second-cli-password-2026",
            "second-cli-password-2026",
        ]
    )
    monkeypatch.setattr(account_cli, "_prompt_new_password", lambda: next(passwords))

    assert account_cli.main(["status"]) == 0
    assert "尚未初始化" in capsys.readouterr().out

    assert account_cli.main(["init", "--username", "admin"]) == 0
    out = capsys.readouterr().out
    assert "已创建唯一登录账号：admin" in out
    assert "first-cli-password-2026" not in out

    assert account_cli.main(["status"]) == 0
    assert "已初始化登录账号：admin" in capsys.readouterr().out

    # 已有账号时 init 必须失败，避免误重置密码。
    assert account_cli.main(["init", "--username", "admin"]) == 1
    assert "已存在" in capsys.readouterr().err

    assert account_cli.main(["reset-password"]) == 0
    out = capsys.readouterr().out
    assert "已重置账号 admin" in out
    assert "second-cli-password-2026" not in out

    service = _service()
    assert service.authenticate("admin", "first-cli-password-2026") is None
    assert service.authenticate("admin", "second-cli-password-2026") is not None


def test_cli_rejects_weak_password(monkeypatch, capsys) -> None:
    monkeypatch.setattr(account_cli, "_prompt_new_password", lambda: "too-short")

    assert account_cli.main(["init", "--username", "admin"]) == 1
    assert "至少需要 12 位" in capsys.readouterr().err
    assert _service().is_initialized() is False
