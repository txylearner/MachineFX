"""Skill 加载/校验/版本解析与防御性边界。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from chatbot.services.skill_service import (
    MAX_SKILL_BODY_CHARS,
    SkillMeta,
    SkillService,
    parse_skill_text,
)


def _skill_text(meta: dict, body: str = "按步骤完成任务。") -> str:
    return "---\n" + json.dumps(meta, ensure_ascii=False) + "\n---\n\n" + body


def _write_skill(root: Path, folder_id: str, folder_version: str, meta: dict, body: str = "任务正文") -> Path:
    target = root / folder_id / folder_version / "SKILL.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(_skill_text(meta, body), encoding="utf-8")
    return target


def _meta(**overrides):
    base = {
        "id": "demo-skill",
        "version": "1.0.0",
        "name": "演示技能",
        "description": "用于测试的声明式技能",
        "tools": ["create_docx"],
        "starters": ["生成一份演示文档"],
    }
    base.update(overrides)
    return base


def test_builtin_defense_deck_loads_and_hides_body_from_public_view() -> None:
    service = SkillService()
    skill = service.resolve("defense-deck")
    assert skill is not None
    assert skill.version == "1.0.0"
    assert skill.tools == ("create_pptx", "create_docx")
    assert "search_web" not in skill.tools
    assert skill.requires_agent is True
    public = skill.public_view()
    assert public["name"] == "答辩 PPT 教练"
    assert "body" not in public
    assert service.public_list() == [public]
    assert service.resolve("missing") is None
    assert service.resolve("defense-deck", "9.9.9") is None


def test_agent_less_skill_is_listed_without_requiring_agent(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    _write_skill(root, "chat-only", "1.0.0", _meta(id="chat-only", tools=[]), "只写文本。")
    service = SkillService(root)
    skill = service.resolve("chat-only")
    assert skill is not None
    assert skill.tools == ()
    assert skill.requires_agent is False
    assert service.public_list()[0]["tools"] == []


def test_version_resolution_picks_latest_and_exact(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    _write_skill(root, "demo-skill", "1.0.0", _meta(version="1.0.0"), "旧版")
    _write_skill(root, "demo-skill", "1.2.0", _meta(version="1.2.0"), "新版")
    _write_skill(root, "other-skill", "1.0.0", _meta(id="other-skill", version="1.0.0"), "另一技能")
    service = SkillService(root)
    assert service.resolve("demo-skill").version == "1.2.0"
    assert service.resolve("demo-skill", "1.0.0").body == "旧版"
    assert service.resolve("demo-skill", "1.2.0").body == "新版"
    views = service.public_list()
    assert [item["id"] for item in views] == ["demo-skill", "other-skill"]
    assert len(views) == 2


@pytest.mark.parametrize(
    "overrides",
    [
        {"base_url": "http://evil.example"},
        {"api_key": "sk-x"},
        {"provider": "deepseek"},
        {"entrypoint": "x.py"},
        {"tools": ["search_web", "delete_everything"]},
        {"tools": ["create_docx", "create_docx"]},
        {"id": "Bad_ID"},
        {"version": "1.0"},
        {"starters": ["a" * 81]},
        {"starters": ["a", "b", "c", "d"]},
    ],
)
def test_meta_validation_rejects_unsafe_or_invalid_fields(overrides: dict) -> None:
    with pytest.raises(ValueError):
        parse_skill_text(_skill_text(_meta(**overrides)))


@pytest.mark.parametrize(
    "raw",
    [
        "没有元数据",
        "---\n{\"id\": \"x\"}\n",
        "---\n不是 JSON\n---\n正文",
        "---\n[]\n---\n正文",
        "---\n" + json.dumps(_meta()) + "\n---\n",
        "---\n" + json.dumps(_meta()) + "\n---\n" + ("长" * (MAX_SKILL_BODY_CHARS + 1)),
    ],
)
def test_parse_rejects_malformed_or_too_large_documents(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_skill_text(raw)


def test_directory_names_must_match_metadata(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    _write_skill(root, "wrong-folder", "1.0.0", _meta())
    with pytest.raises(ValueError):
        SkillService(root)


def test_empty_or_missing_root_fails_loudly(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        SkillService(tmp_path / "missing")
    (tmp_path / "empty").mkdir()
    with pytest.raises(ValueError):
        SkillService(tmp_path / "empty")


def test_skill_meta_does_not_allow_extra_fields() -> None:
    with pytest.raises(Exception):
        SkillMeta(id="abc", version="1.0.0", name="n", description="d", tools=[], unknown=True)
