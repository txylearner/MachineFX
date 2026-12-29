"""应用装配：创建 FastAPI、注册路由与异常处理、挂载前端页面。

这个文件只做“组装”，不含业务逻辑：
    api/            路由
    services/       业务
    repositories/   存储
    llm/            模型调用
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .api.deps import require_auth
from .api.router import router as api_router
from .api.projects import router as projects_router
from .api.skills import router as skills_router
from .core.body_limit import BodySizeLimitMiddleware
from .core.config import get_settings
from .core.exceptions import ChatbotError
from .llm.key_store import FileProviderKeyStore
from .repositories.auth_repository import SQLiteAuthRepository
from .repositories.file_repository import SQLiteFileRepository
from .repositories.project_repository import SQLiteProjectRepository
from .repositories.session_repository import SQLiteSessionRepository
from .services.auth_service import AuthService, LoginThrottle
from .services.file_service import FileService
from .services.skill_service import SkillService

STATIC_DIR = Path(__file__).resolve().parent / "static"
# 仓库根 = backend/src/chatbot/app.py 往上四层；Vue 构建产物在 frontend/dist
FRONTEND_DIST = Path(__file__).resolve().parents[3] / "frontend" / "dist"


def resolve_frontend_dir() -> Path | None:
    """优先用 Vue 构建产物；没构建就返回 None，退回旧的单文件聊天页。

    可用 CHATBOT_FRONTEND_DIST 指向别处（测试与部署都用得上）。
    """
    configured = os.getenv("CHATBOT_FRONTEND_DIST")
    candidate = Path(configured) if configured else FRONTEND_DIST
    return candidate if (candidate / "index.html").is_file() else None


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """启动时准备好的仓库、密钥存储与文件服务；测试里会提前注入临时对象。"""
    if app.state.repository is None:
        app.state.repository = SQLiteSessionRepository(get_settings().db_path)
    if app.state.provider_key_store is None:
        app.state.provider_key_store = FileProviderKeyStore(
            get_settings().provider_keys_path
        )
    settings = get_settings()
    app.state.auth_repository = SQLiteAuthRepository(settings.db_path)
    app.state.auth_service = AuthService(app.state.auth_repository, settings)
    app.state.login_throttle = LoginThrottle(
        settings.login_max_attempts, settings.login_window_seconds
    )
    app.state.file_repository = SQLiteFileRepository(settings.db_path)
    app.state.file_service = FileService(app.state.file_repository, settings)
    app.state.project_repository = SQLiteProjectRepository(settings.db_path)
    app.state.skill_service = SkillService()
    yield


def create_app(*, frontend_dir: Path | None = None) -> FastAPI:
    application = FastAPI(
        title="MachineFX · 多模型 Agent API",
        description="多模型 Agent 对话服务，会话数据持久化到 SQLite。",
        version=__version__,
        lifespan=lifespan,
        # 接口文档不再公开：/docs 与 /openapi.json 由下方受登录保护的只读路由提供。
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    # 在鉴权与 JSON 解析之前限制请求体大小（认证接口 16 KiB，其它接口默认 12 MiB）。
    application.add_middleware(BodySizeLimitMiddleware)

    # 全局状态挂在 app.state：仓库、模型客户端与搜索仓库都从这里注入
    application.state.repository = None
    application.state.model_client = None
    application.state.model_clients = {}
    application.state.search_repository = None
    application.state.provider_key_store = None
    application.state.auth_repository = None
    application.state.auth_service = None
    application.state.login_throttle = None
    application.state.file_repository = None
    application.state.file_service = None
    application.state.project_repository = None
    application.state.skill_service = None

    @application.middleware("http")
    async def no_store_api_responses(request: Request, call_next):
        """除静态资源外一律禁止浏览器/代理缓存。

        接口响应（含项目详情、会话历史与交付包下载）、登录页和文档页都不应缓存，
        避免共享电脑或中间代理残留登录态内容；带哈希的 /assets/ 静态资源仍可缓存。
        该规则同时覆盖遗留的根路径 API（例如 /sessions）与 /api/*。
        """
        response = await call_next(request)
        if not request.url.path.startswith("/assets/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    # 根路径挂载保留给旧页面/旧脚本兼容，但不出现在 OpenAPI 文档中；
    # /api 是前端与部署文档使用的正式契约（开发期由 Vite 代理，生产期同源）。
    application.include_router(api_router, include_in_schema=False)
    application.include_router(api_router, prefix="/api")
    # 项目/技能路由只挂 /api：/projects 是前端页面，根路径再挂一次会被 API 抢占
    # （与 /sessions 改 /about 同一原因）。
    application.include_router(projects_router, prefix="/api")
    application.include_router(skills_router, prefix="/api")

    @application.exception_handler(ChatbotError)
    def handle_chatbot_error(request: Request, exc: ChatbotError) -> JSONResponse:
        """把领域异常统一翻译成 {"detail": ...}，状态码由异常自己决定。"""
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message},
            headers=exc.headers,
        )

    @application.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """422 只返回字段位置与错误描述，绝不回显提交的密码、API Key 或原始输入。

        FastAPI 默认会在 validation error 里附带 input；登录密码或写入 Key 的请求
        一旦校验失败（例如超长），可能把敏感值写进响应。这里统一剥离 input。
        """
        errors = [
            {
                "type": error.get("type", "value_error"),
                "loc": list(error.get("loc", ())),
                "msg": error.get("msg", "输入不合法"),
            }
            for error in exc.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": errors})

    # 接口文档只读且必须已登录：Swagger UI 不启用 Try it out，避免在浏览器里
    # 绕过 X-CSRF-Token 产生令人困惑的 403；真正的调用请使用应用界面或脚本。
    @application.get(
        "/openapi.json",
        include_in_schema=False,
        dependencies=[Depends(require_auth)],
        summary="OpenAPI 描述（需登录）",
    )
    def protected_openapi() -> JSONResponse:
        return JSONResponse(application.openapi())

    @application.get(
        "/docs",
        include_in_schema=False,
        dependencies=[Depends(require_auth)],
        summary="API 文档（需登录、只读）",
    )
    def protected_docs() -> HTMLResponse:
        return get_swagger_ui_html(
            openapi_url="/openapi.json",
            title=f"{application.title} · API 文档",
            swagger_ui_parameters={"supportedSubmitMethods": []},
        )

    # 挂载必须放在所有路由之后：接口优先匹配，剩下的才去找静态页面
    dist = frontend_dir if frontend_dir is not None else resolve_frontend_dir()
    if dist is not None and (dist / "index.html").is_file():
        assets = dist / "assets"
        if assets.is_dir():
            application.mount(
                "/assets", StaticFiles(directory=str(assets)), name="assets"
            )

        @application.get("/{full_path:path}", include_in_schema=False)
        def spa_fallback(full_path: str) -> FileResponse:
            """history 模式回退：能命中的静态文件照常返回，其余交给 index.html。"""
            root = dist.resolve()
            candidate = (root / full_path).resolve()
            if full_path and root in candidate.parents and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(root / "index.html")

    else:
        # 兜底：还没 npm run build 时，8000 仍然能打开旧的单文件聊天页
        application.mount(
            "/", StaticFiles(directory=STATIC_DIR, html=True), name="frontend"
        )
    return application


app = create_app()
