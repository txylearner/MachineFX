"""模型供应商注册表：把 Settings 与运行时 Key 覆盖归一成 Provider。

供应商 ID 是白名单：前端只传 id，base_url、模型名和 Key 全部由服务端决定，
这样既能避免把密钥带出服务端，也避免客户端指定任意 URL 造成 SSRF。
Key 的优先级：前端保存的运行时 Key > 环境变量（.env）；两者都没有则不可用。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import SecretStr

from ..core.config import LOCAL_PROVIDER_IDS, PROVIDER_IDS, Settings
from ..core.exceptions import ServiceUnavailableError, UnsupportedProviderError


@dataclass(frozen=True)
class Provider:
    """一个可调用的模型供应商（ID、展示名、默认模型与连接配置）。"""

    id: str
    label: str
    model: str
    base_url: str
    api_key: SecretStr | None = field(default=None, repr=False)
    key_source: str | None = None  # "runtime"（前端保存）/ "env"（环境变量）/ None
    temperature: float = 0.7
    # 本地供应商（如 Ollama）不需要 API Key；云端供应商仍要求 Key 非空
    requires_key: bool = True

    @property
    def api_key_value(self) -> str:
        return self.api_key.get_secret_value() if self.api_key else ""

    @property
    def available(self) -> bool:
        """模型名与地址必填；云端供应商还要求 Key 非空，本地供应商免 Key。"""
        if not (self.model.strip() and self.base_url.strip()):
            return False
        if self.requires_key:
            return bool(self.api_key_value.strip())
        return True

    def public_view(self, *, is_default: bool) -> dict[str, Any]:
        """给前端的选择项：只暴露展示信息与 Key 来源，绝不包含 Key/地址。"""
        return {
            "id": self.id,
            "label": self.label,
            "model": self.model,
            "available": self.available,
            "is_default": is_default,
            "key_source": self.key_source,
            "requires_key": self.requires_key,
        }


def _select_key(
    env_key: SecretStr | None, override: str | None
) -> tuple[SecretStr | None, str | None]:
    """运行时覆盖优先，其次环境变量；返回 (Key, 来源)。"""
    if override is not None and override.strip():
        return SecretStr(override.strip()), "runtime"
    if env_key is not None and env_key.get_secret_value().strip():
        return env_key, "env"
    return env_key, None


def build_providers(
    settings: Settings, key_overrides: Mapping[str, str] | None = None
) -> dict[str, Provider]:
    """按固定顺序构建供应商表；客户端只能从 PROVIDER_IDS 中选择。"""
    overrides = key_overrides or {}
    specs = (
        (
            "deepseek",
            "DeepSeek",
            settings.model,
            settings.base_url,
            settings.api_key,
            settings.temperature,
        ),
        (
            "kimi",
            "Kimi",
            settings.kimi_model,
            settings.kimi_base_url,
            settings.kimi_api_key,
            settings.kimi_temperature,
        ),
        (
            "glm",
            "智谱 GLM",
            settings.glm_model,
            settings.glm_base_url,
            settings.glm_api_key,
            settings.temperature,
        ),
        (
            "qwen",
            "通义千问",
            settings.qwen_model,
            settings.qwen_base_url,
            settings.qwen_api_key,
            settings.temperature,
        ),
        (
            "ollama",
            "本地 Ollama",
            settings.ollama_model,
            settings.ollama_base_url,
            None,
            settings.temperature,
        ),
    )
    providers: dict[str, Provider] = {}
    for provider_id, label, model, base_url, env_key, temperature in specs:
        if provider_id in LOCAL_PROVIDER_IDS:
            # 本地供应商无 Key：忽略任何运行时/环境变量 Key 覆盖，避免误显示 Key 来源
            key, source = None, None
        else:
            key, source = _select_key(env_key, overrides.get(provider_id))
        providers[provider_id] = Provider(
            provider_id,
            label,
            model,
            base_url,
            key,
            source,
            temperature,
            requires_key=provider_id not in LOCAL_PROVIDER_IDS,
        )
    return {provider_id: providers[provider_id] for provider_id in PROVIDER_IDS}


def resolve_provider(
    settings: Settings,
    provider_id: str | None = None,
    *,
    key_overrides: Mapping[str, str] | None = None,
) -> Provider:
    """按 ID 查供应商；不传或传空串时用服务端默认供应商。"""
    key = (provider_id or "").strip().lower() or settings.default_provider
    provider = build_providers(settings, key_overrides).get(key)
    if provider is None:
        raise UnsupportedProviderError(f"不支持的模型供应商：{key}")
    return provider


def resolve_model(
    settings: Settings,
    provider_id: str | None = None,
    *,
    key_overrides: Mapping[str, str] | None = None,
    client: Any | None = None,
    clients: Mapping[str, Any] | None = None,
) -> tuple[Provider, Any | None]:
    """校验供应商可用性并选出本次调用的客户端。

    clients 是按 provider id 注入的客户端表（测试用）；没有命中时退回单客户端
    参数，仍没有则由 llm/chat.py 按 Provider 现建真实客户端。
    """
    provider = resolve_provider(settings, provider_id, key_overrides=key_overrides)
    if not provider.available:
        if not provider.requires_key:
            raise ServiceUnavailableError(
                f"{provider.label} 未配置模型名或服务地址，请检查服务端配置"
            )
        raise ServiceUnavailableError(f"未配置 {provider.label} 的 API Key")
    if clients and provider.id in clients:
        client = clients[provider.id]
    return provider, client


def provider_views(
    settings: Settings, key_overrides: Mapping[str, str] | None = None
) -> list[dict[str, Any]]:
    """前端选择器用的供应商列表（含未配置项，供界面置灰显示）。"""
    return [
        provider.public_view(is_default=provider_id == settings.default_provider)
        for provider_id, provider in build_providers(settings, key_overrides).items()
    ]
