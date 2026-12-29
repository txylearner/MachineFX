"""单账号登录门禁接口：状态、登录、当前会话、退出、修改密码。

- `GET /auth/status` 与 `POST /auth/login` 公开（否则无法登录）；
- `GET /auth/me`、`POST /auth/logout`、`POST /auth/change-password` 必须已登录；
- 退出与改密必须携带 X-CSRF-Token；登录接口用 JSON + 登录限流保护；
- 本模块刻意不提供注册、账号列表、创建账号或重置他人密码的 HTTP 接口。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from ..core.config import Settings, get_settings
from ..core.exceptions import (
    InvalidPasswordError,
    ServiceUnavailableError,
    TooManyRequestsError,
    UnauthorizedError,
)
from ..models.auth_schemas import (
    AuthStateResponse,
    AuthStatusResponse,
    ChangePasswordRequest,
    ChangePasswordResponse,
    LoginRequest,
    LogoutResponse,
)
from ..services.auth_service import (
    SESSION_COOKIE_NAME,
    AuthContext,
    AuthService,
    LoginResult,
    LoginThrottle,
)
from .deps import (
    get_auth_service,
    get_login_throttle,
    require_auth,
    require_csrf,
)

router = APIRouter(tags=["登录"])


def _cookie_is_secure(request: Request, settings: Settings) -> bool:
    """显式配置优先；留空时按当前请求是否 HTTPS 自动判断（Caddy 反代下为 https）。"""
    if settings.auth_cookie_secure is not None:
        return settings.auth_cookie_secure
    return request.url.scheme == "https"


def _set_session_cookie(
    response: Response, request: Request, settings: Settings, result: LoginResult
) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=result.token,
        max_age=result.max_age_seconds,
        path="/",
        secure=_cookie_is_secure(request, settings),
        httponly=True,
        samesite="lax",
    )


def _clear_session_cookie(
    response: Response, request: Request, settings: Settings
) -> None:
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        secure=_cookie_is_secure(request, settings),
        httponly=True,
        samesite="lax",
    )


@router.get("/auth/status", response_model=AuthStatusResponse, summary="登录门禁是否已初始化")
def auth_status(service: AuthService = Depends(get_auth_service)) -> AuthStatusResponse:
    """只返回是否已创建唯一账号；不暴露用户名、密码或任何配置。"""
    return AuthStatusResponse(initialized=service.is_initialized())


@router.post("/auth/login", response_model=AuthStateResponse, summary="登录")
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    service: AuthService = Depends(get_auth_service),
    throttle: LoginThrottle = Depends(get_login_throttle),
    settings: Settings = Depends(get_settings),
) -> AuthStateResponse:
    if not service.is_initialized():
        raise ServiceUnavailableError(
            "尚未初始化登录账号：请在服务器上按部署说明运行账号初始化命令"
        )
    client_key = request.client.host if request.client else "unknown"
    allowed, wait_seconds = throttle.begin(client_key)
    if not allowed:
        raise TooManyRequestsError(
            "登录尝试过于频繁，请稍后再试",
            headers={"Retry-After": str(wait_seconds)},
        )
    try:
        result = service.authenticate(payload.username, payload.password)
    except Exception:
        # 非凭据类异常（如数据库故障）不计入失败次数，归还原预占名额。
        throttle.release(client_key)
        raise
    if result is None:
        # begin() 已预占名额；失败保持占用，不能再次计数（否则一次失败算两次）。
        raise UnauthorizedError("用户名或密码不正确")
    throttle.reset(client_key)
    # 同一浏览器重新登录时，作废旧 Cookie 对应的会话，避免残留
    old_token = request.cookies.get(SESSION_COOKIE_NAME)
    if old_token:
        service.revoke_token(old_token)
    _set_session_cookie(response, request, settings, result)
    return AuthStateResponse(username=result.username, csrf_token=result.csrf_token)


@router.get("/auth/me", response_model=AuthStateResponse, summary="当前登录账号与 CSRF 令牌")
def auth_me(auth: AuthContext = Depends(require_auth)) -> AuthStateResponse:
    return AuthStateResponse(username=auth.username, csrf_token=auth.csrf_token)


@router.post("/auth/logout", response_model=LogoutResponse, summary="退出登录")
def logout(
    request: Request,
    response: Response,
    auth: AuthContext = Depends(require_auth),
    _: None = Depends(require_csrf),
    service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
) -> LogoutResponse:
    service.revoke_session(auth.token_hash)
    _clear_session_cookie(response, request, settings)
    return LogoutResponse()


@router.post(
    "/auth/change-password",
    response_model=ChangePasswordResponse,
    summary="修改密码并撤销全部登录会话",
)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    auth: AuthContext = Depends(require_auth),
    _: None = Depends(require_csrf),
    service: AuthService = Depends(get_auth_service),
    throttle: LoginThrottle = Depends(get_login_throttle),
    settings: Settings = Depends(get_settings),
) -> ChangePasswordResponse:
    # 已登录会话若被他人临时拿到，也不能无限试探“当前密码”；与登录限流分开计数。
    client_key = "change-password:" + (request.client.host if request.client else "unknown")
    allowed, wait_seconds = throttle.begin(client_key)
    if not allowed:
        raise TooManyRequestsError(
            "密码修改尝试过于频繁，请稍后再试",
            headers={"Retry-After": str(wait_seconds)},
        )
    try:
        service.change_password(payload.current_password, payload.new_password)
    except InvalidPasswordError:
        # 预占名额保留为一次失败。
        raise
    except Exception:
        # 密码策略错误/服务故障不占用失败额度。
        throttle.release(client_key)
        raise
    throttle.reset(client_key)
    _clear_session_cookie(response, request, settings)
    return ChangePasswordResponse()
