"""交付前确定性检查与交付包（zip）构建。

这里只做规则检查：不调用模型、不做主观评分。检查报告同时列出未检查项；
哈希只证明包内文件未变，不证明内容真实或作者身份。
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from docx import Document
from pptx import Presentation

from ..core.clock import utc_now_iso
from .skill_service import Skill

MAX_DELIVERABLES = 2
MAX_SEARCH_STEPS = 1
PLACEHOLDER_PATTERN = re.compile(r"(?i)(TODO|TBD|待补充|待完善|待确认|XXX|Lorem ipsum)")

NOT_CHECKED = [
    "内容真实性与数据准确性（未逐条核对原始来源）",
    "搜索来源是否真正支持结论（当前搜索只有摘要，未抓取全文）",
    "版权、引用规范与学术诚信（需人工确认）",
    "隐私与脱敏（需确认材料/产物不含敏感信息）",
    "排版美观、演示节奏与现场表达效果",
    "是否完全符合任课教师/评审的全部要求",
]

DEFENSE_DECK_TOPICS: dict[str, tuple[str, ...]] = {
    "问题与目标": ("问题", "背景", "目标", "选题", "痛点"),
    "方案与架构": ("方案", "架构", "设计", "实现", "技术", "系统"),
    "验证与证据": ("验证", "测试", "结果", "演示", "证据", "数据"),
    "限制与下一步": ("限制", "不足", "局限", "改进", "下一步", "未来", "展望"),
}


@dataclass
class ArtifactFile:
    id: str
    name: str
    mime_type: str
    size: int
    path: Path | None


@dataclass
class MaterialFile:
    id: str
    name: str
    size: int
    path: Path | None


@dataclass
class ParsedArtifact:
    name: str
    kind: str
    slides: int = 0
    paragraphs: int = 0
    texts: list[str] | None = None
    error: str | None = None

    def __post_init__(self) -> None:
        if self.texts is None:
            self.texts = []


def sha256_file(path: Path | None) -> str | None:
    if path is None or not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _shape_texts(shapes: Any) -> list[str]:
    texts: list[str] = []
    for shape in shapes:
        if getattr(shape, "has_text_frame", False):
            value = str(shape.text_frame.text or "").strip()
            if value:
                texts.append(value)
        if getattr(shape, "has_table", False):
            for row in shape.table.rows:
                cells = [str(cell.text or "").strip() for cell in row.cells]
                if any(cells):
                    texts.append(" | ".join(cells))
    return texts


def extract_artifact(artifact: ArtifactFile) -> ParsedArtifact:
    """按扩展名用 python-pptx / python-docx 回读；其他类型只检查文件存在与大小。"""
    name = artifact.name or "未命名产物"
    lower = name.lower()
    if artifact.path is None or not artifact.path.is_file():
        return ParsedArtifact(name=name, kind="missing", error="文件不存在")
    try:
        if lower.endswith(".pptx"):
            presentation = Presentation(str(artifact.path))
            texts: list[str] = []
            for slide in presentation.slides:
                texts.extend(_shape_texts(slide.shapes))
            return ParsedArtifact(
                name=name, kind="pptx", slides=len(presentation.slides), texts=texts
            )
        if lower.endswith(".docx"):
            document = Document(str(artifact.path))
            texts = [p.text.strip() for p in document.paragraphs if p.text.strip()]
            for table in document.tables:
                for row in table.rows:
                    cells = [cell.text.strip() for cell in row.cells]
                    if any(cells):
                        texts.append(" | ".join(cells))
            return ParsedArtifact(
                name=name,
                kind="docx",
                paragraphs=len(document.paragraphs),
                texts=texts,
            )
        if artifact.size <= 0:
            return ParsedArtifact(name=name, kind="other", error="文件为空")
        return ParsedArtifact(name=name, kind="other")
    except Exception as exc:
        return ParsedArtifact(name=name, kind="error", error=type(exc).__name__)


def _check(check_id: str, label: str, status: str, detail: str) -> dict[str, str]:
    return {"id": check_id, "label": label, "status": status, "detail": detail}


def run_deterministic_checks(
    *,
    skill: Skill,
    artifacts: list[ArtifactFile],
    steps: list[dict[str, Any]],
    sources: list[dict[str, Any]],
    material_count: int,
    included_materials: list[dict[str, Any]],
) -> dict[str, Any]:
    """对一次成功运行做 5 项确定性检查，返回可序列化的检查报告。"""
    parsed = [extract_artifact(item) for item in artifacts]
    items: list[dict[str, str]] = []

    # 1) 交付物可读取
    if not artifacts:
        items.append(_check("deliverables", "交付物可读取", "FAIL", "本次运行没有生成任何文件"))
    else:
        broken = [f"{p.name}（{p.error}）" for p in parsed if p.error]
        has_pptx = any(p.kind == "pptx" and not p.error for p in parsed)
        has_docx = any(p.kind == "docx" and not p.error for p in parsed)
        if broken:
            items.append(_check("deliverables", "交付物可读取", "FAIL", "无法读取：" + "、".join(broken)))
        elif has_pptx and has_docx:
            slide_total = sum(p.slides for p in parsed if p.kind == "pptx")
            items.append(
                _check(
                    "deliverables",
                    "交付物可读取",
                    "PASS",
                    f"{len(artifacts)} 个产物均可回读；PPTX {slide_total} 页，讲稿 DOCX 已生成",
                )
            )
        else:
            missing = []
            if not has_pptx:
                missing.append("PPTX")
            if not has_docx:
                missing.append("讲稿 DOCX")
            items.append(
                _check(
                    "deliverables",
                    "交付物可读取",
                    "WARN",
                    f"产物可读取，但未发现约定的 {'、'.join(missing)}；请确认 Skill 是否完整执行",
                )
            )

    # 2) 答辩 PPT 结构（仅 defense-deck；8–12 页 + 关键主题）
    pptx_parsed = [p for p in parsed if p.kind == "pptx" and not p.error]
    if not pptx_parsed:
        items.append(_check("deck_structure", "答辩 PPT 结构", "FAIL", "未找到可读取的 PPTX，无法检查页数与主题"))
    else:
        deck = pptx_parsed[0]
        text_all = "\n".join(deck.texts or [])
        missing_topics = [
            label
            for label, keywords in DEFENSE_DECK_TOPICS.items()
            if not any(keyword in text_all for keyword in keywords)
        ]
        page_ok = 8 <= deck.slides <= 12
        if not page_ok:
            items.append(
                _check(
                    "deck_structure",
                    "答辩 PPT 结构",
                    "FAIL",
                    f"{deck.slides} 页，不在 8–12 页约定范围；请按 Skill 要求调整",
                )
            )
        elif missing_topics:
            items.append(
                _check(
                    "deck_structure",
                    "答辩 PPT 结构",
                    "WARN",
                    f"{deck.slides} 页；未检测到主题：{'、'.join(missing_topics)}（关键词未命中，建议人工确认）",
                )
            )
        else:
            items.append(
                _check(
                    "deck_structure",
                    "答辩 PPT 结构",
                    "PASS",
                    f"{deck.slides} 页（8–12 页）；{len(DEFENSE_DECK_TOPICS)} 个关键主题均有命中",
                )
            )

    # 3) 占位符/未完成词扫描
    scan_hits = 0
    hit_files: list[str] = []
    for item in parsed:
        if item.error or not item.texts:
            continue
        joined = "\n".join(item.texts)
        matches = PLACEHOLDER_PATTERN.findall(joined)
        if matches:
            scan_hits += len(matches)
            hit_files.append(item.name)
    if scan_hits:
        items.append(
            _check(
                "placeholders",
                "占位符与待补充扫描",
                "WARN",
                f"发现 {scan_hits} 处 TODO/TBD/待补充 等标记（{'、'.join(hit_files)}）；请人工补齐或确认",
            )
        )
    elif any(not p.error and p.texts for p in parsed):
        items.append(_check("placeholders", "占位符与待补充扫描", "PASS", "未发现 TODO/TBD/待补充/待确认 等占位词"))
    else:
        items.append(_check("placeholders", "占位符与待补充扫描", "WARN", "没有可扫描的文本，无法检查占位词"))

    # 4) 产物/搜索预算与工具范围核对
    budget_issues: list[str] = []
    if len(artifacts) > MAX_DELIVERABLES:
        budget_issues.append(f"产物 {len(artifacts)} 个 > 上限 {MAX_DELIVERABLES}")
    search_allowed = "search_web" in skill.tools
    if not search_allowed and steps:
        budget_issues.append(f"技能未允许搜索，但出现 {len(steps)} 个搜索步骤")
    if search_allowed and len(steps) > MAX_SEARCH_STEPS:
        budget_issues.append(f"搜索步骤 {len(steps)} > 上限 {MAX_SEARCH_STEPS}")
    if not search_allowed and sources:
        budget_issues.append(f"技能未允许搜索，但出现 {len(sources)} 条来源")
    suffix_to_tool = {
        ".pptx": "create_pptx",
        ".docx": "create_docx",
        ".pdf": "create_pdf",
        ".xlsx": "create_xlsx",
    }
    disallowed_artifacts = [
        item.name
        for item in artifacts
        if suffix_to_tool.get(Path(item.name).suffix.lower(), "") not in skill.tools
    ]
    if disallowed_artifacts:
        budget_issues.append("产物类型不在允许工具内：" + "、".join(disallowed_artifacts))
    if budget_issues:
        items.append(_check("budget", "产物与工具预算", "WARN", "；".join(budget_issues)))
    else:
        items.append(
            _check(
                "budget",
                "产物与工具预算",
                "PASS",
                f"产物 {len(artifacts)} ≤ {MAX_DELIVERABLES}；搜索步骤 {len(steps)}；白名单工具：{'、'.join(skill.tools) or '无'}",
            )
        )

    # 5) 项目资料是否实际注入
    if material_count == 0:
        items.append(
            _check(
                "materials",
                "项目资料使用",
                "WARN",
                "项目未提供资料；内容主要依赖模型知识与项目目标，请人工核对",
            )
        )
    elif included_materials:
        names = "、".join(str(item.get("name")) for item in included_materials)
        chars = sum(int(item.get("chars", 0)) for item in included_materials)
        truncated = sum(1 for item in included_materials if item.get("truncated"))
        items.append(
            _check(
                "materials",
                "项目资料使用",
                "PASS",
                f"本次注入 {len(included_materials)}/{material_count} 篇资料（共 {chars} 字，{truncated} 篇截断）：{names}",
            )
        )
    else:
        items.append(
            _check(
                "materials",
                "项目资料使用",
                "WARN",
                "项目有资料，但本次没有注入任何正文（可能为空文件或预算用尽）",
            )
        )

    summary = {
        "pass": sum(1 for item in items if item["status"] == "PASS"),
        "warn": sum(1 for item in items if item["status"] == "WARN"),
        "fail": sum(1 for item in items if item["status"] == "FAIL"),
    }
    return {"summary": summary, "items": items, "not_checked": list(NOT_CHECKED)}


def _markdown_check_report(project: dict[str, Any], skill: Skill, run: dict[str, Any]) -> str:
    checks = run.get("checks") or {}
    lines = [
        "# 交付前确定性检查报告",
        "",
        f"- 项目：{project.get('name') or '未命名'}",
        f"- 问题：{project.get('goal') or ''}",
        f"- Skill：{skill.id}@{skill.version}（{skill.meta.name}）",
        f"- 运行：{run.get('id') or ''}；模型：{run.get('provider')}/{run.get('model')}",
        f"- 检查时间（UTC）：{utc_now_iso()}",
        "",
        "## 检查结果",
        "",
        "| 检查项 | 结果 | 说明 |",
        "| --- | --- | --- |",
    ]
    for item in checks.get("items") or []:
        detail = str(item.get("detail") or "").replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {item.get('label')} | {item.get('status')} | {detail} |")
    summary = checks.get("summary") or {}
    lines.extend([
        "",
        f"汇总：PASS {summary.get('pass', 0)} / WARN {summary.get('warn', 0)} / FAIL {summary.get('fail', 0)}。",
        "",
        "## 未检查项（必须人工复核）",
        "",
        *[f"- [ ] {item}" for item in (checks.get("not_checked") or NOT_CHECKED)],
        "",
        "> 本报告只做确定性规则检查（文件可读、页数/关键词、占位符、预算、资料注入）；",
        "> 不核对事实真伪、不抓取网页全文、不替代版权/学术规范与人工审阅。",
    ])
    return "\n".join(lines) + "\n"


def _markdown_sources(run: dict[str, Any], skill: Skill) -> str:
    sources = run.get("sources") or []
    lines = ["# 来源清单", ""]
    if not sources:
        lines.extend([
            "本次运行没有可列出的联网来源（Skill 白名单未启用搜索，或搜索未返回结果）。",
            "若未来启用搜索，来源会在这里列出标题与链接；当前搜索接口只返回摘要，未抓取网页全文。",
        ])
    else:
        lines.append(f"本次运行共 {len(sources)} 条来源（仅标题/链接，未抓取全文；未核验其支持性）：")
        lines.append("")
        for index, item in enumerate(sources, start=1):
            lines.append(f"{index}. {item.get('title') or '(无标题)'} — {item.get('url') or ''}")
    return "\n".join(lines) + "\n"


def _markdown_review_checklist() -> str:
    return "\n".join([
        "# 人工复核清单",
        "",
        "> 本清单不自动勾选；请在交差前逐项人工确认。",
        "",
        "- [ ] 事实与数据与项目资料/原始来源一致，无编造指标",
        "- [ ] 所有“待补充/待确认”已补齐或从交付物移除",
        "- [ ] 引用与来源规范，未把搜索摘要当成全文事实",
        "- [ ] 无版权、隐私、学术诚信问题",
        "- [ ] 符合任课教师/评审对页数、结构、时长、文件格式的全部要求",
        "- [ ] 已本人通读、试讲，并确认 PPT 与讲稿一致",
        "- [ ] 上传/提交前已确认不包含敏感信息",
        "",
        "复核人：____________________　日期：____________________",
        "",
    ])


def _markdown_readme(project: dict[str, Any], skill: Skill, run: dict[str, Any]) -> str:
    return "\n".join([
        "# MachineFX 交付包",
        "",
        f"项目：{project.get('name') or '未命名'}",
        f"问题：{project.get('goal') or ''}",
        f"Skill：{skill.id}@{skill.version}（{skill.meta.name}）",
        f"模型：{run.get('provider')}/{run.get('model')}",
        "",
        "## 包内文件",
        "",
        "- `deliverables/`：本次运行生成的交付物（见 manifest.json 的 artifacts 映射）；",
        "- `manifest.json`：项目契约、Skill 版本、模型、耗时、步骤、来源、产物 SHA-256、检查结果；",
        "- `check-report.md`：规则自检结果与未检查项；",
        "- `sources.md`：来源清单（没有来源时会明确说明）；",
        "- `review-checklist.md`：提交前必须人工核对的清单。",
        "",
        "## 能证明什么 / 不能证明什么",
        "",
        "- 能：这次运行使用的项目目标、Skill 版本、模型、耗时、规则检查结果；包内文件与 manifest 哈希一致（未被改动）。",
        "- 不能：内容真实、来源可靠、引用确实支持结论、作者身份、学术合规；模型输出具有随机性，本包不可逐字复现，只能复查记录与文件。",
        "- 本包不包含 `.env`、API Key、数据库、完整聊天记录或原始项目资料全文。",
        "",
        "校验文件哈希：在解压目录运行 Python（替换文件名）：`python -c \"import hashlib;print(hashlib.sha256(open('deliverables/artifact-01.pptx','rb').read()).hexdigest())\"`，与 manifest.json 的 sha256 对比。",
        "",
    ])


def _bundle_name(index: int, original: str) -> str:
    suffix = Path(original).suffix.lower()
    allowed = {".pptx", ".docx", ".pdf", ".xlsx"}
    if suffix not in allowed:
        suffix = ".bin"
    return f"deliverables/artifact-{index:02d}{suffix}"


def build_delivery_package(
    *,
    project: dict[str, Any],
    skill: Skill,
    run: dict[str, Any],
    artifacts: list[ArtifactFile],
    materials: list[MaterialFile],
    generated_at: str | None = None,
) -> bytes:
    """把一次成功运行打成交付包；只包含白名单中的产物与结构化元数据。"""
    checks = run.get("checks")
    if not isinstance(checks, dict):
        raise ValueError("运行缺少检查结果，不能构建交付包")
    stamp = generated_at or utc_now_iso()
    artifact_entries: list[dict[str, Any]] = []
    bundle_payloads: list[tuple[str, bytes]] = []
    for index, artifact in enumerate(artifacts, start=1):
        if artifact.path is None or not artifact.path.is_file():
            raise FileNotFoundError(f"产物文件不存在：{artifact.name}")
        data = artifact.path.read_bytes()
        bundle_path = _bundle_name(index, artifact.name)
        bundle_payloads.append((bundle_path, data))
        artifact_entries.append(
            {
                "id": artifact.id,
                "name": artifact.name,
                "mime_type": artifact.mime_type,
                "size": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "bundle_path": bundle_path,
            }
        )
    material_entries = [
        {
            "id": item.id,
            "name": item.name,
            "size": item.size,
            "sha256": sha256_file(item.path),
        }
        for item in materials
    ]
    manifest = {
        "schema": "machinefx.delivery/1",
        "generated_at": stamp,
        "project": {
            "id": project.get("id"),
            "name": project.get("name"),
            "goal": project.get("goal"),
            "acceptance": project.get("acceptance") or [],
            "out_of_scope": project.get("out_of_scope") or "",
            "instructions": project.get("instructions") or "",
            "default_provider": project.get("default_provider"),
        },
        "skill": {
            "id": skill.id,
            "version": skill.version,
            "name": skill.meta.name,
            "tools": list(skill.tools),
        },
        "run": {
            "id": run.get("id"),
            "session_id": run.get("session_id"),
            "provider": run.get("provider"),
            "model": run.get("model"),
            "skill_id": run.get("skill_id"),
            "skill_version": run.get("skill_version"),
            "instruction": run.get("instruction"),
            "elapsed_ms": run.get("elapsed_ms"),
            "status": run.get("status"),
            "created_at": run.get("created_at"),
            "steps": run.get("steps") or [],
            "sources": run.get("sources") or [],
            "files": artifact_entries,
            "checks": checks,
        },
        "materials": material_entries,
        "not_checked": checks.get("not_checked") or list(NOT_CHECKED),
    }
    readme = _markdown_readme(project, skill, run)
    check_report = _markdown_check_report(project, skill, run)
    sources_md = _markdown_sources(run, skill)
    review_md = _markdown_review_checklist()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("README.md", readme)
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        archive.writestr("check-report.md", check_report)
        archive.writestr("sources.md", sources_md)
        archive.writestr("review-checklist.md", review_md)
        for bundle_path, data in bundle_payloads:
            archive.writestr(bundle_path, data)
    return buffer.getvalue()
