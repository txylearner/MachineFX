"""路由依赖：把仓库、模型客户端、Service 组装好交给路由。

依赖集中在这里，测试时只要替换 app.state 里的对象，
路由和业务代码一行都不用改。
"""

from __future__ import annotations

import secrets
from typing import Any

from fastapi import Depends, Request

from ..core.config import get_settings
from ..core.exceptions import ForbiddenError, UnauthorizedError
from ..llm.key_store import FileProviderKeyStore
from ..llm.providers import resolve_provider
from ..repositories.auth_repository import SQLiteAuthRepository
from ..repositories.file_repository import SQLiteFileRepository
from ..repositories.project_repository import SQLiteProjectRepository
from ..repositories.search_repository import (
    DeepSeekSearchRepository,
    SearchRepository,
)
from ..repositories.session_repository import SessionRepository
from ..services.agent_service import AgentService
from ..services.auth_service import (
    CSRF_HEADER_NAME,
    SESSION_COOKIE_NAME,
    AuthContext,
    AuthService,
    LoginThrottle,
)
from ..services.chat_service import ChatService
from ..services.file_service import FileService
from ..services.project_service import ProjectService
from ..services.skill_service import SkillService
from ..services.study_service import StudyService

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def get_auth_service(request: Request) -> AuthService:
    """单账号认证服务；lifespan 已初始化，直接调用时兜底创建。"""
    service = getattr(request.app.state, "auth_service", None)
    if service is None:
        settings = get_settings()
        service = AuthService(SQLiteAuthRepository(settings.db_path), settings)
        request.app.state.auth_service = service
    return service


def get_login_throttle(request: Request) -> LoginThrottle:
    """登录失败限流器（单进程内存）；测试可以替换 app.state 里的实例。"""
    throttle = getattr(request.app.state, "login_throttle", None)
    if throttle is None:
        settings = get_settings()
        throttle = LoginThrottle(
            settings.login_max_attempts, settings.login_window_seconds
        )
        request.app.state.login_throttle = throttle
    return throttle


def require_auth(
    request: Request,
    service: AuthService = Depends(get_auth_service),
) -> AuthContext:
    """校验登录 Cookie；未登录、过期或被撤销统一返回 401。"""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    context = service.validate_session(token) if token else None
    if context is None:
        raise UnauthorizedError("未登录或登录已过期，请重新登录")
    return context


def require_csrf(
    request: Request,
    auth: AuthContext = Depends(require_auth),
) -> None:
    """写操作必须携带与会话绑定的 X-CSRF-Token，GET/HEAD/OPTIONS 放行。"""
    if request.method.upper() in SAFE_METHODS:
        return
    provided = request.headers.get(CSRF_HEADER_NAME, "").strip()
    if not provided or not secrets.compare_digest(provided, auth.csrf_token):
        raise ForbiddenError("CSRF 校验失败，请刷新页面后重试")


def get_repository(request: Request) -> SessionRepository:
    """取出当前应用的会话仓库（由 lifespan 初始化）。"""
    repository = request.app.state.repository
    if repository is None:  # pragma: no cover - 正常启动不会发生
        raise RuntimeError("会话仓库尚未初始化")
    return repository


def get_model_client(request: Request):
    """取出可注入的模型客户端；生产环境是 None，由 llm 模块现建。"""
    return request.app.state.model_client


def get_model_clients(request: Request) -> dict[str, Any]:
    """按供应商 ID 注入的测试客户端表；生产环境为空，由 llm 模块现建。"""
    return getattr(request.app.state, "model_clients", None) or {}


def get_provider_key_store(request: Request) -> FileProviderKeyStore:
    """取运行时密钥存储；lifespan 已初始化，直接调用时兜底创建。"""
    store = getattr(request.app.state, "provider_key_store", None)
    if store is None:
        store = FileProviderKeyStore(get_settings().provider_keys_path)
        request.app.state.provider_key_store = store
    return store


def get_provider_keys(request: Request) -> dict[str, str]:
    """本次请求使用的运行时 Key 覆盖表（只读快照）。"""
    return get_provider_key_store(request).keys()


def get_file_service(request: Request) -> FileService:
    """文件服务：由 lifespan 初始化，直接调用时兜底创建。"""
    service = getattr(request.app.state, "file_service", None)
    if service is None:
        settings = get_settings()
        service = FileService(SQLiteFileRepository(settings.db_path), settings)
        request.app.state.file_service = service
    return service


def get_chat_service(
    repository: SessionRepository = Depends(get_repository),
    client=Depends(get_model_client),
    clients=Depends(get_model_clients),
    provider_keys=Depends(get_provider_keys),
    files: FileService = Depends(get_file_service),
) -> ChatService:
    return ChatService(
        repository,
        get_settings(),
        client=client,
        clients=clients,
        provider_keys=provider_keys,
        files=files,
    )


def get_study_service(
    client=Depends(get_model_client),
    clients=Depends(get_model_clients),
    provider_keys=Depends(get_provider_keys),
) -> StudyService:
    return StudyService(
        get_settings(), client=client, clients=clients, provider_keys=provider_keys
    )


def get_search_repository(
    request: Request,
    provider_keys: dict[str, str] = Depends(get_provider_keys),
) -> SearchRepository:
    """搜索仓库：测试里用 app.dependency_overrides 换成返回固定结果的替身。

    不在 app.state 缓存默认仓库：前端改了 DeepSeek 的运行时 Key 后，
    下一次 Agent 搜索必须立即用上新 Key。
    """
    repository = getattr(request.app.state, "search_repository", None)
    if repository is not None:
        return repository
    settings = get_settings()
    provider = resolve_provider(settings, "deepseek", key_overrides=provider_keys)
    return DeepSeekSearchRepository(
        provider.api_key_value,
        url=settings.search_url,
        timeout=settings.search_timeout,
    )


def get_agent_service(
    repository: SessionRepository = Depends(get_repository),
    client=Depends(get_model_client),
    clients=Depends(get_model_clients),
    search: SearchRepository = Depends(get_search_repository),
    provider_keys=Depends(get_provider_keys),
    files: FileService = Depends(get_file_service),
) -> AgentService:
    return AgentService(
        repository,
        get_settings(),
        client=client,
        search=search,
        clients=clients,
        provider_keys=provider_keys,
        files=files,
    )


def get_project_repository(request: Request) -> SQLiteProjectRepository:
    """项目/运行记录仓库；lifespan 已初始化，直接调用时兜底创建。"""
    repository = getattr(request.app.state, "project_repository", None)
    if repository is None:
        repository = SQLiteProjectRepository(get_settings().db_path)
        request.app.state.project_repository = repository
    return repository


def get_skill_service(request: Request) -> SkillService:
    """内置 Skill 目录服务；启动时加载并校验，失败会显式报错。"""
    service = getattr(request.app.state, "skill_service", None)
    if service is None:
        service = SkillService()
        request.app.state.skill_service = service
    return service


def get_project_service(
    projects: SQLiteProjectRepository = Depends(get_project_repository),
    files: FileService = Depends(get_file_service),
    skills: SkillService = Depends(get_skill_service),
    agent: AgentService = Depends(get_agent_service),
) -> ProjectService:
    return ProjectService(projects, files, skills, agent, get_settings())
