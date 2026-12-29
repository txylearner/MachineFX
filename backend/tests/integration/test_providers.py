"""多模型切换的接口链路：目录、默认值、路由、错误与历史兼容。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from chatbot.app import app
from chatbot.core.config import get_settings
from chatbot.repositories.session_repository import SQLiteSessionRepository
from tests.auth_helpers import login_test_client
from tests.harness import FakeAgentClient, FakeClient, completion, message


@pytest.fixture
def provider_clients() -> dict[str, FakeClient]:
    return {
        provider_id: FakeClient((f"{provider_id}-reply",))
        for provider_id in ("deepseek", "kimi", "glm", "qwen", "ollama")
    }


@pytest.fixture
def provider_api(monkeypatch, tmp_path, provider_clients):
    """云端四家配置假 Key，本地 Ollama 免 Key；路由与模型选择走真实代码。"""
    monkeypatch.setenv("CHATBOT_KIMI_API_KEY", "sk-kimi-test")
    monkeypatch.setenv("CHATBOT_GLM_API_KEY", "sk-glm-test")
    monkeypatch.setenv("CHATBOT_QWEN_API_KEY", "sk-qwen-test")
    get_settings.cache_clear()
    app.state.repository = SQLiteSessionRepository(tmp_path / "chat.db")
    app.state.model_client = None
    app.state.model_clients = provider_clients
    app.state.provider_key_store = None
    with TestClient(app) as client:
        login_test_client(client)
        yield client
    app.state.model_client = None
    app.state.model_clients = {}
    app.state.provider_key_store = None
    app.state.repository = None
    app.state.auth_service = None
    app.state.auth_repository = None
    app.state.login_throttle = None
    get_settings.cache_clear()


def test_provider_catalog_lists_availability_without_secrets(provider_api) -> None:
    response = provider_api.get("/providers")

    assert response.status_code == 200
    body = response.json()
    assert body["default_provider"] == "deepseek"
    assert [item["id"] for item in body["providers"]] == [
        "deepseek",
        "kimi",
        "glm",
        "qwen",
        "ollama",
    ]
    assert all(item["available"] for item in body["providers"])
    assert [item["id"] for item in body["providers"] if item["is_default"]] == [
        "deepseek"
    ]
    assert body["providers"][1]["model"] == get_settings().kimi_model
    ollama = body["providers"][-1]
    assert ollama["label"] == "本地 Ollama"
    assert ollama["model"] == "deepseek-r1:8b"
    assert ollama["available"] is True
    assert ollama["requires_key"] is False
    assert ollama["key_source"] is None
    assert "sk-" not in response.text
    assert "api_key" not in response.text
    assert "127.0.0.1" not in response.text
    assert "ollama_base_url" not in response.text
    assert provider_api.get("/api/providers").json() == body


def test_chat_routes_to_selected_provider(provider_api, provider_clients) -> None:
    response = provider_api.post(
        "/chat", json={"session_id": "u1", "message": "你好", "provider": "kimi"}
    )

    assert response.status_code == 200
    assert response.json() == {"session_id": "u1", "reply": "kimi-reply"}
    assert provider_clients["kimi"].completions.last_call["model"] == get_settings().kimi_model
    assert provider_clients["deepseek"].completions.calls == []


def test_omitted_provider_uses_server_default(provider_api, provider_clients) -> None:
    response = provider_api.post(
        "/chat", json={"session_id": "u1", "message": "你好"}
    )

    assert response.status_code == 200
    assert response.json()["reply"] == "deepseek-reply"
    assert provider_clients["deepseek"].completions.last_call["model"] == "deepseek-chat"


def test_chat_uses_provider_specific_temperature(provider_api, provider_clients) -> None:
    provider_api.post(
        "/chat",
        json={"session_id": "t1", "message": "你好", "provider": "kimi"},
    )
    provider_api.post(
        "/chat",
        json={"session_id": "t2", "message": "你好", "provider": "deepseek"},
    )

    assert provider_clients["kimi"].completions.last_call["temperature"] == 1.0
    assert provider_clients["deepseek"].completions.last_call["temperature"] == 0.7


def test_switching_provider_mid_session_keeps_shared_history(
    provider_api, provider_clients
) -> None:
    provider_api.post(
        "/chat",
        json={"session_id": "u1", "message": "第一问", "provider": "deepseek"},
    )
    provider_api.post(
        "/chat",
        json={"session_id": "u1", "message": "第二问", "provider": "kimi"},
    )

    sent = provider_clients["kimi"].completions.last_call["messages"]
    assert [item["role"] for item in sent] == ["system", "user", "assistant", "user"]
    assert sent[1]["content"] == "第一问"
    assert sent[2]["content"] == "deepseek-reply"
    assert sent[-1]["content"] == "第二问"


def test_stream_routes_to_selected_provider(provider_api, provider_clients) -> None:
    with provider_api.stream(
        "POST",
        "/chat/stream",
        json={"session_id": "s1", "message": "讲个笑话", "provider": "qwen"},
    ) as response:
        assert response.status_code == 200
        body = "".join(response.iter_text())

    assert body == "qwen-reply"
    call = provider_clients["qwen"].completions.last_call
    assert call["model"] == get_settings().qwen_model
    assert call["stream"] is True
    history = provider_api.get("/sessions/s1/messages").json()["messages"]
    assert [(item["role"], item["content"]) for item in history] == [
        ("user", "讲个笑话"),
        ("assistant", "qwen-reply"),
    ]


def test_agent_uses_selected_provider_and_keeps_loop(provider_api, provider_clients) -> None:
    kimi = FakeAgentClient([completion(message(content="Kimi Agent 回复"))])
    provider_clients["kimi"] = kimi  # type: ignore[assignment]

    response = provider_api.post(
        "/agent",
        json={"session_id": "a1", "message": "最近有什么新闻？", "provider": "kimi"},
    )

    assert response.status_code == 200
    assert response.json()["reply"] == "Kimi Agent 回复"
    call = kimi.completions.calls[0]
    assert call["model"] == get_settings().kimi_model
    assert call["temperature"] == 1.0
    assert call["tools"][0]["function"]["name"] == "search_web"
    assert provider_clients["deepseek"].completions.calls == []


def test_study_uses_selected_provider(provider_api, provider_clients) -> None:
    response = provider_api.post(
        "/study/word", json={"word": "apple", "provider": "glm"}
    )

    assert response.status_code == 200
    assert response.json() == {"word": "apple", "explanation": "glm-reply"}
    assert provider_clients["glm"].completions.last_call["model"] == get_settings().glm_model


def test_unknown_provider_is_400_without_writing_history(provider_api) -> None:
    chat = provider_api.post(
        "/chat", json={"session_id": "u1", "message": "你好", "provider": "openai"}
    )
    agent = provider_api.post(
        "/agent", json={"session_id": "u1", "message": "你好", "provider": "openai"}
    )

    assert chat.status_code == 400
    assert chat.json()["detail"] == "不支持的模型供应商：openai"
    assert agent.status_code == 400
    assert provider_api.get("/sessions").json()["sessions"] == []


def test_unconfigured_provider_is_503_and_marked_unavailable(
    provider_api, monkeypatch
) -> None:
    monkeypatch.delenv("CHATBOT_KIMI_API_KEY")
    get_settings.cache_clear()

    catalog = provider_api.get("/providers").json()["providers"]
    assert {item["id"]: item["available"] for item in catalog}["kimi"] is False
    for path in ("/chat", "/chat/stream", "/agent"):
        response = provider_api.post(
            path,
            json={"session_id": "u1", "message": "你好", "provider": "kimi"},
        )
        assert response.status_code == 503
        assert response.json()["detail"] == "未配置 Kimi 的 API Key"
    assert provider_api.get("/sessions").json()["sessions"] == []


def test_default_provider_can_be_changed_by_env(provider_api, monkeypatch) -> None:
    monkeypatch.setenv("CHATBOT_DEFAULT_PROVIDER", "kimi")
    get_settings.cache_clear()

    catalog = provider_api.get("/providers").json()
    assert catalog["default_provider"] == "kimi"
    assert [item["id"] for item in catalog["providers"] if item["is_default"]] == [
        "kimi"
    ]
    response = provider_api.post(
        "/chat", json={"session_id": "u1", "message": "你好"}
    )
    assert response.status_code == 200
    assert response.json()["reply"] == "kimi-reply"
