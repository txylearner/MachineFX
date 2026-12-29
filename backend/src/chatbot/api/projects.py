"""项目工作台接口：A Lite（新建项目、运行、交付包导出）。

注意：这些路由只在 app.py 里以 prefix="/api" 注册一次，不加入同时挂根路径的
api/router.py——否则 GET /projects 会先命中 API，前端页面刷新会拿到 JSON。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from ..models.workspace_schemas import (
    ProjectCreateRequest,
    ProjectDetailResponse,
    ProjectListResponse,
    ProjectRunRequest,
    RunInfo,
)
from ..services.project_service import ProjectService
from .deps import get_project_service, require_auth, require_csrf

router = APIRouter(
    tags=["项目"], dependencies=[Depends(require_auth), Depends(require_csrf)]
)


@router.get("/projects", response_model=ProjectListResponse, summary="项目列表")
def list_projects(service: ProjectService = Depends(get_project_service)) -> ProjectListResponse:
    return ProjectListResponse(projects=service.list_projects())


@router.post("/projects", response_model=ProjectDetailResponse, summary="新建项目")
def create_project(
    payload: ProjectCreateRequest,
    service: ProjectService = Depends(get_project_service),
) -> ProjectDetailResponse:
    return ProjectDetailResponse(**service.create_project(payload))


@router.get("/projects/{project_id}", response_model=ProjectDetailResponse, summary="项目详情")
def get_project(
    project_id: str,
    service: ProjectService = Depends(get_project_service),
) -> ProjectDetailResponse:
    return ProjectDetailResponse(**service.get_project(project_id))


@router.post("/projects/{project_id}/run", response_model=RunInfo, summary="运行一次项目")
def run_project(
    project_id: str,
    payload: ProjectRunRequest | None = None,
    service: ProjectService = Depends(get_project_service),
) -> RunInfo:
    message = payload.message if payload is not None else None
    return RunInfo(**service.run_project(project_id, message))


@router.get("/projects/{project_id}/export", summary="导出交付包 zip")
def export_project(
    project_id: str,
    run_id: str | None = Query(default=None, description="指定运行；不传则导出最近一次成功运行"),
    service: ProjectService = Depends(get_project_service),
) -> Response:
    data, filename = service.export_project(project_id, run_id)
    return Response(
        content=data,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Length": str(len(data)),
            "X-Content-Type-Options": "nosniff",
        },
    )
