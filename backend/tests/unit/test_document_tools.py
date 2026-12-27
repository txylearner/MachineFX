"""Document builders: valid Office/PDF files produced from structured content."""

from __future__ import annotations

import io

import pytest
from docx import Document
from openpyxl import load_workbook
from pptx import Presentation
from pypdf import PdfReader

from chatbot.services.document_tools import build_docx, build_pdf, build_pptx, build_xlsx

SECTIONS = [
    {
        "heading": "概述",
        "paragraphs": ["这是中文段落。"],
        "bullets": ["要点一", "要点二"],
    }
]


def test_build_docx_contains_title_sections_and_bullets() -> None:
    data = build_docx("测试文档", SECTIONS)

    document = Document(io.BytesIO(data))

    assert [paragraph.text for paragraph in document.paragraphs] == [
        "测试文档",
        "概述",
        "这是中文段落。",
        "要点一",
        "要点二",
    ]


def test_build_pptx_keeps_exact_slide_count_and_titles() -> None:
    slides = [
        {"title": "封面", "bullets": []},
        {"title": "第一页", "bullets": ["要点 A", "要点 B"]},
    ]

    data = build_pptx("测试演示", slides)
    presentation = Presentation(io.BytesIO(data))

    assert len(presentation.slides) == 2
    assert [slide.shapes.title.text for slide in presentation.slides] == ["封面", "第一页"]


def test_build_pdf_has_chinese_text_and_page_number() -> None:
    data = build_pdf("测试 PDF", SECTIONS)

    reader = PdfReader(io.BytesIO(data))
    text = reader.pages[0].extract_text() or ""

    assert data.startswith(b"%PDF")
    assert len(reader.pages) == 1
    assert "测试 PDF" in text
    assert "这是中文段落。" in text
    assert "要点一" in text
    assert "第 1 页" in text


def test_build_xlsx_headers_rows_and_sheet_name() -> None:
    sheets = [
        {
            "name": "清单",
            "headers": ["姓名", "分数"],
            "rows": [["张三", 90], ["李四", 85]],
        }
    ]

    data = build_xlsx("测试表格", sheets)
    workbook = load_workbook(io.BytesIO(data))
    worksheet = workbook["清单"]

    assert worksheet["A1"].value == "姓名"
    assert worksheet["B1"].value == "分数"
    assert worksheet["A2"].value == "张三"
    assert worksheet["B2"].value == 90
    assert worksheet.freeze_panes == "A2"


def test_invalid_arguments_raise_value_error() -> None:
    with pytest.raises(ValueError):
        build_docx("x", "not-a-list")
    with pytest.raises(ValueError):
        build_pptx("x", [])
    with pytest.raises(ValueError):
        build_pptx("x", "not-a-list")
    with pytest.raises(ValueError):
        build_pdf("x", "not-a-list")
    with pytest.raises(ValueError):
        build_xlsx("x", [])
