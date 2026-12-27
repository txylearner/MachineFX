"""服务端文档生成器：把结构化参数直接生成为 docx / pptx / pdf / xlsx。

这些函数是纯函数，不访问模型、数据库或网络，方便离线测试。
输入来自 Agent 的 tool_call 参数，因此在数量和长度上都做了上限保护。
"""

from __future__ import annotations

import html
import io
import re
from typing import Any

MAX_SECTIONS = 60
MAX_SLIDES = 30
MAX_SHEETS = 20
MAX_ITEMS = 80
MAX_TEXT = 4000


def _text(value: Any, *, limit: int = MAX_TEXT) -> str:
    value = "" if value is None else str(value)
    value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", value).strip()
    return value[:limit]


def _list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        return [value]
    return []


def _normalize_sections(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise ValueError("sections 必须是数组")
    if len(value) > MAX_SECTIONS:
        raise ValueError(f"sections 不能超过 {MAX_SECTIONS} 节")
    sections: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            raise ValueError("sections 的每一项必须是对象")
        paragraphs = [
            _text(text) for text in _list(item.get("paragraphs"))[:MAX_ITEMS] if _text(text)
        ]
        bullets = [
            _text(text) for text in _list(item.get("bullets"))[:MAX_ITEMS] if _text(text)
        ]
        sections.append(
            {
                "heading": _text(item.get("heading"), limit=200),
                "paragraphs": paragraphs,
                "bullets": bullets,
            }
        )
    return sections


def build_docx(title: str, sections: Any) -> bytes:
    """生成 Word .docx 字节。"""
    from docx import Document

    document = Document()
    clean_title = _text(title, limit=200) or "文档"
    document.core_properties.title = clean_title
    document.add_heading(clean_title, level=0)
    for section in _normalize_sections(sections):
        if section["heading"]:
            document.add_heading(section["heading"], level=1)
        for paragraph in section["paragraphs"]:
            document.add_paragraph(paragraph)
        for bullet in section["bullets"]:
            document.add_paragraph(bullet, style="List Bullet")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def build_pptx(title: str, slides: Any) -> bytes:
    """生成 16:9 的 PowerPoint .pptx 字节；slides 中每一项对应一页。"""
    from pptx import Presentation
    from pptx.util import Inches, Pt

    if not isinstance(slides, list):
        raise ValueError("slides 必须是数组")
    if not slides:
        raise ValueError("slides 不能为空")
    if len(slides) > MAX_SLIDES:
        raise ValueError(f"slides 不能超过 {MAX_SLIDES} 页")

    presentation = Presentation()
    presentation.slide_width = Inches(13.333)
    presentation.slide_height = Inches(7.5)
    clean_title = _text(title, limit=200) or "演示文稿"
    presentation.core_properties.title = clean_title

    for item in slides:
        if not isinstance(item, dict):
            raise ValueError("slides 的每一项必须是对象")
        page_title = _text(item.get("title"), limit=200) or " "
        bullets = [
            _text(text, limit=1000)
            for text in _list(item.get("bullets"))[:20]
            if _text(text)
        ]
        if bullets:
            slide = presentation.slides.add_slide(presentation.slide_layouts[1])
            slide.shapes.title.text = page_title
            frame = slide.placeholders[1].text_frame
            frame.clear()
            for index, bullet in enumerate(bullets):
                paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
                paragraph.text = bullet
                paragraph.level = 0
                for run in paragraph.runs:
                    run.font.size = Pt(18)
        else:
            slide = presentation.slides.add_slide(presentation.slide_layouts[0])
            slide.shapes.title.text = page_title
            if len(slide.placeholders) > 1:
                slide.placeholders[1].text = "MachineFX · 多模型 Agent"
    buffer = io.BytesIO()
    presentation.save(buffer)
    return buffer.getvalue()


def build_pdf(title: str, sections: Any) -> bytes:
    """生成 PDF 字节。使用 ReportLab 内置的 STSong-Light CID 中文字体。"""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    clean_title = _text(title, limit=200) or "文档"
    styles = {
        "title": ParagraphStyle(
            "Title", fontName="STSong-Light", fontSize=22, leading=30, spaceAfter=16
        ),
        "heading": ParagraphStyle(
            "Heading", fontName="STSong-Light", fontSize=15, leading=22,
            spaceBefore=10, spaceAfter=8,
        ),
        "body": ParagraphStyle(
            "Body", fontName="STSong-Light", fontSize=11, leading=18, spaceAfter=6
        ),
        "bullet": ParagraphStyle(
            "Bullet", fontName="STSong-Light", fontSize=11, leading=18,
            leftIndent=14, firstLineIndent=-10, spaceAfter=4,
        ),
    }
    story: list[Any] = [Paragraph(html.escape(clean_title), styles["title"])]
    for section in _normalize_sections(sections):
        if section["heading"]:
            story.append(Paragraph(html.escape(section["heading"]), styles["heading"]))
        for paragraph in section["paragraphs"]:
            story.append(
                Paragraph(html.escape(paragraph).replace("\n", "<br/>"), styles["body"])
            )
        for bullet in section["bullets"]:
            story.append(Paragraph("• " + html.escape(bullet), styles["bullet"]))
    story.append(Spacer(1, 6))

    def footer(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFont("STSong-Light", 9)
        canvas.drawRightString(A4[0] - 18 * mm, 12 * mm, f"第 {doc.page} 页")
        canvas.restoreState()

    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
        title=clean_title,
        author="MachineFX",
    )
    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


def _cell_value(value: Any) -> Any:
    if value is None or isinstance(value, (int, float, bool)):
        return value
    return _text(value, limit=1000)


def _sheet_name(raw: Any, index: int, used: set[str]) -> str:
    name = re.sub(r"[\\/*?:\[\]]", "", _text(raw, limit=31)) or f"Sheet{index}"
    name = name[:31]
    base = name
    suffix = 2
    while name.lower() in used:
        extra = f"_{suffix}"
        name = base[: 31 - len(extra)] + extra
        suffix += 1
    used.add(name.lower())
    return name


def build_xlsx(title: str, sheets: Any) -> bytes:
    """生成 Excel .xlsx 字节；sheets 每项包含 name / headers / rows。"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    if not isinstance(sheets, list):
        raise ValueError("sheets 必须是数组")
    if not sheets:
        raise ValueError("sheets 不能为空")
    if len(sheets) > MAX_SHEETS:
        raise ValueError(f"sheets 不能超过 {MAX_SHEETS} 个")

    workbook = Workbook()
    workbook.remove(workbook.active)
    workbook.properties.title = _text(title, limit=200) or "表格"
    used: set[str] = set()
    for index, item in enumerate(sheets, start=1):
        if not isinstance(item, dict):
            raise ValueError("sheets 的每一项必须是对象")
        worksheet = workbook.create_sheet(_sheet_name(item.get("name"), index, used))
        headers = [_text(value, limit=200) for value in _list(item.get("headers"))[:50]]
        rows = _list(item.get("rows"))
        if len(rows) > 500:
            raise ValueError("每个 sheet 的 rows 不能超过 500 行")
        start_row = 1
        if headers:
            for column, header in enumerate(headers, start=1):
                cell = worksheet.cell(row=1, column=column, value=header)
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="4F6BED")
                cell.alignment = Alignment(vertical="center")
            worksheet.freeze_panes = "A2"
            start_row = 2
        widths = [max(10, len(header) * 2) for header in headers]
        for row_index, row in enumerate(rows, start=start_row):
            values = row if isinstance(row, list) else [row]
            for column, value in enumerate(values[:50], start=1):
                converted = _cell_value(value)
                worksheet.cell(row=row_index, column=column, value=converted)
                if column > len(widths):
                    widths.append(10)
                widths[column - 1] = max(
                    widths[column - 1], min(len(str(converted or "")), 40) * 2
                )
        for column, width in enumerate(widths, start=1):
            worksheet.column_dimensions[get_column_letter(column)].width = min(width, 50)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
