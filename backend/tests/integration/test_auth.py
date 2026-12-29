"""单账号登录门禁的接口安全测试：登录、Cookie、CSRF、限流、过期与越权入口。"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from chatbot.app import app
from chatbot.core.body_limit import AUTH_BODY_LIMIT_BYTES
from chatbot.core.config import get_settings
from chatbot.services.auth_service import LoginThrottle
from tests.auth_helpers import TEST_PASSWORD, TEST_USERNAME, initialize_test_account, login_test_client


def _past_iso(**delta: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(**delta)).isoformat(timespec="seconds")


def test_public_endpoints_and_gate_on_every_business_route(anon_api) -> None:
    assert anon_api.get("/health").status_code == 200
    assert anon_api.get("/api/health").status_code == 200
    assert anon_api.get("/api/auth/status").json() == {"initialized": False}
    assert anon_api.post(
        "/api/auth/login", json={"username": TEST_USERNAME, "password": TEST_PASSWORD}
    ).status_code == 503

    # 初始化账号但不登录：业务接口必须全部被拦截；没有注册接口。
    initialize_test_account()
    assert anon_api.get("/api/auth/status").json() == {"initialized": True}

    protected_getters = [
        "/api/sessions",
        "/sessions",
        "/api/sessions/overview",
        "/api/providers",
        "/providers",
        "/api/skills",
        "/api/projects",
        "/api/files/missing/download",
        "/api/auth/me",
        "/docs",
        "/openapi.json",
    ]
    for path in protected_getters:
        response = anon_api.get(path)
        assert response.status_code == 401, (path, response.status_code, response.text[:120])
        assert response.headers.get("cache-control") == "no-store"

    protected_writes = [
        ("POST", "/api/chat", {"json": {"session_id": "s1", "message": "hi"}}),
        ("POST", "/chat", {"json": {"session_id": "s1", "message": "hi"}}),
        ("POST", "/api/agent", {"json": {"session_id": "s1", "message": "hi"}}),
        ("POST", "/api/projects", {"json": {"name": "x"}}),
        ("DELETE", "/api/sessions/s1", {}),
        ("PUT", "/api/providers/kimi/key", {"json": {"api_key": "sk-should-not-save"}}),
        ("POST", "/api/auth/logout", {}),
        (
            "POST",
            "/api/auth/change-password",
            {"json": {"current_password": "x", "new_password": "y"}},
        ),
    ]
    for method, path, kwargs in protected_writes:
        response = anon_api.request(method, path, **kwargs)
        assert response.status_code == 401, (method, path, response.status_code, response.text[:120])

    # 未登录 + 未提供 CSRF 也不能直接写 Key；不存在的文件/项目同样先 401 而不是 404。
    assert anon_api.post("/api/files", files={"file": ("a.txt", b"hello", "text/plain")}).status_code == 401

    # 不提供任何注册入口（既不是 200 也不是 201）。
    for path in ("/api/auth/register", "/auth/register"):
        assert anon_api.post(path, json={"username": "new", "password": "x" * 16}).status_code in (404, 405)


def test_login_cookie_me_and_protected_root_routes(anon_api, monkeypatch) -> None:
    initialize_test_account()
    response = anon_api.post(
        "/api/auth/login",
        json={"username": TEST_USERNAME, "password": TEST_PASSWORD},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["username"] == TEST_USERNAME
    assert len(body["csrf_token"]) >= 32
    assert "mfx_session=" not in response.text
    assert TEST_PASSWORD not in response.text
    assert response.headers.get("cache-control") == "no-store"
    cookie = response.headers.get("set-cookie", "")
    assert "mfx_session=" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie or "SameSite=Lax" in cookie
    assert "Path=/" in cookie
    assert "Max-Age=604800" in cookie
    # 默认按当前请求协议判断：TestClient 走 http，不强制 Secure；生产 .env 显式 true。
    assert "Secure" not in cookie

    me = anon_api.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json() == {"username": TEST_USERNAME, "csrf_token": body["csrf_token"]}
    assert anon_api.get("/api/sessions").status_code == 200
    # 遗留根路径挂载同样受保护（登录后可用），不能只拦 /api/*。
    assert anon_api.get("/sessions").status_code == 200
    assert anon_api.get("/api/providers").status_code == 200

    # 显式配置 Secure=true 时 Cookie 必须带 Secure；生产环境模板会这样设置。
    monkeypatch.setenv("CHATBOT_AUTH_COOKIE_SECURE", "true")
    get_settings.cache_clear()
    secure_login = anon_api.post(
        "/api/auth/login",
        json={"username": TEST_USERNAME, "password": TEST_PASSWORD},
    )
    assert secure_login.status_code == 200
    assert "Secure" in secure_login.headers.get("set-cookie", "")


def test_wrong_credentials_and_login_rate_limit(anon_api) -> None:
    initialize_test_account()
    wrong_password = anon_api.post(
        "/api/auth/login", json={"username": TEST_USERNAME, "password": "wrong-password-123"}
    )
    wrong_username = anon_api.post(
        "/api/auth/login", json={"username": "nobody", "password": TEST_PASSWORD}
    )
    assert wrong_password.status_code == 401
    assert wrong_username.status_code == 401
    assert wrong_password.json()["detail"] == "用户名或密码不正确"
    assert wrong_username.json()["detail"] == "用户名或密码不正确"
    assert "set-cookie" not in wrong_password.headers

    app.state.login_throttle = LoginThrottle(3, 60)
    for _ in range(3):
        failed = anon_api.post(
            "/api/auth/login", json={"username": TEST_USERNAME, "password": "wrong-password-123"}
        )
        assert failed.status_code == 401
    blocked = anon_api.post(
        "/api/auth/login", json={"username": TEST_USERNAME, "password": TEST_PASSWORD}
    )
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) >= 1
    assert "set-cookie" not in blocked.headers
    assert blocked.headers.get("cache-control") == "no-store"

    # 成功登录会清除该 IP 的失败计数；用新限流器验证正确密码仍可登录。
    app.state.login_throttle = LoginThrottle(3, 60)
    ok = anon_api.post(
        "/api/auth/login", json={"username": TEST_USERNAME, "password": TEST_PASSWORD}
    )
    assert ok.status_code == 200


def test_csrf_required_for_writes_and_uploads(anon_api, fake_client) -> None:
    initialize_test_account()
    login = anon_api.post(
        "/api/auth/login", json={"username": TEST_USERNAME, "password": TEST_PASSWORD}
    )
    assert login.status_code == 200
    csrf = login.json()["csrf_token"]

    # GET 不要求 CSRF；写请求缺少/错误令牌必须 403，且不得触发模型或写入文件。
    assert anon_api.get("/api/sessions").status_code == 200
    no_token = anon_api.post("/api/chat", json={"session_id": "s1", "message": "hi"})
    assert no_token.status_code == 403
    assert "CSRF" in no_token.json()["detail"]
    assert fake_client.completions.calls == []

    wrong = anon_api.post(
        "/api/chat",
        json={"session_id": "s1", "message": "hi"},
        headers={"X-CSRF-Token": "not-the-token"},
    )
    assert wrong.status_code == 403
    assert fake_client.completions.calls == []

    upload_no_csrf = anon_api.post(
        "/api/files", files={"file": ("note.txt", b"hello", "text/plain")}
    )
    assert upload_no_csrf.status_code == 403
    assert anon_api.put(
        "/api/providers/kimi/key", json={"api_key": "sk-csrf-test"}
    ).status_code == 403

    # 正确令牌后，聊天、multipart 上传、Key 写入均可用。
    anon_api.headers["X-CSRF-Token"] = csrf
    chat = anon_api.post("/api/chat", json={"session_id": "s1", "message": "hi"})
    assert chat.status_code == 200
    uploaded = anon_api.post(
        "/api/files", files={"file": ("note.txt", b"hello", "text/plain")}
    )
    assert uploaded.status_code == 200
    saved = anon_api.put("/api/providers/kimi/key", json={"api_key": "sk-csrf-test"})
    assert saved.status_code == 200

    # 退出也必须带 CSRF；缺少时不得撤销会话。
    del anon_api.headers["X-CSRF-Token"]
    assert anon_api.post("/api/auth/logout").status_code == 403
    assert anon_api.get("/api/auth/me").status_code == 200
    anon_api.headers["X-CSRF-Token"] = csrf
    logout = anon_api.post("/api/auth/logout")
    assert logout.status_code == 200
    assert anon_api.get("/api/auth/me").status_code == 401
    assert anon_api.get("/api/sessions").status_code == 401


def test_session_expiry_absolute_and_idle(anon_api) -> None:
    login_test_client(anon_api)
    assert anon_api.get("/api/sessions").status_code == 200

    db_path = get_settings().db_path
    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE auth_sessions SET expires_at = ?", (_past_iso(minutes=1),))
    assert anon_api.get("/api/sessions").status_code == 401

    # 重新登录后测试空闲超时（绝对有效期仍在未来，但 last_seen 已超过 12 小时）
    login_test_client(anon_api)
    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE auth_sessions SET last_seen_at = ?", (_past_iso(hours=13),))
    assert anon_api.get("/api/sessions").status_code == 401

    # 即使会话行仍在，只要账号凭证版本已变化（改密/重置），也不能继续使用。
    login_test_client(anon_api)
    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE auth_account SET credential_version = credential_version + 1")
    assert anon_api.get("/api/sessions").status_code == 401


def test_password_change_policy_and_revocation(anon_api) -> None:
    login_test_client(anon_api)
    assert anon_api.get("/api/auth/me").status_code == 200

    wrong_current = anon_api.post(
        "/api/auth/change-password",
        json={"current_password": "not-current-password", "new_password": "a-new-long-password-2026"},
    )
    assert wrong_current.status_code == 400
    assert wrong_current.json()["detail"] == "当前密码不正确"
    assert anon_api.get("/api/auth/me").status_code == 200

    # “当前密码”尝试与登录限流分开计数；连续猜错后暂时 429，但不能影响已登录会话。
    app.state.login_throttle = LoginThrottle(2, 60)
    for _ in range(2):
        failed = anon_api.post(
            "/api/auth/change-password",
            json={
                "current_password": "not-current-password",
                "new_password": "throttle-new-password-2026",
            },
        )
        assert failed.status_code == 400
    blocked_change = anon_api.post(
        "/api/auth/change-password",
        json={
            "current_password": TEST_PASSWORD,
            "new_password": "blocked-new-password-2026",
        },
    )
    assert blocked_change.status_code == 429
    assert int(blocked_change.headers["retry-after"]) >= 1
    assert anon_api.get("/api/auth/me").status_code == 200
    app.state.login_throttle = LoginThrottle(5, 60)

    too_short = anon_api.post(
        "/api/auth/change-password",
        json={"current_password": TEST_PASSWORD, "new_password": "short-pass"},
    )
    assert too_short.status_code == 400
    assert "至少" in too_short.json()["detail"]

    same = anon_api.post(
        "/api/auth/change-password",
        json={"current_password": TEST_PASSWORD, "new_password": TEST_PASSWORD},
    )
    assert same.status_code == 400
    assert same.json()["detail"] == "新密码不能与当前密码相同"

    new_password = "new-machinefx-password-2026"
    changed = anon_api.post(
        "/api/auth/change-password",
        json={"current_password": TEST_PASSWORD, "new_password": new_password},
    )
    assert changed.status_code == 200
    assert changed.json() == {"changed": True}
    # 改密会撤销全部会话并清 Cookie，旧密码失效，新密码可登录。
    assert anon_api.get("/api/auth/me").status_code == 401
    old_login = anon_api.post(
        "/api/auth/login", json={"username": TEST_USERNAME, "password": TEST_PASSWORD}
    )
    assert old_login.status_code == 401
    new_login = anon_api.post(
        "/api/auth/login", json={"username": TEST_USERNAME, "password": new_password}
    )
    assert new_login.status_code == 200

    # 账号重置密码（CLI 使用）同样撤销已有会话。
    from chatbot.repositories.auth_repository import SQLiteAuthRepository
    from chatbot.services.auth_service import AuthService

    settings = get_settings()
    AuthService(SQLiteAuthRepository(settings.db_path), settings).reset_password(
        "reset-by-cli-password-2026"
    )
    assert anon_api.get("/api/auth/me").status_code == 401


def test_logout_and_password_payloads_do_not_leak_secrets(anon_api) -> None:
    login_test_client(anon_api)
    changed = anon_api.post(
        "/api/auth/change-password",
        json={"current_password": TEST_PASSWORD, "new_password": "another-strong-password-2026"},
    )
    assert changed.status_code == 200
    assert "another-strong-password-2026" not in changed.text
    assert TEST_PASSWORD not in changed.text
    assert "password_hash" not in changed.text
    assert "mfx_session=" not in changed.text


def test_validation_errors_do_not_echo_passwords_or_api_keys(anon_api) -> None:
    initialize_test_account()
    long_password = "P@" + "x" * 140
    bad_login = anon_api.post(
        "/api/auth/login", json={"username": TEST_USERNAME, "password": long_password}
    )
    assert bad_login.status_code == 422
    assert long_password not in bad_login.text
    login_error = bad_login.json()["detail"][0]
    assert login_error["loc"] == ["body", "password"]
    assert "input" not in login_error

    login_test_client(anon_api)
    long_key = "sk-" + "k" * 600
    bad_key = anon_api.put("/api/providers/kimi/key", json={"api_key": long_key})
    assert bad_key.status_code == 422
    assert long_key not in bad_key.text
    key_error = bad_key.json()["detail"][0]
    assert key_error["loc"] == ["body", "api_key"]
    assert "input" not in key_error


def test_oversized_auth_body_is_rejected_before_parsing(anon_api) -> None:
    """超大登录请求在鉴权/JSON 解析之前就返回 413（含 Content-Length 与 chunked 两种）。"""
    oversized = "x" * (AUTH_BODY_LIMIT_BYTES + 200)
    with_length = anon_api.post(
        "/api/auth/login",
        content=oversized,
        headers={"Content-Type": "application/json"},
    )
    assert with_length.status_code == 413
    assert with_length.json() == {"detail": "请求体过大"}
    assert with_length.headers.get("cache-control") == "no-store"

    def chunks():
        yield oversized.encode("ascii")

    chunked = anon_api.post(
        "/api/auth/login",
        content=chunks(),
        headers={"Content-Type": "application/json"},
    )
    assert chunked.status_code == 413
    assert chunked.json() == {"detail": "请求体过大"}
