"""测试辅助：创建唯一测试账号并让 TestClient 带上登录 Cookie 与 CSRF 头。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from chatbot.core.config import get_settings
from chatbot.repositories.auth_repository import SQLiteAuthRepository
from chatbot.services.auth_service import AuthService

TEST_USERNAME = "admin"
TEST_PASSWORD = "machinefx-test-password-2026"


def initialize_test_account(
    username: str = TEST_USERNAME, password: str = TEST_PASSWORD
) -> str:
    """在当前测试数据库里初始化唯一账号；已有账号则重置密码。"""
    settings = get_settings()
    service = AuthService(SQLiteAuthRepository(settings.db_path), settings)
    if service.is_initialized():
        existing = service.get_username() or username
        service.reset_password(password)
        return existing
    return service.initialize_account(username, password)


def login_test_client(
    client: TestClient,
    username: str = TEST_USERNAME,
    password: str = TEST_PASSWORD,
    *,
    set_csrf_header: bool = True,
) -> str:
    """通过真实 HTTP 登录并返回 CSRF 令牌；默认写入 client 的默认请求头。"""
    actual_username = initialize_test_account(username, password)
    response = client.post(
        "/api/auth/login",
        json={"username": actual_username, "password": password},
    )
    assert response.status_code == 200, response.text
    csrf_token = response.json()["csrf_token"]
    if set_csrf_header:
        client.headers["X-CSRF-Token"] = csrf_token
    return csrf_token
