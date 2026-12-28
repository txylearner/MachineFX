"""前端填写供应商密钥的接口链路：权限、持久化、覆盖优先级与不回显。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from chatbot.app import app
from chatbot.core.config import get_settings
from chatbot.llm.key_store import FileProviderKeyStore
from chatbot.repositories.session_repository import SQLiteSessionRepository
from tests.harness import FakeClient

ADMIN_TOKEN = "admin-test-token"


@pytest.fixture
def key_clients() -> dict[str, FakeClient]:
    return {
        provider_id: FakeClient((f"{provider_id}-reply",))
        for provider_id in ("deepseek", "kimi", "glm", "qwen", "ollama")
    }


@pytest.fixture
def key_api(monkeypatch, tmp_path, key_clients):
    keys_path = tmp_path / "provider_keys.json"
    monkeypatch.setenv("CHATBOT_ADMIN_TOKEN", ADMIN_TOKEN)
    monkeypatch.setenv("CHATBOT_PROVIDER_KEYS_PATH", str(keys_path))
    get_settings.cache_clear()
    app.state.repository = SQLiteSessionRepository(tmp_path / "chat.db")
    app.state.model_client = None
    app.state.model_clients = key_clients
    app.state.provider_key_store = None
    with TestClient(app) as client:
        yield SimpleNamespace(client=client, keys_path=keys_path, clients=key_clients)
    app.state.model_client = None
    app.state.model_clients = {}
    app.state.provider_key_store = None
    app.state.repository = None
    get_settings.cache_clear()


def _headers(token: str | None = ADMIN_TOKEN) -> dict[str, str]:
    return {"X-Admin-Token": token} if token is not None else {}


def _provider(body: dict, provider_id: str) -> dict:
    return next(item for item in body["providers"] if item["id"] == provider_id)


def test_catalog_initial_state_reports_env_key_source(key_api) -> None:
    response = key_api.client.get("/providers")

    assert response.status_code == 200
    body = response.json()
    assert body["admin_required"] is True
    assert _provider(body, "deepseek")["available"] is True
    assert _provider(body, "deepseek")["key_source"] == "env"
    assert _provider(body, "kimi")["available"] is False
    assert _provider(body, "kimi")["key_source"] is None
    ollama = _provider(body, "ollama")
    assert ollama["available"] is True
    assert ollama["requires_key"] is False
    assert ollama["key_source"] is None
    assert "sk-" not in response.text
    assert "127.0.0.1" not in response.text


def test_key_write_requires_correct_admin_token(key_api) -> None:
    missing = key_api.client.put("/providers/kimi/key", json={"api_key": "sk-kimi-new"})
    wrong = key_api.client.put(
        "/providers/kimi/key",
        json={"api_key": "sk-kimi-new"},
        headers=_headers("wrong-token"),
    )
    delete_wrong = key_api.client.delete(
        "/providers/kimi/key", headers=_headers("wrong-token")
    )

    assert missing.status_code == 401
    assert missing.json()["detail"] == "管理员口令不正确"
    assert wrong.status_code == 401
    assert delete_wrong.status_code == 401
    assert not key_api.keys_path.exists()


def test_key_management_is_locked_without_admin_token(key_api, monkeypatch) -> None:
    monkeypatch.delenv("CHATBOT_ADMIN_TOKEN")
    get_settings.cache_clear()

    catalog = key_api.client.get("/providers")
    put = key_api.client.put(
        "/providers/kimi/key",
        json={"api_key": "sk-kimi-new"},
        headers=_headers("anything"),
    )

    assert catalog.json()["admin_required"] is False
    assert put.status_code == 403
    assert "CHATBOT_ADMIN_TOKEN" in put.json()["detail"]


def test_put_key_persists_and_routes_chat_without_echo(key_api) -> None:
    saved = key_api.client.put(
        "/providers/kimi/key",
        json={"api_key": "  sk-kimi-new  "},
        headers=_headers(),
    )

    assert saved.status_code == 200
    assert "sk-kimi-new" not in saved.text
    assert "admin-test-token" not in saved.text
    body = saved.json()
    kimi = _provider(body, "kimi")
    assert kimi["available"] is True
    assert kimi["key_source"] == "runtime"
    assert body["admin_required"] is True
    assert "api_key" not in kimi
    assert _provider(key_api.client.get("/providers").json(), "kimi")["available"] is True
    assert key_api.client.get("/api/providers").json() == body
    assert FileProviderKeyStore(key_api.keys_path).keys() == {"kimi": "sk-kimi-new"}

    chat = key_api.client.post(
        "/chat", json={"session_id": "u1", "message": "你好", "provider": "kimi"}
    )
    assert chat.status_code == 200
    assert chat.json()["reply"] == "kimi-reply"
    assert key_api.clients["kimi"].completions.last_call["model"] == get_settings().kimi_model


def test_clear_key_falls_back_to_env_then_marks_unavailable(key_api, monkeypatch) -> None:
    monkeypatch.setenv("CHATBOT_KIMI_API_KEY", "sk-env-kimi")
    get_settings.cache_clear()

    env_kimi = _provider(key_api.client.get("/providers").json(), "kimi")
    assert env_kimi["available"] is True
    assert env_kimi["key_source"] == "env"

    key_api.client.put(
        "/providers/kimi/key", json={"api_key": "sk-runtime-kimi"}, headers=_headers()
    )
    runtime = _provider(key_api.client.get("/providers").json(), "kimi")
    assert runtime["key_source"] == "runtime"

    cleared = key_api.client.delete("/providers/kimi/key", headers=_headers())
    assert cleared.status_code == 200
    assert "sk-runtime-kimi" not in cleared.text
    fallback = _provider(cleared.json(), "kimi")
    assert fallback["available"] is True
    assert fallback["key_source"] == "env"
    assert FileProviderKeyStore(key_api.keys_path).keys() == {}

    monkeypatch.delenv("CHATBOT_KIMI_API_KEY")
    get_settings.cache_clear()
    unavailable = _provider(key_api.client.get("/providers").json(), "kimi")
    assert unavailable["available"] is False
    assert unavailable["key_source"] is None
    chat = key_api.client.post(
        "/chat", json={"session_id": "u1", "message": "你好", "provider": "kimi"}
    )
    assert chat.status_code == 503
    assert key_api.client.delete("/providers/kimi/key", headers=_headers()).status_code == 200


def test_invalid_key_and_unknown_provider_are_rejected(key_api) -> None:
    unknown = key_api.client.put(
        "/providers/openai/key", json={"api_key": "sk-x"}, headers=_headers()
    )
    blank = key_api.client.put(
        "/providers/kimi/key", json={"api_key": "   "}, headers=_headers()
    )
    embedded = key_api.client.put(
        "/providers/kimi/key", json={"api_key": "sk-kimi bad"}, headers=_headers()
    )
    too_long = key_api.client.put(
        "/providers/kimi/key", json={"api_key": "x" * 513}, headers=_headers()
    )

    assert unknown.status_code == 400
    assert unknown.json()["detail"] == "不支持的模型供应商：openai"
    assert blank.status_code == 400
    assert blank.json()["detail"] == "API Key 不能为空"
    assert embedded.status_code == 400
    assert embedded.json()["detail"] == "API Key 不能包含空白或控制字符"
    assert too_long.status_code == 422
    assert not key_api.keys_path.exists()


def test_local_provider_key_management_is_rejected(key_api) -> None:
    saved = key_api.client.put(
        "/providers/ollama/key", json={"api_key": "sk-local"}, headers=_headers()
    )
    cleared = key_api.client.delete("/providers/ollama/key", headers=_headers())

    assert saved.status_code == 400
    assert saved.json()["detail"] == "本地 Ollama 无需 API Key，不能保存或清除密钥"
    assert cleared.status_code == 400
    assert cleared.json()["detail"] == "本地 Ollama 无需 API Key，不能保存或清除密钥"
    assert "sk-local" not in saved.text
    assert not key_api.keys_path.exists()
