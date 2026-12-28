"""本地 Ollama 接入的接口链路：免 Key、流式、历史截断与不可用错误。"""

from __future__ import annotations

from types import SimpleNamespace

from chatbot.app import app
from chatbot.core.config import get_settings


class _BrokenCompletions:
    def create(self, **kwargs: object):
        raise ConnectionError("connection refused")


class _BrokenClient:
    def __init__(self) -> None:
        self.chat = SimpleNamespace(completions=_BrokenCompletions())


def test_local_chat_and_stream_need_no_api_key(api, fake_client) -> None:
    chat = api.post(
        "/chat",
        json={"session_id": "local-chat", "message": "你好", "provider": "ollama"},
    )
    assert chat.status_code == 200
    assert chat.json() == {"session_id": "local-chat", "reply": "你好，我是助手。"}
    assert fake_client.completions.last_call["model"] == "deepseek-r1:8b"

    with api.stream(
        "POST",
        "/chat/stream",
        json={"session_id": "local-stream", "message": "你好", "provider": "ollama"},
    ) as response:
        assert response.status_code == 200
        body = "".join(response.iter_text())

    assert body == "你好，我是助手。"
    assert fake_client.completions.last_call["model"] == "deepseek-r1:8b"
    assert fake_client.completions.last_call["stream"] is True
    history = api.get("/sessions/local-stream/messages").json()["messages"]
    assert [(item["role"], item["content"]) for item in history] == [
        ("user", "你好"),
        ("assistant", "你好，我是助手。"),
    ]


def test_local_provider_is_visible_and_keyless_without_base_url(api) -> None:
    response = api.get("/providers")

    assert response.status_code == 200
    body = response.json()
    local = next(item for item in body["providers"] if item["id"] == "ollama")
    assert local == {
        "id": "ollama",
        "label": "本地 Ollama",
        "model": "deepseek-r1:8b",
        "available": True,
        "is_default": False,
        "key_source": None,
        "requires_key": False,
    }
    assert "127.0.0.1" not in response.text
    assert "11434" not in response.text


def test_default_provider_can_be_local_ollama(api, fake_client, monkeypatch) -> None:
    monkeypatch.setenv("CHATBOT_DEFAULT_PROVIDER", "ollama")
    get_settings.cache_clear()

    response = api.post("/chat", json={"session_id": "u1", "message": "你好"})

    assert response.status_code == 200
    assert fake_client.completions.last_call["model"] == "deepseek-r1:8b"


def test_local_errors_are_clear_and_cloud_fallback_still_works(api) -> None:
    from tests.harness import FakeClient

    app.state.model_client = None
    app.state.model_clients = {
        "ollama": _BrokenClient(),
        "deepseek": FakeClient(("cloud-reply",)),
    }

    for path in ("/chat", "/agent"):
        response = api.post(
            path,
            json={"session_id": "u-fail", "message": "你好", "provider": "ollama"},
        )
        assert response.status_code == 503
        assert "本地 Ollama 服务不可用" in response.json()["detail"]

    assert api.get("/sessions").json()["sessions"] == []

    fallback = api.post(
        "/chat",
        json={"session_id": "u-cloud", "message": "你好", "provider": "deepseek"},
    )
    assert fallback.status_code == 200
    assert fallback.json()["reply"] == "cloud-reply"


def test_local_stream_returns_clear_503_when_ollama_unreachable(api, monkeypatch) -> None:
    monkeypatch.setenv("CHATBOT_OLLAMA_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("CHATBOT_OLLAMA_TIMEOUT", "2")
    get_settings.cache_clear()
    app.state.model_client = None
    app.state.model_clients = {}

    response = api.post(
        "/chat/stream",
        json={"session_id": "u-down", "message": "你好", "provider": "ollama"},
    )

    assert response.status_code == 503
    assert "本地 Ollama 服务不可用" in response.json()["detail"]
    assert "127.0.0.1" not in response.text
    assert api.get("/sessions").json()["sessions"] == []


def test_max_history_trims_context_but_keeps_full_database_history(
    api, fake_client, monkeypatch
) -> None:
    monkeypatch.setenv("CHATBOT_MAX_HISTORY", "1")
    get_settings.cache_clear()

    for index in range(1, 4):
        response = api.post(
            "/chat",
            json={
                "session_id": "long",
                "message": f"问题{index}",
                "provider": "ollama",
            },
        )
        assert response.status_code == 200

    sent = fake_client.completions.last_call["messages"]
    assert [item["role"] for item in sent] == ["system", "user", "assistant", "user"]
    assert sent[1]["content"] == "问题2"
    assert sent[2]["content"] == "你好，我是助手。"
    assert sent[3]["content"] == "问题3"

    history = api.get("/sessions/long/messages").json()["messages"]
    assert [item["content"] for item in history] == [
        "问题1",
        "你好，我是助手。",
        "问题2",
        "你好，我是助手。",
        "问题3",
        "你好，我是助手。",
    ]


def test_agent_history_is_trimmed(agent_api, fake_agent_client, monkeypatch) -> None:
    from tests.harness import completion, message

    monkeypatch.setenv("CHATBOT_MAX_HISTORY", "1")
    get_settings.cache_clear()
    fake_agent_client.completions.responses.extend(
        [
            completion(message(content='{"action": "final", "answer": "回答1"}')),
            completion(message(content='{"action": "final", "answer": "回答2"}')),
            completion(message(content='{"action": "final", "answer": "回答3"}')),
        ]
    )

    for index in range(1, 4):
        response = agent_api.post(
            "/agent",
            json={"session_id": "agent-long", "message": f"问{index}", "provider": "ollama"},
        )
        assert response.status_code == 200

    calls = fake_agent_client.completions.calls
    assert len(calls) == 3
    sent = calls[-1]["messages"]
    assert [item["role"] for item in sent] == ["system", "user", "assistant", "user"]
    assert "受约束 JSON" in sent[0]["content"]
    assert sent[1]["content"] == "问2"
    assert sent[2]["content"] == "回答2"
    assert sent[3]["content"] == "问3"
    # 本地 deepseek-r1 走受约束 JSON 适配器：不发送原生 tools，改用 response_format
    assert "tools" not in calls[-1]
    assert calls[-1]["response_format"]["type"] == "json_schema"


def test_local_agent_uses_constrained_json_tool_adapter(
    agent_api, fake_agent_client, fake_search
) -> None:
    import json

    from chatbot.repositories.search_repository import SearchResult
    from tests.harness import completion, message

    fake_search.results = [SearchResult("A", "https://a.example", "sa")]
    fake_agent_client.completions.responses.extend(
        [
            completion(
                message(
                    content=json.dumps(
                        {
                            "action": "tool",
                            "tool": "search_web",
                            "arguments": {"query": "MachineFX 本地模型", "count": 1},
                        },
                        ensure_ascii=False,
                    )
                )
            ),
            completion(
                message(
                    content=json.dumps(
                        {"action": "final", "answer": "根据搜索结果，MachineFX 支持本地 Ollama。"},
                        ensure_ascii=False,
                    )
                )
            ),
        ]
    )

    response = agent_api.post(
        "/agent",
        json={
            "session_id": "agent-json",
            "message": "查一下 MachineFX 本地模型",
            "provider": "ollama",
        },
    )

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["reply"] == "根据搜索结果，MachineFX 支持本地 Ollama。"
    assert data["steps"] == [{"type": "search", "query": "MachineFX 本地模型", "count": 1}]
    assert [item["url"] for item in data["sources"]] == ["https://a.example"]
    calls = fake_agent_client.completions.calls
    assert len(calls) == 2
    assert all("tools" not in call for call in calls)
    assert calls[0]["response_format"]["type"] == "json_schema"
    assert "受约束 JSON" in calls[0]["messages"][0]["content"]
    assert fake_search.calls == [("MachineFX 本地模型", 1)]


def test_qwen3_fallback_uses_native_tools(agent_api, fake_agent_client, monkeypatch) -> None:
    from tests.harness import completion, message

    monkeypatch.setenv("CHATBOT_OLLAMA_MODEL", "qwen3:8b")
    get_settings.cache_clear()
    fake_agent_client.completions.responses.append(
        completion(message(content="qwen3 原生工具路径"))
    )

    response = agent_api.post(
        "/agent",
        json={"session_id": "agent-qwen", "message": "你好", "provider": "ollama"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["reply"] == "qwen3 原生工具路径"
    call = fake_agent_client.completions.calls[0]
    assert "tools" in call
    assert "response_format" not in call
    assert "受约束 JSON" not in call["messages"][0]["content"]
