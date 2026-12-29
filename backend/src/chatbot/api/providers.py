"""模型供应商目录与密钥管理。

- GET /providers：只返回展示名、模型、可用性与 Key 来源，不含任何密钥；
- PUT/DELETE /providers/{id}/key 只写：由单账号登录门禁保护（整个路由已要求
  登录 + CSRF 校验），不再使用单独的 X-Admin-Token 口令。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ..core.config import Settings, get_settings
from ..core.exceptions import (
    EmptyFieldError,
    ProviderKeyNotSupportedError,
)
from ..llm.key_store import FileProviderKeyStore
from ..llm.providers import provider_views, resolve_provider
from ..models.schemas import ProviderInfo, ProviderKeyRequest, ProvidersResponse
from .deps import get_provider_key_store, get_provider_keys

router = APIRouter(tags=["模型"])


def _catalog(settings: Settings, key_overrides: dict[str, str]) -> ProvidersResponse:
    return ProvidersResponse(
        default_provider=settings.default_provider,
        providers=[ProviderInfo(**item) for item in provider_views(settings, key_overrides)],
    )


def _clean_api_key(raw: str) -> str:
    key = raw.strip()
    if not key:
        raise EmptyFieldError("API Key 不能为空")
    if any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in key):
        raise EmptyFieldError("API Key 不能包含空白或控制字符")
    return key


def _ensure_key_supported(provider) -> None:
    """本地供应商不需要 Key：保存/清除都明确拒绝，避免前端误以为 Key 生效。"""
    if not provider.requires_key:
        raise ProviderKeyNotSupportedError(
            f"{provider.label} 无需 API Key，不能保存或清除密钥"
        )


@router.get("/providers", response_model=ProvidersResponse, summary="模型供应商与可用状态")
def list_providers(
    settings: Settings = Depends(get_settings),
    provider_keys: dict[str, str] = Depends(get_provider_keys),
) -> ProvidersResponse:
    return _catalog(settings, provider_keys)


@router.put(
    "/providers/{provider_id}/key",
    response_model=ProvidersResponse,
    summary="保存供应商 API Key（只写不回显）",
)
def save_provider_key(
    provider_id: str,
    payload: ProviderKeyRequest,
    settings: Settings = Depends(get_settings),
    store: FileProviderKeyStore = Depends(get_provider_key_store),
) -> ProvidersResponse:
    provider = resolve_provider(settings, provider_id)
    _ensure_key_supported(provider)
    store.set(provider.id, _clean_api_key(payload.api_key))
    return _catalog(settings, store.keys())


@router.delete(
    "/providers/{provider_id}/key",
    response_model=ProvidersResponse,
    summary="清除前端保存的供应商 API Key（回退到环境变量）",
)
def clear_provider_key(
    provider_id: str,
    settings: Settings = Depends(get_settings),
    store: FileProviderKeyStore = Depends(get_provider_key_store),
) -> ProvidersResponse:
    provider = resolve_provider(settings, provider_id)
    _ensure_key_supported(provider)
    store.delete(provider.id)
    return _catalog(settings, store.keys())
