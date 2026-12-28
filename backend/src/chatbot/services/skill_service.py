"""声明式 Skill：从内置 SKILL.md 加载任务配方（JSON 前置元数据 + Markdown 正文）。

Skill != Tool：Skill 只给模型任务步骤、输出约束与允许工具的子集；
不执行任何脚本、不新增工具、不修改模型/供应商/Key。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..llm.tools import TOOL_BY_NAME

MAX_SKILL_BODY_CHARS = 4000
MAX_STARTERS = 3
MAX_STARTER_CHARS = 80
SKILL_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
SKILL_VERSION_PATTERN = re.compile(r"^\d+\.\d+\.\d+$")


class SkillMeta(BaseModel):
    """SKILL.md 前置元数据；extra=forbid，防止技能变成配置注入入口。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: str = Field(min_length=2, max_length=41)
    version: str = Field(min_length=5, max_length=20)
    name: str = Field(min_length=1, max_length=40)
    description: str = Field(min_length=1, max_length=120)
    tools: list[str] = Field(default_factory=list)
    starters: list[str] = Field(default_factory=list, max_length=MAX_STARTERS)

    @field_validator("id")
    @classmethod
    def _valid_id(cls, value: str) -> str:
        if not SKILL_ID_PATTERN.fullmatch(value):
            raise ValueError("id 只能是小写字母、数字和连字符，且长度 2–41")
        return value

    @field_validator("version")
    @classmethod
    def _valid_version(cls, value: str) -> str:
        if not SKILL_VERSION_PATTERN.fullmatch(value):
            raise ValueError("version 必须是 x.y.z 形式")
        return value

    @field_validator("name", "description")
    @classmethod
    def _single_line(cls, value: str) -> str:
        if "\n" in value or "\r" in value:
            raise ValueError("name/description 不能包含换行")
        return value

    @field_validator("tools")
    @classmethod
    def _valid_tools(cls, value: list[str]) -> list[str]:
        deduped = list(dict.fromkeys(value))
        if len(deduped) != len(value):
            raise ValueError("tools 不能重复")
        unknown = [name for name in deduped if name not in TOOL_BY_NAME]
        if unknown:
            raise ValueError("未知工具：" + "、".join(unknown))
        return deduped

    @field_validator("starters")
    @classmethod
    def _valid_starters(cls, value: list[str]) -> list[str]:
        for item in value:
            if not item or len(item) > MAX_STARTER_CHARS or "\n" in item or "\r" in item:
                raise ValueError(f"starters 每条必须为 1–{MAX_STARTER_CHARS} 字单行文本")
        return value


@dataclass(frozen=True)
class Skill:
    meta: SkillMeta
    body: str
    source: str = "builtin"

    @property
    def id(self) -> str:
        return self.meta.id

    @property
    def version(self) -> str:
        return self.meta.version

    @property
    def tools(self) -> tuple[str, ...]:
        return tuple(self.meta.tools)

    @property
    def requires_agent(self) -> bool:
        return bool(self.meta.tools)

    def public_view(self) -> dict[str, Any]:
        return {
            "id": self.meta.id,
            "version": self.meta.version,
            "name": self.meta.name,
            "description": self.meta.description,
            "tools": list(self.meta.tools),
            "requires_agent": self.requires_agent,
            "starters": list(self.meta.starters),
        }


def _parse_version(value: str) -> tuple[int, ...]:
    return tuple(int(part) for part in value.split("."))


def parse_skill_text(text: str, *, source: str = "builtin") -> Skill:
    """解析 --- + JSON 元数据 + --- + 正文；格式非法则抛 ValueError。"""
    raw = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    lines = raw.split("\n")
    if not lines or lines[0].strip() != "---":
        raise ValueError("SKILL.md 必须以 --- 元数据块开头")
    closing = next((index for index in range(1, len(lines)) if lines[index].strip() == "---"), None)
    if closing is None:
        raise ValueError("SKILL.md 元数据块缺少结束 ---")
    meta_text = "\n".join(lines[1:closing]).strip()
    try:
        meta_raw = json.loads(meta_text)
    except ValueError as exc:
        raise ValueError("SKILL.md 前置元数据不是合法 JSON") from exc
    if not isinstance(meta_raw, dict):
        raise ValueError("SKILL.md 前置元数据必须是 JSON 对象")
    try:
        meta = SkillMeta.model_validate(meta_raw)
    except Exception as exc:
        raise ValueError(f"SKILL.md 元数据不合法：{exc}") from exc
    body = "\n".join(lines[closing + 1 :]).strip()
    if not body:
        raise ValueError("SKILL.md 正文不能为空")
    if len(body) > MAX_SKILL_BODY_CHARS:
        raise ValueError(f"SKILL.md 正文不能超过 {MAX_SKILL_BODY_CHARS} 字")
    return Skill(meta=meta, body=body, source=source)


class SkillService:
    """加载内置技能目录（<root>/<id>/<version>/SKILL.md），按 (id, version) 解析。"""

    def __init__(self, root: str | Path | None = None) -> None:
        if root is None:
            root = Path(__file__).resolve().parents[1] / "skills" / "builtin"
        self._root = Path(root)
        self._skills: dict[tuple[str, str], Skill] = {}
        self._load_all()

    @property
    def root(self) -> Path:
        return self._root

    def _load_all(self) -> None:
        if not self._root.is_dir():
            raise ValueError(f"技能目录不存在：{self._root}")
        found: dict[tuple[str, str], Skill] = {}
        for path in sorted(self._root.glob("*/*/SKILL.md")):
            try:
                skill = parse_skill_text(path.read_text(encoding="utf-8"), source="builtin")
            except (OSError, ValueError) as exc:
                relative = path.relative_to(self._root)
                raise ValueError(f"技能加载失败 {relative}：{exc}") from exc
            if path.parent.parent.name != skill.id or path.parent.name != skill.version:
                raise ValueError("技能目录名与元数据不一致：" + str(path.parent.parent.name) + "/" + path.parent.name)
            key = (skill.id, skill.version)
            if key in found:
                raise ValueError(f"技能重复：{skill.id}@{skill.version}")
            found[key] = skill
        if not found:
            raise ValueError(f"技能目录为空：{self._root}")
        self._skills = found

    def all(self) -> list[Skill]:
        return sorted(
            self._skills.values(),
            key=lambda item: (item.id, _parse_version(item.version)),
        )

    def latest(self) -> list[Skill]:
        """每个 id 只取最高版本，按 id 排序；供 GET /api/skills 使用。"""
        latest_by_id: dict[str, Skill] = {}
        for skill in self.all():
            current = latest_by_id.get(skill.id)
            if current is None or _parse_version(skill.version) > _parse_version(current.version):
                latest_by_id[skill.id] = skill
        return [latest_by_id[key] for key in sorted(latest_by_id)]

    def resolve(self, skill_id: str, version: str | None = None) -> Skill | None:
        clean_id = (skill_id or "").strip()
        clean_version = (version or "").strip()
        if not clean_id:
            return None
        if clean_version:
            return self._skills.get((clean_id, clean_version))
        candidates = [item for item in self._skills.values() if item.id == clean_id]
        if not candidates:
            return None
        return max(candidates, key=lambda item: _parse_version(item.version))

    def public_list(self) -> list[dict[str, Any]]:
        return [skill.public_view() for skill in self.latest()]
