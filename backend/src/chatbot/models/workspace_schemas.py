"""项目、Skill 与运行记录 API 的出入参模型。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from .schemas import FileInfo


class SkillInfo(BaseModel):
    id: str
    version: str
    name: str
    description: str
    tools: list[str] = Field(default_factory=list)
    requires_agent: bool = False
    starters: list[str] = Field(default_factory=list)


class SkillsResponse(BaseModel):
    skills: list[SkillInfo] = Field(default_factory=list)


class ProjectCreateRequest(BaseModel):
    name: str = Field(max_length=60)
    goal: str = Field(max_length=200)
    acceptance: list[str] = Field(default_factory=list, max_length=5)
    out_of_scope: str = Field(default="", max_length=500)
    instructions: str = Field(default="", max_length=1000)
    skill_id: str = Field(max_length=41)
    skill_version: str | None = Field(default=None, max_length=20)
    material_ids: list[str] = Field(default_factory=list, max_length=3)
    default_provider: str | None = Field(default=None, max_length=32)


class ProjectRunRequest(BaseModel):
    message: str | None = Field(default=None, max_length=2000)


class CheckItem(BaseModel):
    id: str
    label: str
    status: str  # PASS / WARN / FAIL
    detail: str = ""


class CheckSummary(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    passed: int = Field(default=0, alias="pass")
    warn: int = 0
    fail: int = 0


class CheckReport(BaseModel):
    summary: CheckSummary = Field(default_factory=CheckSummary)
    items: list[CheckItem] = Field(default_factory=list)
    not_checked: list[str] = Field(default_factory=list)


class RunSummary(BaseModel):
    id: str
    status: str
    created_at: str
    elapsed_ms: int = 0


class RunInfo(BaseModel):
    id: str
    project_id: str
    session_id: str
    provider: str
    model: str
    skill_id: str
    skill_version: str
    instruction: str
    reply: str = ""
    elapsed_ms: int = 0
    steps: list[dict] = Field(default_factory=list)
    sources: list[dict] = Field(default_factory=list)
    files: list[FileInfo] = Field(default_factory=list)
    checks: CheckReport | None = None
    status: str = "succeeded"
    error: str | None = None
    created_at: str


class ProjectSummary(BaseModel):
    id: str
    name: str
    goal: str
    skill_id: str
    skill_version: str
    skill_name: str = ""
    status: str = "active"
    material_count: int = 0
    run_count: int = 0
    latest_run: RunSummary | None = None
    created_at: str
    updated_at: str


class ProjectListResponse(BaseModel):
    projects: list[ProjectSummary] = Field(default_factory=list)


class ProjectDetailResponse(BaseModel):
    id: str
    name: str
    goal: str
    acceptance: list[str] = Field(default_factory=list)
    out_of_scope: str = ""
    instructions: str = ""
    default_provider: str | None = None
    status: str = "active"
    skill: SkillInfo
    materials: list[FileInfo] = Field(default_factory=list)
    runs: list[RunInfo] = Field(default_factory=list)
    created_at: str
    updated_at: str
