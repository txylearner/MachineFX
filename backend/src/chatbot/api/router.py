"""把各业务模块的路由汇总成一个总路由。

除系统健康检查与登录接口外，其余接口统一要求“已登录 + 写操作 CSRF”；
这组依赖加在路由层，因此根路径与 /api 前缀两份挂载都会被保护，不能只拦 /api。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from . import agent, auth, chat, files, providers, sessions, study, system
from .deps import require_auth, require_csrf

router = APIRouter()
# 公开入口：仅健康检查、登录状态与登录本身。
router.include_router(system.router)
router.include_router(auth.router)

protected = APIRouter(dependencies=[Depends(require_auth), Depends(require_csrf)])
protected.include_router(chat.router)
protected.include_router(sessions.router)
protected.include_router(study.router)
protected.include_router(agent.router)
protected.include_router(providers.router)
protected.include_router(files.router)
router.include_router(protected)
