"""Offline tests for configuration parsing and secret handling."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from chatbot.core.config import get_settings

ENV_NAMES = (
    "CHATBOT_API_KEY",
    "CHATBOT_BASE_URL",
    "CHATBOT_MODEL",
    "CHATBOT_TEMPERATURE",
    "CHATBOT_MAX_HISTORY",
    "CHATBOT_DB_PATH",
    "CHATBOT_DEFAULT_PROVIDER",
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
def isolated_settings(monkeypatch, tmp_path):
    """Keep tests away from the real .env file and the lru_cache."""
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_defaults_and_secret_masking(monkeypatch):
    monkeypatch.setenv("CHATBOT_API_KEY", "sk-test")

    settings = get_settings()

    assert settings.model == "deepseek-chat"
    assert settings.base_url == "https://api.deepseek.com"
    assert settings.temperature == 0.7
    assert settings.max_history == 20
    assert settings.db_path == "chat.db"
    assert "sk-test" not in str(settings)
    assert "sk-test" not in repr(settings)
    assert settings.api_key.get_secret_value() == "sk-test"


def test_temperature_out_of_range_raises(monkeypatch):
    monkeypatch.setenv("CHATBOT_API_KEY", "sk-test")
    monkeypatch.setenv("CHATBOT_TEMPERATURE", "5")

    with pytest.raises(ValidationError):
        get_settings()


def test_deepseek_key_is_optional():
    settings = get_settings()

    assert settings.api_key is None
    assert settings.api_key_value == ""


def test_new_provider_defaults_and_default_provider_parsing(monkeypatch):
    monkeypatch.setenv("CHATBOT_KIMI_API_KEY", "sk-kimi")
    monkeypatch.setenv("CHATBOT_DEFAULT_PROVIDER", "  KIMI ")

    settings = get_settings()

    assert settings.default_provider == "kimi"
    assert settings.kimi_api_key.get_secret_value() == "sk-kimi"
    assert settings.kimi_base_url == "https://api.moonshot.cn/v1"
    assert settings.kimi_model == "kimi-k3.1-pro"
    assert settings.kimi_temperature == 1.0
    assert settings.glm_model == "glm-5.4"
    assert settings.qwen_model == "qwen-plus"
    assert settings.ollama_base_url == "http://127.0.0.1:11434/v1"
    assert settings.ollama_model == "deepseek-r1:8b"
    assert settings.ollama_timeout == 180.0
    assert settings.ollama_tool_mode == "auto"
    assert "sk-kimi" not in str(settings)
    assert "sk-kimi" not in repr(settings)


def test_invalid_default_provider_raises(monkeypatch):
    monkeypatch.setenv("CHATBOT_DEFAULT_PROVIDER", "openai")

    with pytest.raises(ValidationError):
        get_settings()


def test_kimi_temperature_can_be_overridden(monkeypatch):
    monkeypatch.setenv("CHATBOT_KIMI_TEMPERATURE", "0.5")

    assert get_settings().kimi_temperature == 0.5


def test_ollama_default_provider_and_settings_can_be_overridden(monkeypatch):
    monkeypatch.setenv("CHATBOT_DEFAULT_PROVIDER", "ollama")
    monkeypatch.setenv("CHATBOT_OLLAMA_BASE_URL", "http://127.0.0.1:19434/v1")
    monkeypatch.setenv("CHATBOT_OLLAMA_MODEL", "qwen3:8b")
    monkeypatch.setenv("CHATBOT_OLLAMA_TIMEOUT", "120")

    settings = get_settings()

    assert settings.default_provider == "ollama"
    assert settings.ollama_base_url == "http://127.0.0.1:19434/v1"
    assert settings.ollama_model == "qwen3:8b"
    assert settings.ollama_timeout == 120.0


def test_ollama_tool_mode_override_and_validation(monkeypatch):
    monkeypatch.setenv("CHATBOT_OLLAMA_TOOL_MODE", " JSON ")
    assert get_settings().ollama_tool_mode == "json"
    get_settings.cache_clear()

    monkeypatch.setenv("CHATBOT_OLLAMA_TOOL_MODE", "native")
    assert get_settings().ollama_tool_mode == "native"


def test_invalid_ollama_tool_mode_raises(monkeypatch):
    monkeypatch.setenv("CHATBOT_OLLAMA_TOOL_MODE", "unknown")

    with pytest.raises(ValidationError):
        get_settings()


def test_auth_gate_defaults():
    settings = get_settings()

    assert settings.auth_scrypt_n == 65536
    assert settings.auth_idle_minutes == 720
    assert settings.auth_max_age_days == 7
    assert settings.auth_cookie_secure is None  # 按请求协议自动判断
    assert settings.login_max_attempts == 5
    assert settings.login_window_seconds == 900


def test_auth_gate_overrides_and_validation(monkeypatch):
    monkeypatch.setenv("CHATBOT_AUTH_SCRYPT_N", "2048")
    monkeypatch.setenv("CHATBOT_AUTH_IDLE_MINUTES", "30")
    monkeypatch.setenv("CHATBOT_AUTH_MAX_AGE_DAYS", "2")
    monkeypatch.setenv("CHATBOT_AUTH_COOKIE_SECURE", "true")
    monkeypatch.setenv("CHATBOT_LOGIN_MAX_ATTEMPTS", "3")
    monkeypatch.setenv("CHATBOT_LOGIN_WINDOW_SECONDS", "60")

    settings = get_settings()
    assert settings.auth_scrypt_n == 2048
    assert settings.auth_idle_minutes == 30
    assert settings.auth_max_age_days == 2
    assert settings.auth_cookie_secure is True
    assert settings.login_max_attempts == 3
    assert settings.login_window_seconds == 60

    monkeypatch.setenv("CHATBOT_AUTH_COOKIE_SECURE", "")
    get_settings.cache_clear()
    assert get_settings().auth_cookie_secure is None

    monkeypatch.setenv("CHATBOT_AUTH_SCRYPT_N", "100000")  # 非 2 的幂
    get_settings.cache_clear()
    with pytest.raises(ValidationError):
        get_settings()

    monkeypatch.setenv("CHATBOT_AUTH_SCRYPT_N", "1024")
    monkeypatch.setenv("CHATBOT_AUTH_MAX_AGE_DAYS", "0")
    get_settings.cache_clear()
    with pytest.raises(ValidationError):
        get_settings()
