"""交付前确定性检查与交付包构建。"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from chatbot.services.delivery_service import (
    ArtifactFile,
    MaterialFile,
    NOT_CHECKED,
    build_delivery_package,
    run_deterministic_checks,
)
from chatbot.services.document_tools import build_docx, build_pptx
from chatbot.services.skill_service import SkillService


def _slides(count: int = 10) -> list[dict]:
    titles = [
        "封面：MachineFX 答辩",
        "问题与目标",
        "背景与痛点",
        "方案与架构",
        "关键设计与实现",
        "演示与流程",
        "验证与证据",
        "测试结果",
        "已知限制",
        "下一步与展望",
    ]
    result = []
    for index in range(count):
        title = titles[index] if index < len(titles) else f"补充页 {index + 1}"
        bullets = [] if index == 0 else ["要点一", "要点二"]
        result.append({"title": title, "bullets": bullets})
    return result


def _artifacts(tmp_path: Path, *, slides: int = 10, with_docx: bool = True, placeholder: bool = False):
    pptx_path = tmp_path / "答辩.pptx"
    pptx_path.write_bytes(build_pptx("MachineFX 答辩", _slides(slides)))
    artifacts = [
        ArtifactFile(
            id="a-pptx",
            name="MachineFX答辩.pptx",
            mime_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            size=pptx_path.stat().st_size,
            path=pptx_path,
        )
    ]
    if with_docx:
        body = "根据项目资料，本方案分为目标、架构、验证、限制与下一步。"
        if placeholder:
            body += "本页数据待补充。"
        docx_path = tmp_path / "讲稿.docx"
        docx_path.write_bytes(
            build_docx("逐页讲稿", [{"heading": "讲稿", "paragraphs": [body]}])
        )
        artifacts.append(
            ArtifactFile(
                id="a-docx",
                name="逐页讲稿与问答.docx",
                mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                size=docx_path.stat().st_size,
                path=docx_path,
            )
        )
    return artifacts


def _checks(artifacts, *, steps=None, sources=None, material_count=1, included=None):
    skill = SkillService().resolve("defense-deck")
    assert skill is not None
    return run_deterministic_checks(
        skill=skill,
        artifacts=artifacts,
        steps=steps or [],
        sources=sources or [],
        material_count=material_count,
        included_materials=included if included is not None else [{"name": "README.md", "chars": 100}],
    )


def _by_id(report: dict) -> dict[str, dict]:
    return {item["id"]: item for item in report["items"]}


def test_good_delivery_passes_all_five_checks(tmp_path: Path) -> None:
    report = _checks(_artifacts(tmp_path))
    statuses = {item["id"]: item["status"] for item in report["items"]}
    assert statuses == {
        "deliverables": "PASS",
        "deck_structure": "PASS",
        "placeholders": "PASS",
        "budget": "PASS",
        "materials": "PASS",
    }
    assert report["summary"] == {"pass": 5, "warn": 0, "fail": 0}
    assert len(report["items"]) == 5
    assert len(report["not_checked"]) == len(NOT_CHECKED)
    assert any("真实性" in item for item in report["not_checked"])


def test_placeholder_scan_warns(tmp_path: Path) -> None:
    report = _checks(_artifacts(tmp_path, placeholder=True))
    placeholders = _by_id(report)["placeholders"]
    assert placeholders["status"] == "WARN"
    assert "待补充" in placeholders["detail"]
    assert report["summary"]["warn"] == 1


def test_missing_docx_warns_but_pptx_structure_still_checked(tmp_path: Path) -> None:
    report = _checks(_artifacts(tmp_path, with_docx=False))
    items = _by_id(report)
    assert items["deliverables"]["status"] == "WARN"
    assert "DOCX" in items["deliverables"]["detail"]
    assert items["deck_structure"]["status"] == "PASS"


def test_too_few_slides_fails_structure(tmp_path: Path) -> None:
    report = _checks(_artifacts(tmp_path, slides=5))
    structure = _by_id(report)["deck_structure"]
    assert structure["status"] == "FAIL"
    assert "5 页" in structure["detail"]
    assert report["summary"]["fail"] == 1


def test_missing_topics_warn(tmp_path: Path) -> None:
    skill = SkillService().resolve("defense-deck")
    assert skill is not None
    pptx_path = tmp_path / "no-topics.pptx"
    pptx_path.write_bytes(
        build_pptx("无主题", [{"title": f"页 {i}", "bullets": []} for i in range(10)])
    )
    report = run_deterministic_checks(
        skill=skill,
        artifacts=[ArtifactFile("a", "无主题.pptx", "application/pptx", 1, pptx_path)],
        steps=[],
        sources=[],
        material_count=0,
        included_materials=[],
    )
    structure = _by_id(report)["deck_structure"]
    assert structure["status"] == "WARN"
    assert "未检测到主题" in structure["detail"]
    assert _by_id(report)["materials"]["status"] == "WARN"


def test_budget_warns_on_extra_artifacts_and_search_without_permission(tmp_path: Path) -> None:
    artifacts = _artifacts(tmp_path)
    extra = ArtifactFile(
        id="a-extra",
        name="额外.pdf",
        mime_type="application/pdf",
        size=1,
        path=tmp_path / "none.pdf",
    )
    report = _checks(
        artifacts + [extra],
        steps=[{"type": "search", "query": "x", "count": 1}],
        sources=[{"title": "s", "url": "https://example.com"}],
    )
    budget = _by_id(report)["budget"]
    assert budget["status"] == "WARN"
    assert "产物 3 个" in budget["detail"]
    assert "技能未允许搜索" in budget["detail"]


def test_delivery_package_contains_whitelisted_files_and_hashes(tmp_path: Path) -> None:
    artifacts = _artifacts(tmp_path)
    checks = _checks(artifacts)
    skill = SkillService().resolve("defense-deck")
    assert skill is not None
    material_path = tmp_path / "README.md"
    material_path.write_text("项目资料内容", encoding="utf-8")
    run = {
        "id": "run1234567890",
        "project_id": "project123456",
        "session_id": "proj-run-1",
        "provider": "deepseek",
        "model": "deepseek-chat",
        "skill_id": "defense-deck",
        "skill_version": "1.0.0",
        "instruction": "整理答辩 PPT 和讲稿",
        "elapsed_ms": 4321,
        "steps": [],
        "sources": [],
        "files": [{"id": "a-pptx", "name": "MachineFX答辩.pptx"}],
        "checks": checks,
        "status": "succeeded",
        "created_at": "2026-12-28T05:00:00+00:00",
    }
    project = {
        "id": "project123456",
        "name": "MachineFX 答辩",
        "goal": "把答辩整理成 PPT 和讲稿",
        "acceptance": ["8–12 页", "有讲稿"],
        "out_of_scope": "不写新功能",
        "instructions": "每页最多三条要点",
        "default_provider": None,
    }
    data = build_delivery_package(
        project=project,
        skill=skill,
        run=run,
        artifacts=artifacts,
        materials=[MaterialFile("m1", "README.md", material_path.stat().st_size, material_path)],
    )
    assert data.startswith(b"PK")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = set(archive.namelist())
        assert {
            "README.md",
            "manifest.json",
            "check-report.md",
            "sources.md",
            "review-checklist.md",
            "deliverables/artifact-01.pptx",
            "deliverables/artifact-02.docx",
        } <= names
        assert not any(".env" in name or "provider_keys" in name for name in names)
        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
        assert manifest["schema"] == "machinefx.delivery/1"
        assert manifest["skill"]["id"] == "defense-deck"
        assert manifest["project"]["goal"] == "把答辩整理成 PPT 和讲稿"
        assert manifest["run"]["id"] == "run1234567890"
        assert manifest["run"]["checks"]["summary"]["pass"] == 5
        assert manifest["not_checked"]
        files = manifest["run"]["files"]
        assert [item["name"] for item in files] == ["MachineFX答辩.pptx", "逐页讲稿与问答.docx"]
        assert files[0]["bundle_path"] == "deliverables/artifact-01.pptx"
        assert len(files[0]["sha256"]) == 64
        assert archive.read("deliverables/artifact-01.pptx") == artifacts[0].path.read_bytes()
        report = archive.read("check-report.md").decode("utf-8")
        assert "PASS" in report and "未检查项" in report
        assert "真实性" in report
        checklist = archive.read("review-checklist.md").decode("utf-8")
        assert "- [ ]" in checklist and "人工复核" in checklist
        sources_md = archive.read("sources.md").decode("utf-8")
        assert "没有可列出的联网来源" in sources_md
        assert manifest["materials"][0]["name"] == "README.md"
        assert len(manifest["materials"][0]["sha256"]) == 64
