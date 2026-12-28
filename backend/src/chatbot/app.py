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

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .api.router import router as api_router
from .api.projects import router as projects_router
from .api.skills import router as skills_router
from .core.config import get_settings
from .core.exceptions import ChatbotError
from .llm.key_store import FileProviderKeyStore
from .repositories.file_repository import SQLiteFileRepository
from .repositories.project_repository import SQLiteProjectRepository
from .repositories.session_repository import SQLiteSessionRepository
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
    )

    # 全局状态挂在 app.state：仓库、模型客户端与搜索仓库都从这里注入
    application.state.repository = None
    application.state.model_client = None
    application.state.model_clients = {}
    application.state.search_repository = None
    application.state.provider_key_store = None
    application.state.file_repository = None
    application.state.file_service = None
    application.state.project_repository = None
    application.state.skill_service = None

    @application.middleware("http")
    async def no_store_api_responses(request: Request, call_next):
        """接口响应（含项目详情、会话历史与交付包下载）禁止浏览器/代理缓存，

        降低共享电脑与中间缓存泄露数据的风险；静态页面与 /assets 不受影响。
        """
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    application.include_router(api_router)
    # 同一套接口再挂一份 /api 前缀：前端开发期走 Vite 代理 /api（不必 rewrite），
    # 生产期由同一个服务托管静态页，两种环境用同一个 base，减少一类联调错误。
    # include_in_schema=False：OpenAPI 里仍只出现一份契约。
    application.include_router(api_router, prefix="/api", include_in_schema=False)
    # 项目/技能路由只挂 /api：/projects 是前端页面，根路径再挂一次会被 API 抢占
    # （与 /sessions 改 /about 同一原因）。
    application.include_router(projects_router, prefix="/api")
    application.include_router(skills_router, prefix="/api")

    @application.exception_handler(ChatbotError)
    def handle_chatbot_error(request: Request, exc: ChatbotError) -> JSONResponse:
        """把领域异常统一翻译成 {"detail": ...}，状态码由异常自己决定。"""
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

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
