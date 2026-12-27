"""供应商注册表与模型客户端构造的纯逻辑测试（全部离线）。"""

from __future__ import annotations

import pytest

from chatbot.core.config import Settings
from chatbot.core.exceptions import ServiceUnavailableError, UnsupportedProviderError
from chatbot.llm.chat import create_client
from chatbot.llm.providers import (
    build_providers,
    provider_views,
    resolve_model,
    resolve_provider,
)


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {"api_key": "sk-deepseek", "_env_file": None}
    values.update(overrides)
    return Settings(**values)


def test_catalog_uses_config_and_keeps_fixed_order() -> None:
    settings = _settings(kimi_api_key="sk-kimi")

    providers = build_providers(settings)

    assert list(providers) == ["deepseek", "kimi", "glm", "qwen"]
    assert providers["kimi"].available is True
    assert providers["glm"].available is False
    assert providers["qwen"].label == "通义千问"
    views = provider_views(settings)
    assert [item["id"] for item in views] == ["deepseek", "kimi", "glm", "qwen"]
    assert views[0]["is_default"] is True
    assert "sk-deepseek" not in str(views)
    assert "api_key" not in views[0]


def test_unknown_provider_is_rejected_and_missing_key_is_503() -> None:
    settings = _settings()

    with pytest.raises(UnsupportedProviderError):
        resolve_provider(settings, "openai")
    with pytest.raises(ServiceUnavailableError):
        resolve_model(settings, "kimi")


def test_provider_lookup_is_case_insensitive_and_trims() -> None:
    settings = _settings(kimi_api_key="sk-kimi")

    assert resolve_provider(settings, "  KIMI  ").id == "kimi"


def test_injected_provider_client_wins_over_fallback() -> None:
    settings = _settings(glm_api_key="sk-glm")
    injected = object()

    provider, client = resolve_model(
        settings, "glm", client="fallback", clients={"glm": injected}
    )

    assert provider.id == "glm"
    assert client is injected


def test_create_client_uses_provider_endpoint_and_key(monkeypatch) -> None:
    captured: dict[str, object] = {}

    class FakeOpenAI:
        def __init__(self, **kwargs: object) -> None:
            captured.update(kwargs)

    monkeypatch.setattr("chatbot.llm.chat.OpenAI", FakeOpenAI)
    settings = _settings(
        kimi_api_key="sk-kimi",
        kimi_base_url="https://kimi.example/v1",
        kimi_model="kimi-test",
        model_timeout=12.5,
    )
    provider, client = resolve_model(settings, "kimi")

    created = create_client(provider, settings)

    assert client is None
    assert isinstance(created, FakeOpenAI)
    assert captured == {
        "api_key": "sk-kimi",
        "base_url": "https://kimi.example/v1",
        "timeout": 12.5,
    }


def test_runtime_override_wins_and_reports_key_source() -> None:
    settings = _settings(api_key="sk-env-deepseek", kimi_api_key="sk-env-kimi")

    providers = build_providers(
        settings,
        {"kimi": "sk-runtime-kimi", "glm": "sk-runtime-glm"},
    )

    assert providers["kimi"].api_key_value == "sk-runtime-kimi"
    assert providers["kimi"].key_source == "runtime"
    assert providers["glm"].available is True
    assert providers["glm"].key_source == "runtime"
    assert providers["deepseek"].key_source == "env"
    assert providers["qwen"].key_source is None

    views = {item["id"]: item for item in provider_views(settings, {"kimi": "sk-runtime-kimi"})}
    assert views["kimi"]["key_source"] == "runtime"
    assert views["kimi"]["available"] is True
    assert "sk-runtime" not in str(views)


def test_kimi_has_dedicated_temperature() -> None:
    settings = _settings(api_key="sk-deepseek", kimi_api_key="sk-kimi")

    providers = build_providers(settings)

    assert settings.temperature == 0.7
    assert settings.kimi_temperature == 1.0
    assert providers["kimi"].temperature == 1.0
    assert providers["deepseek"].temperature == 0.7
    assert providers["glm"].temperature == 0.7
    assert providers["qwen"].temperature == 0.7
