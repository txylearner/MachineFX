"""模型供应商目录与密钥管理。

- GET /providers 公开：只返回展示名、模型、可用性与 Key 来源，不含任何密钥；
- PUT/DELETE /providers/{id}/key 只写：必须配置 CHATBOT_ADMIN_TOKEN 并携带
  X-Admin-Token 请求头，防止公网任意访客覆盖或清空服务端密钥。
"""

from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, Request

from ..core.config import Settings, get_settings
from ..core.exceptions import (
    EmptyFieldError,
    ForbiddenError,
    ProviderKeyNotSupportedError,
    UnauthorizedError,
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
        admin_required=bool(settings.admin_token_value.strip()),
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


def require_key_admin(
    request: Request, settings: Settings = Depends(get_settings)
) -> None:
    """密钥写入保护：未配置管理员口令则锁定；配置后必须带正确的 X-Admin-Token。"""
    expected = settings.admin_token_value.strip()
    if not expected:
        raise ForbiddenError(
            "未配置管理员口令：请先在服务端 .env 设置 CHATBOT_ADMIN_TOKEN"
        )
    provided = request.headers.get("X-Admin-Token", "").strip()
    if not provided or not secrets.compare_digest(
        provided.encode("utf-8"), expected.encode("utf-8")
    ):
        raise UnauthorizedError("管理员口令不正确")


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
    _: None = Depends(require_key_admin),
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
    _: None = Depends(require_key_admin),
    settings: Settings = Depends(get_settings),
    store: FileProviderKeyStore = Depends(get_provider_key_store),
) -> ProvidersResponse:
    provider = resolve_provider(settings, provider_id)
    _ensure_key_supported(provider)
    store.delete(provider.id)
    return _catalog(settings, store.keys())
