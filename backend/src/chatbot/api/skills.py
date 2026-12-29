"""技能目录接口：只返回元数据，不返回技能正文。"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ..models.workspace_schemas import SkillInfo, SkillsResponse
from ..services.skill_service import SkillService
from .deps import get_skill_service, require_auth, require_csrf

router = APIRouter(
    tags=["技能"], dependencies=[Depends(require_auth), Depends(require_csrf)]
)


@router.get("/skills", response_model=SkillsResponse, summary="内置 Skill 列表（仅元数据）")
def list_skills(service: SkillService = Depends(get_skill_service)) -> SkillsResponse:
    return SkillsResponse(skills=[SkillInfo(**item) for item in service.public_list()])
