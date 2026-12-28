"""项目与运行记录仓库：SQLite 的 projects/runs 表（与会话共用同一个数据库文件）。"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import func, literal_column, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session as OrmSession

from ..core.clock import utc_now_iso
from ..core.exceptions import StorageError
from ..db.engine import create_session_factory, get_engine, session_scope
from ..db.workspace_models import ProjectRecord, RunRecord, WorkspaceBase


def _loads(raw: str | None, default: Any) -> Any:
    if raw is None:
        return default
    try:
        return json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise StorageError("工作区数据格式不合法") from exc


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


class SQLiteProjectRepository:
    """项目与运行记录读写；建表只发生在该仓库初始化时。"""

    def __init__(self, db_path: str = "chat.db") -> None:
        self._db_path = str(db_path)
        engine = get_engine(self._db_path)
        WorkspaceBase.metadata.create_all(engine)
        self._session_factory = create_session_factory(engine)

    @contextmanager
    def _scope(self) -> Iterator[OrmSession]:
        try:
            with session_scope(self._session_factory) as session:
                yield session
        except SQLAlchemyError as exc:
            raise StorageError(f"工作区数据库操作失败：{type(exc).__name__}") from exc

    @staticmethod
    def _project_dict(record: ProjectRecord) -> dict[str, Any]:
        return {
            "id": record.id,
            "name": record.name,
            "goal": record.goal,
            "acceptance": _loads(record.acceptance, []),
            "out_of_scope": record.out_of_scope,
            "instructions": record.instructions,
            "skill_id": record.skill_id,
            "skill_version": record.skill_version,
            "material_ids": _loads(record.material_ids, []),
            "default_provider": record.default_provider,
            "status": record.status,
            "created_at": record.created_at,
            "updated_at": record.updated_at,
        }

    @staticmethod
    def _run_dict(record: RunRecord) -> dict[str, Any]:
        checks = _loads(record.checks_json, None) if record.checks_json else None
        return {
            "id": record.id,
            "project_id": record.project_id,
            "session_id": record.session_id,
            "provider": record.provider,
            "model": record.model,
            "skill_id": record.skill_id,
            "skill_version": record.skill_version,
            "instruction": record.instruction,
            "reply": record.reply,
            "elapsed_ms": record.elapsed_ms,
            "steps": _loads(record.steps_json, []),
            "sources": _loads(record.sources_json, []),
            "files": _loads(record.files_json, []),
            "checks": checks,
            "status": record.status,
            "error": record.error,
            "created_at": record.created_at,
        }

    @staticmethod
    def _run_summary(record: RunRecord) -> dict[str, Any]:
        return {
            "id": record.id,
            "status": record.status,
            "created_at": record.created_at,
            "elapsed_ms": record.elapsed_ms,
        }

    def create_project(
        self,
        *,
        name: str,
        goal: str,
        acceptance: list[str],
        out_of_scope: str,
        instructions: str,
        skill_id: str,
        skill_version: str,
        material_ids: list[str],
        default_provider: str | None,
        created_at: str | None = None,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        now = created_at or utc_now_iso()
        record = ProjectRecord(
            id=project_id or uuid.uuid4().hex,
            name=name,
            goal=goal,
            acceptance=_dumps(acceptance),
            out_of_scope=out_of_scope,
            instructions=instructions,
            skill_id=skill_id,
            skill_version=skill_version,
            material_ids=_dumps(material_ids),
            default_provider=default_provider,
            status="active",
            created_at=now,
            updated_at=now,
        )
        with self._scope() as session:
            session.add(record)
        return self._project_dict(record)

    def get_project(self, project_id: str) -> dict[str, Any] | None:
        with self._scope() as session:
            record = session.get(ProjectRecord, project_id)
            return self._project_dict(record) if record is not None else None

    def list_projects(self) -> list[dict[str, Any]]:
        """按最近活动倒序列出活跃项目，附带运行次数与最近一次运行摘要。"""
        with self._scope() as session:
            projects = session.scalars(
                select(ProjectRecord)
                .where(ProjectRecord.status == "active")
                .order_by(
                    ProjectRecord.updated_at.desc(),
                    literal_column("projects.rowid").desc(),
                )
            ).all()
            result: list[dict[str, Any]] = []
            for project in projects:
                item = self._project_dict(project)
                run_count = session.scalar(
                    select(func.count(RunRecord.id)).where(
                        RunRecord.project_id == project.id
                    )
                )
                latest = session.scalars(
                    select(RunRecord)
                    .where(RunRecord.project_id == project.id)
                    .order_by(
                        RunRecord.created_at.desc(),
                        literal_column("runs.rowid").desc(),
                    )
                    .limit(1)
                ).first()
                item["run_count"] = int(run_count or 0)
                item["latest_run"] = (
                    self._run_summary(latest) if latest is not None else None
                )
                result.append(item)
            return result

    def list_runs(self, project_id: str) -> list[dict[str, Any]]:
        with self._scope() as session:
            records = session.scalars(
                select(RunRecord)
                .where(RunRecord.project_id == project_id)
                .order_by(
                    RunRecord.created_at.desc(),
                    literal_column("runs.rowid").desc(),
                )
            ).all()
            return [self._run_dict(record) for record in records]

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._scope() as session:
            record = session.get(RunRecord, run_id)
            return self._run_dict(record) if record is not None else None

    def latest_successful_run(self, project_id: str) -> dict[str, Any] | None:
        with self._scope() as session:
            record = session.scalars(
                select(RunRecord)
                .where(
                    RunRecord.project_id == project_id,
                    RunRecord.status == "succeeded",
                )
                .order_by(
                    RunRecord.created_at.desc(),
                    literal_column("runs.rowid").desc(),
                )
                .limit(1)
            ).first()
            return self._run_dict(record) if record is not None else None

    def add_run(
        self,
        *,
        project_id: str,
        session_id: str,
        provider: str,
        model: str,
        skill_id: str,
        skill_version: str,
        instruction: str,
        reply: str,
        elapsed_ms: int,
        steps: list[dict[str, Any]],
        sources: list[dict[str, Any]],
        files: list[dict[str, Any]],
        checks: dict[str, Any] | None,
        status: str = "succeeded",
        error: str | None = None,
        created_at: str | None = None,
        run_id: str | None = None,
    ) -> dict[str, Any]:
        now = created_at or utc_now_iso()
        with self._scope() as session:
            project = session.get(ProjectRecord, project_id)
            if project is None:
                raise StorageError("项目不存在")
            record = RunRecord(
                id=run_id or uuid.uuid4().hex,
                project_id=project_id,
                session_id=session_id,
                provider=provider,
                model=model,
                skill_id=skill_id,
                skill_version=skill_version,
                instruction=instruction,
                reply=reply,
                elapsed_ms=max(0, int(elapsed_ms)),
                steps_json=_dumps(steps),
                sources_json=_dumps(sources),
                files_json=_dumps(files),
                checks_json=_dumps(checks) if checks is not None else None,
                status=status,
                error=error,
                created_at=now,
            )
            session.add(record)
            session.execute(
                update(ProjectRecord)
                .where(ProjectRecord.id == project_id)
                .values(updated_at=now)
            )
        return self._run_dict(record)
