"""本地 Ollama 相关纯逻辑测试：历史裁剪、思考标签过滤、错误映射与就绪检查。"""

from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest
from openai import NotFoundError

from chatbot.core.config import Settings
from chatbot.core.exceptions import ModelCallError, ServiceUnavailableError
from chatbot.llm.chat import (
    ThinkTagFilter,
    describe_model_error,
    ensure_local_model_ready,
    stream_chat,
    strip_think_tags,
)
from chatbot.llm.history import trim_history
from chatbot.llm.providers import resolve_provider


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {"_env_file": None}
    values.update(overrides)
    return Settings(**values)


class _Response:
    def __init__(self, status_code: int = 200, payload: object = None) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> object:
        return self._payload


class _StreamCompletions:
    def __init__(self, chunks: list[object]) -> None:
        self._chunks = chunks
        self.kwargs: dict[str, object] | None = None

    def create(self, **kwargs: object):
        self.kwargs = kwargs
        return iter(self._chunks)


class _StreamClient:
    def __init__(self, chunks: list[object]) -> None:
        self.completions = _StreamCompletions(chunks)
        self.chat = SimpleNamespace(completions=self.completions)


def _delta(content: str | None = None, reasoning: str | None = None) -> SimpleNamespace:
    # 覆盖实际观察到的 Ollama `reasoning` 字段以及常见的 `reasoning_content` 变体
    delta = SimpleNamespace(
        content=content, reasoning=reasoning, reasoning_content=reasoning
    )
    return SimpleNamespace(
        choices=[SimpleNamespace(delta=delta)]
    )


def test_trim_history_keeps_last_rounds_and_does_not_mutate() -> None:
    history = [
        {"role": "user", "content": "u1"},
        {"role": "assistant", "content": "a1"},
        {"role": "user", "content": "u2"},
        {"role": "assistant", "content": "a2"},
        {"role": "user", "content": "u3"},
        {"role": "assistant", "content": "a3"},
    ]
    original = [dict(item) for item in history]

    assert trim_history(history, 1) == [
        {"role": "user", "content": "u3"},
        {"role": "assistant", "content": "a3"},
    ]
    assert trim_history(history, 2) == history[2:]
    assert trim_history(history, 20) == history
    assert trim_history(history, 0) == []
    assert history == original

    # 一轮里有多条 assistant / tool 消息时整轮保留
    grouped = [
        {"role": "user", "content": "u1"},
        {"role": "assistant", "content": ""},
        {"role": "tool", "tool_call_id": "1", "content": "t1"},
        {"role": "assistant", "content": "a1"},
        {"role": "user", "content": "u2"},
        {"role": "assistant", "content": "a2"},
    ]
    assert trim_history(grouped, 1) == grouped[-2:]


def test_think_tag_filter_handles_plain_text_and_split_tags() -> None:
    plain = ThinkTagFilter()
    assert plain.feed("1 < 2") == "1 < 2"
    assert plain.flush() == ""

    split = ThinkTagFilter()
    chunks = ["<thi", "nk>思考", "内容</th", "ink>最终", "答案"]
    output = "".join(split.feed(chunk) for chunk in chunks) + split.flush()
    assert output == "最终答案"


def test_think_tag_filter_drops_unclosed_thinking() -> None:
    filter_ = ThinkTagFilter()
    output = filter_.feed("<think>只想了开头") + filter_.feed("还没结束")
    output += filter_.flush()
    assert output == ""


def test_strip_think_tags_for_non_stream_reply() -> None:
    assert strip_think_tags("前<think>草稿</think>后") == "前后"
    assert strip_think_tags("<think>未闭合") == ""
    assert strip_think_tags("正常答案") == "正常答案"
    assert strip_think_tags("答案</think>") == "答案"


def test_stream_chat_filters_local_think_and_ignores_reasoning_fields() -> None:
    settings = _settings()
    provider = resolve_provider(settings, "ollama")
    client = _StreamClient(
        [
            _delta(content="<think>先想", reasoning="不应显示"),
            _delta(content=None, reasoning="也不应显示"),
            _delta(content="一想</think>最终"),
            _delta(content="答案"),
            SimpleNamespace(choices=[]),
        ]
    )

    chunks = list(stream_chat([], provider=provider, settings=settings, client=client))

    assert chunks == ["最终", "答案"]
    assert client.completions.kwargs is not None
    assert client.completions.kwargs["model"] == "deepseek-r1:8b"


def test_stream_chat_keeps_cloud_content_untouched() -> None:
    settings = _settings(api_key="sk-test")
    provider = resolve_provider(settings, "deepseek")
    client = _StreamClient([_delta(content="<think>a</think>b")])

    chunks = list(stream_chat([], provider=provider, settings=settings, client=client))

    assert chunks == ["<think>a</think>b"]


def test_describe_model_error_maps_local_and_cloud_failures() -> None:
    settings = _settings(api_key="sk-test")
    local = resolve_provider(settings, "ollama")
    cloud = resolve_provider(settings, "deepseek")

    connection = describe_model_error(local, ConnectionError("refused"))
    assert isinstance(connection, ServiceUnavailableError)
    assert "本地 Ollama 服务不可用" in connection.message

    generic = describe_model_error(local, RuntimeError("boom"))
    assert isinstance(generic, ModelCallError)
    assert generic.message == "本地 Ollama 调用失败：RuntimeError"

    cloud_error = describe_model_error(cloud, RuntimeError("boom"))
    assert isinstance(cloud_error, ModelCallError)
    assert cloud_error.message == "模型调用失败：RuntimeError"

    request = httpx.Request("POST", "http://127.0.0.1:11434/v1/chat/completions")
    response = httpx.Response(404, request=request)
    not_found = NotFoundError("model not found", response=response, body=None)
    missing = describe_model_error(local, not_found)
    assert isinstance(missing, ServiceUnavailableError)
    assert "ollama pull deepseek-r1:8b" in missing.message


def test_ensure_local_model_ready_checks_models_endpoint(monkeypatch) -> None:
    settings = _settings()
    provider = resolve_provider(settings, "ollama")
    calls: list[tuple[str, dict[str, object]]] = []

    def fake_get(url: str, **kwargs: object) -> _Response:
        calls.append((url, dict(kwargs)))
        return _Response(200, {"data": [{"id": "deepseek-r1:8b"}]})

    monkeypatch.setattr("chatbot.llm.chat.httpx.get", fake_get)

    ensure_local_model_ready(provider, settings)

    assert calls == [
        ("http://127.0.0.1:11434/v1/models", {"timeout": 5.0, "trust_env": False})
    ]


def test_ensure_local_model_ready_reports_missing_model(monkeypatch) -> None:
    settings = _settings()
    provider = resolve_provider(settings, "ollama")
    monkeypatch.setattr(
        "chatbot.llm.chat.httpx.get",
        lambda url, **kwargs: _Response(200, {"data": [{"id": "qwen3:8b"}]}),
    )

    with pytest.raises(ServiceUnavailableError) as excinfo:
        ensure_local_model_ready(provider, settings)

    assert "ollama pull deepseek-r1:8b" in excinfo.value.message


def test_ensure_local_model_ready_reports_connection_failure(monkeypatch) -> None:
    settings = _settings()
    provider = resolve_provider(settings, "ollama")

    def fail(url: str, **kwargs: object) -> _Response:
        raise httpx.ConnectError("refused")

    monkeypatch.setattr("chatbot.llm.chat.httpx.get", fail)

    with pytest.raises(ServiceUnavailableError) as excinfo:
        ensure_local_model_ready(provider, settings)

    assert "本地 Ollama 服务不可用" in excinfo.value.message


def test_ensure_local_model_ready_skips_cloud_providers(monkeypatch) -> None:
    settings = _settings(api_key="sk-test")
    provider = resolve_provider(settings, "deepseek")

    def fail(url: str, **kwargs: object) -> _Response:
        raise AssertionError("云端供应商不应调用本地就绪检查")

    monkeypatch.setattr("chatbot.llm.chat.httpx.get", fail)

    ensure_local_model_ready(provider, settings)
