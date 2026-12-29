"""测试共用工具：假模型客户端 + 干净的会话仓库。

所有测试都通过这里拿到“假模型”，因此不联网、不需要真实 API Key。
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from chatbot.api.deps import get_search_repository
from chatbot.app import app
from chatbot.core.config import get_settings
from chatbot.repositories.session_repository import SQLiteSessionRepository
from tests.harness import FakeAgentClient, FakeClient, FakeSearchRepository
from tests.auth_helpers import login_test_client

PROVIDER_ENV_NAMES = (
    "CHATBOT_DEFAULT_PROVIDER",
    "CHATBOT_PROVIDER_KEYS_PATH",
    "CHATBOT_KIMI_API_KEY",
    "CHATBOT_KIMI_BASE_URL",
    "CHATBOT_KIMI_MODEL",
    "CHATBOT_KIMI_TEMPERATURE",
    "CHATBOT_GLM_API_KEY",
    "CHATBOT_GLM_BASE_URL",
    "CHATBOT_GLM_MODEL",
    "CHATBOT_QWEN_API_KEY",
    "CHATBOT_QWEN_BASE_URL",
    "CHATBOT_QWEN_MODEL",
    "CHATBOT_OLLAMA_BASE_URL",
    "CHATBOT_OLLAMA_MODEL",
    "CHATBOT_OLLAMA_TIMEOUT",
    "CHATBOT_OLLAMA_TOOL_MODE",
    "CHATBOT_AUTH_SCRYPT_N",
    "CHATBOT_AUTH_IDLE_MINUTES",
    "CHATBOT_AUTH_MAX_AGE_DAYS",
    "CHATBOT_AUTH_COOKIE_SECURE",
    "CHATBOT_LOGIN_MAX_ATTEMPTS",
    "CHATBOT_LOGIN_WINDOW_SECONDS",
)


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch, tmp_path):
    """用假 Key + 临时目录，避免读到真实的 .env 或其他供应商的 Key。"""
    for name in PROVIDER_ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CHATBOT_API_KEY", "sk-test")
    monkeypatch.setenv("CHATBOT_DB_PATH", str(tmp_path / "chat.db"))
    # 测试用较低 scrypt 成本加速登录；生产默认 65536，校验逻辑与格式完全相同。
    monkeypatch.setenv("CHATBOT_AUTH_SCRYPT_N", "2048")
    monkeypatch.chdir(tmp_path)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def fake_client() -> FakeClient:
    return FakeClient()


@pytest.fixture
def anon_api(fake_client, tmp_path):
    """未登录的 TestClient：用于验证门禁、CSRF 与登录流程。"""
    app.state.repository = SQLiteSessionRepository(tmp_path / "chat.db")
    app.state.model_client = fake_client
    app.state.model_clients = {}
    app.state.provider_key_store = None
    with TestClient(app) as client:
        yield client
    app.state.model_client = None
    app.state.model_clients = {}
    app.state.provider_key_store = None
    app.state.repository = None
    app.state.auth_service = None
    app.state.auth_repository = None
    app.state.login_throttle = None


@pytest.fixture
def api(anon_api):
    """默认已登录的 TestClient；现有业务用例直接复用，登录由真实接口完成。"""
    login_test_client(anon_api)
    return anon_api


@pytest.fixture
def fake_agent_client() -> FakeAgentClient:
    """脚本化的假客户端：用例自己往 .completions.responses 里塞响应。"""
    return FakeAgentClient()


@pytest.fixture
def fake_search() -> FakeSearchRepository:
    """固定结果的搜索仓库替身。"""
    return FakeSearchRepository()


@pytest.fixture
def agent_api(fake_agent_client, fake_search, tmp_path):
    """Agent 接口专用 TestClient：依赖替换掉搜索，模型走脚本。"""
    app.state.repository = SQLiteSessionRepository(tmp_path / "chat.db")
    app.state.model_client = fake_agent_client
    app.state.model_clients = {}
    app.state.provider_key_store = None
    app.state.search_repository = None
    app.dependency_overrides[get_search_repository] = lambda: fake_search
    with TestClient(app) as client:
        login_test_client(client)
        yield client
    app.dependency_overrides.clear()
    app.state.model_client = None
    app.state.model_clients = {}
    app.state.provider_key_store = None
    app.state.repository = None
    app.state.search_repository = None
    app.state.auth_service = None
    app.state.auth_repository = None
    app.state.login_throttle = None
