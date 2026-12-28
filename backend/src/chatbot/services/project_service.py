"""项目工作台业务：A Lite（一项目一问题 + 一次运行 + 检查 + 交付包）。

边界（P0）：
- 项目只能创建/查看；不支持编辑、删除、追加资料与项目内连续聊天；
- 每次运行独立：不继承会话历史，只注入项目契约 + Skill + 资料；
- Skill 与工具白名单由服务端强制；项目没有 owner/权限（共享工作区）。
"""

from __future__ import annotations

import time
import uuid
from typing import Any

from ..core.clock import utc_now_iso
from ..core.config import PROVIDER_IDS, Settings
from ..core.exceptions import (
    ChatbotError,
    DeliveryNotAvailableError,
    ProjectArchivedError,
    ProjectNotFoundError,
    ProjectValidationError,
    StorageError,
    UnsupportedSkillError,
)
from ..core.prompts import AGENT_SYSTEM_PROMPT
from ..llm.providers import resolve_provider
from ..models.workspace_schemas import ProjectCreateRequest
from ..repositories.project_repository import SQLiteProjectRepository
from .agent_service import AgentService
from .context_service import build_project_system_prompt
from .delivery_service import (
    ArtifactFile,
    MaterialFile,
    build_delivery_package,
    run_deterministic_checks,
)
from .file_service import FileService
from .skill_service import Skill, SkillService

DEFAULT_RUN_INSTRUCTION = "请按当前技能与项目资料完成本次交付。"


class ProjectService:
    def __init__(
        self,
        projects: SQLiteProjectRepository,
        files: FileService,
        skills: SkillService,
        agent: AgentService,
        settings: Settings,
    ) -> None:
        self._projects = projects
        self._files = files
        self._skills = skills
        self._agent = agent
        self._settings = settings

    # ---------- Skill 与项目辅助 ----------

    @staticmethod
    def _clean_text(value: Any, *, label: str, max_chars: int, required: bool = True) -> str:
        clean = str(value or "").strip()
        if required and not clean:
            raise ProjectValidationError(f"{label}不能为空")
        if len(clean) > max_chars:
            raise ProjectValidationError(f"{label}不能超过 {max_chars} 字")
        return clean

    def _skill_or_raise(self, skill_id: str, version: str | None = None) -> Skill:
        skill = self._skills.resolve(skill_id, version)
        if skill is None:
            suffix = f"@{version}" if version else ""
            raise UnsupportedSkillError(f"技能不存在或版本不可用：{skill_id}{suffix}")
        return skill

    def _skill_info(self, project: dict[str, Any]) -> tuple[Skill | None, dict[str, Any]]:
        skill = self._skills.resolve(project["skill_id"], project["skill_version"])
        if skill is not None:
            return skill, skill.public_view()
        return None, {
            "id": project["skill_id"],
            "version": project["skill_version"],
            "name": "技能不可用",
            "description": "该 Skill 版本当前不可用，无法运行或导出",
            "tools": [],
            "requires_agent": False,
            "starters": [],
        }

    def _material_records(self, material_ids: list[str]) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for file_id in material_ids:
            record = self._files.get(file_id)
            if record is not None and record.get("kind") == "upload":
                records.append(record)
        return records

    def _material_public(self, material_ids: list[str]) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for record in self._material_records(material_ids):
            result.append(self._files.public_meta(record))
        return result

    def _artifact_specs(self, files: list[dict[str, Any]]) -> list[ArtifactFile]:
        specs: list[ArtifactFile] = []
        for item in files:
            file_id = str(item.get("id") or "")
            record = self._files.get(file_id) if file_id else None
            path = self._files.path_for(record) if record is not None else None
            specs.append(
                ArtifactFile(
                    id=file_id,
                    name=str(item.get("name") or (record or {}).get("filename") or "未命名产物"),
                    mime_type=str(item.get("mime_type") or (record or {}).get("mime_type") or ""),
                    size=int(item.get("size") or (record or {}).get("size_bytes") or 0),
                    path=path,
                )
            )
        return specs

    def _material_specs(self, material_ids: list[str]) -> list[MaterialFile]:
        specs: list[MaterialFile] = []
        for record in self._material_records(material_ids):
            specs.append(
                MaterialFile(
                    id=record["id"],
                    name=record["filename"],
                    size=int(record["size_bytes"]),
                    path=self._files.path_for(record),
                )
            )
        return specs

    @staticmethod
    def _skill_name(skill: Skill | None, skill_id: str) -> str:
        return skill.meta.name if skill is not None else skill_id

    # ---------- 查询 ----------

    def list_projects(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for project in self._projects.list_projects():
            skill, _ = self._skill_info(project)
            latest = project.get("latest_run")
            result.append(
                {
                    "id": project["id"],
                    "name": project["name"],
                    "goal": project["goal"],
                    "skill_id": project["skill_id"],
                    "skill_version": project["skill_version"],
                    "skill_name": self._skill_name(skill, project["skill_id"]),
                    "status": project["status"],
                    "material_count": len(project.get("material_ids") or []),
                    "run_count": int(project.get("run_count") or 0),
                    "latest_run": latest,
                    "created_at": project["created_at"],
                    "updated_at": project["updated_at"],
                }
            )
        return result

    def get_project(self, project_id: str) -> dict[str, Any]:
        project = self._projects.get_project(project_id)
        if project is None:
            raise ProjectNotFoundError(f"项目不存在：{project_id}")
        skill, skill_info = self._skill_info(project)
        return {
            "id": project["id"],
            "name": project["name"],
            "goal": project["goal"],
            "acceptance": project["acceptance"],
            "out_of_scope": project["out_of_scope"],
            "instructions": project["instructions"],
            "default_provider": project["default_provider"],
            "status": project["status"],
            "skill": skill_info,
            "materials": self._material_public(project.get("material_ids") or []),
            "runs": self._projects.list_runs(project_id),
            "created_at": project["created_at"],
            "updated_at": project["updated_at"],
        }

    # ---------- 创建 ----------

    def create_project(self, payload: ProjectCreateRequest) -> dict[str, Any]:
        name = self._clean_text(payload.name, label="项目名称", max_chars=60)
        goal = self._clean_text(payload.goal, label="一句话问题", max_chars=200)
        out_of_scope = self._clean_text(
            payload.out_of_scope, label="不做什么", max_chars=500, required=False
        )
        instructions = self._clean_text(
            payload.instructions, label="项目指令", max_chars=1000, required=False
        )
        if not payload.acceptance:
            raise ProjectValidationError("至少填写 1 条验收标准")
        acceptance: list[str] = []
        for index, item in enumerate(payload.acceptance, start=1):
            clean_item = self._clean_text(
                item, label=f"验收标准第 {index} 条", max_chars=120
            )
            acceptance.append(clean_item)
        skill = self._skill_or_raise(payload.skill_id.strip(), payload.skill_version)
        default_provider: str | None = None
        if payload.default_provider is not None and str(payload.default_provider).strip():
            candidate = str(payload.default_provider).strip().lower()
            if candidate not in PROVIDER_IDS:
                raise ProjectValidationError(
                    "默认模型必须是 " + " / ".join(PROVIDER_IDS) + " 之一"
                )
            default_provider = candidate
        material_ids: list[str] = []
        for raw_id in payload.material_ids:
            clean_id = str(raw_id or "").strip()
            if clean_id and clean_id not in material_ids:
                material_ids.append(clean_id)
        if len(material_ids) > 3:
            raise ProjectValidationError("项目资料最多 3 篇")
        for file_id in material_ids:
            record = self._files.get(file_id)
            if record is None or record.get("kind") != "upload":
                raise ProjectValidationError("项目资料不存在或不是上传文件")
        project = self._projects.create_project(
            name=name,
            goal=goal,
            acceptance=acceptance,
            out_of_scope=out_of_scope,
            instructions=instructions,
            skill_id=skill.id,
            skill_version=skill.version,
            material_ids=material_ids,
            default_provider=default_provider,
        )
        return self.get_project(project["id"])

    # ---------- 运行 ----------

    def run_project(self, project_id: str, message: str | None = None) -> dict[str, Any]:
        project = self._projects.get_project(project_id)
        if project is None:
            raise ProjectNotFoundError(f"项目不存在：{project_id}")
        if project["status"] != "active":
            raise ProjectArchivedError("项目已归档，不能新建运行")
        skill = self._skill_or_raise(project["skill_id"], project["skill_version"])
        instruction = (message or "").strip() or DEFAULT_RUN_INSTRUCTION
        if len(instruction) > 2000:
            raise ProjectValidationError("本次要求不能超过 2000 字")
        material_records = self._material_records(project.get("material_ids") or [])
        context = build_project_system_prompt(
            base_prompt=AGENT_SYSTEM_PROMPT,
            project=project,
            skill=skill,
            materials=material_records,
        )
        session_id = "proj-" + uuid.uuid4().hex[:16]
        provider_id = project.get("default_provider")
        started = time.perf_counter()
        try:
            result = self._agent.run(
                session_id,
                instruction,
                provider_id=provider_id,
                system_prompt=context.system_prompt,
                allowed_tools=list(skill.tools),
                persist_messages=False,
            )
        except ChatbotError as exc:
            self._record_failed_run(
                project=project,
                skill=skill,
                session_id=session_id,
                instruction=instruction,
                provider_id=provider_id,
                elapsed_ms=int((time.perf_counter() - started) * 1000),
                error=str(exc) or type(exc).__name__,
            )
            raise

        artifacts = self._artifact_specs(result.files)
        checks = run_deterministic_checks(
            skill=skill,
            artifacts=artifacts,
            steps=result.steps,
            sources=result.sources,
            material_count=len(project.get("material_ids") or []),
            included_materials=context.included_materials,
        )
        run = self._projects.add_run(
            project_id=project_id,
            session_id=session_id,
            provider=result.provider_id or provider_id or self._settings.default_provider,
            model=result.model or "",
            skill_id=skill.id,
            skill_version=skill.version,
            instruction=instruction,
            reply=result.reply,
            elapsed_ms=result.elapsed_ms,
            steps=list(result.steps),
            sources=list(result.sources),
            files=list(result.files),
            checks=checks,
            status="succeeded",
        )
        return run

    def _record_failed_run(
        self,
        *,
        project: dict[str, Any],
        skill: Skill,
        session_id: str,
        instruction: str,
        provider_id: str | None,
        elapsed_ms: int,
        error: str,
    ) -> None:
        provider_name = provider_id or self._settings.default_provider
        model_name = ""
        try:
            resolved = resolve_provider(self._settings, provider_id)
            provider_name, model_name = resolved.id, resolved.model
        except Exception:
            pass
        try:
            self._projects.add_run(
                project_id=project["id"],
                session_id=session_id,
                provider=provider_name,
                model=model_name,
                skill_id=skill.id,
                skill_version=skill.version,
                instruction=instruction,
                reply="",
                elapsed_ms=elapsed_ms,
                steps=[],
                sources=[],
                files=[],
                checks=None,
                status="failed",
                error=error[:500],
            )
        except StorageError:
            # 记录失败不能掩盖原始错误
            pass

    # ---------- 导出 ----------

    def export_project(self, project_id: str, run_id: str | None = None) -> tuple[bytes, str]:
        project = self._projects.get_project(project_id)
        if project is None:
            raise ProjectNotFoundError(f"项目不存在：{project_id}")
        skill = self._skills.resolve(project["skill_id"], project["skill_version"])
        if skill is None:
            raise UnsupportedSkillError("该项目的 Skill 版本不可用，无法导出")
        if run_id:
            run = self._projects.get_run(run_id)
            if run is None or run["project_id"] != project_id:
                raise DeliveryNotAvailableError("运行记录不存在或不属于该项目")
            if run["status"] != "succeeded":
                raise DeliveryNotAvailableError("该运行没有可导出的成功结果")
        else:
            run = self._projects.latest_successful_run(project_id)
            if run is None:
                raise DeliveryNotAvailableError("暂无可导出的成功运行，请先运行一次")
        if not run.get("checks"):
            raise DeliveryNotAvailableError("该运行缺少检查结果，无法导出")
        summary = (run.get("checks") or {}).get("summary") or {}
        if int(summary.get("fail") or 0) > 0:
            raise DeliveryNotAvailableError(
                "该运行存在未通过的确定性检查（FAIL），不能导出交付包"
            )
        if not run.get("files"):
            raise DeliveryNotAvailableError("该运行没有生成交付物，不能导出交付包")
        artifacts = self._artifact_specs(run.get("files") or [])
        if any(item.path is None or not item.path.is_file() for item in artifacts):
            raise DeliveryNotAvailableError("部分交付物文件不存在，无法导出")
        materials = self._material_specs(project.get("material_ids") or [])
        data = build_delivery_package(
            project=project,
            skill=skill,
            run=run,
            artifacts=artifacts,
            materials=materials,
        )
        filename = f"machinefx-delivery-{project_id[:8]}-{run['id'][:8]}.zip"
        return data, filename
