"""给模型看的工具定义（OpenAI tools 协议）。

工具 schema 属于“模型协议”的一部分，所以放在 llm/ 层：
Service 只关心“调用哪个工具、怎么处理结果”，不关心 JSON Schema 长什么样。
"""

from __future__ import annotations

SEARCH_WEB = "search_web"
CREATE_DOCX = "create_docx"
CREATE_PPTX = "create_pptx"
CREATE_PDF = "create_pdf"
CREATE_XLSX = "create_xlsx"
ARTIFACT_TOOLS: tuple[str, ...] = (CREATE_DOCX, CREATE_PPTX, CREATE_PDF, CREATE_XLSX)

SEARCH_WEB_TOOL: dict[str, object] = {
    "type": "function",
    "function": {
        "name": SEARCH_WEB,
        "description": "当需要最新信息、事实核查或用户要求联网搜索时，搜索互联网。",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "搜索关键词"},
                "count": {"type": "integer", "description": "返回结果数量，默认 3"},
            },
            "required": ["query"],
        },
    },
}

CREATE_DOCX_TOOL: dict[str, object] = {
    "type": "function",
    "function": {
        "name": CREATE_DOCX,
        "description": (
            "生成可下载的 Word (.docx) 文档。用户要求写报告、方案、总结、文章、简历等文档时调用。"
            "sections 是正文章节数组；工具返回真实文件名和下载链接，请把文件名告知用户，不要编造链接。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "文档标题，也用于文件名"},
                "sections": {
                    "type": "array",
                    "description": "按章节组织的正文",
                    "items": {
                        "type": "object",
                        "properties": {
                            "heading": {"type": "string", "description": "章节标题，可为空"},
                            "paragraphs": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "段落列表",
                            },
                            "bullets": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "要点列表",
                            },
                        },
                    },
                },
            },
            "required": ["title", "sections"],
        },
    },
}

CREATE_PPTX_TOOL: dict[str, object] = {
    "type": "function",
    "function": {
        "name": CREATE_PPTX,
        "description": (
            "生成可下载的 PowerPoint (.pptx) 演示文稿。slides 中每一项对应一页（包括封面页），"
            "封面页的 bullets 传空数组；要 10 页就传 10 个 slides 项。生成后工具返回真实文件名与下载链接，"
            "请把文件名告知用户，不要编造链接。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "演示文稿标题，也用于文件名"},
                "slides": {
                    "type": "array",
                    "description": "逐页内容；每项是一页幻灯片",
                    "items": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string", "description": "本页标题"},
                            "bullets": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "本页要点；空数组表示标题页",
                            },
                        },
                    },
                },
            },
            "required": ["title", "slides"],
        },
    },
}

CREATE_PDF_TOOL: dict[str, object] = {
    "type": "function",
    "function": {
        "name": CREATE_PDF,
        "description": (
            "生成可下载的 PDF 文档。适合导出排版稳定的报告或文档；sections 结构与 create_docx 相同。"
            "工具返回真实文件名与下载链接，请把文件名告知用户，不要编造链接。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "文档标题，也用于文件名"},
                "sections": {
                    "type": "array",
                    "description": "按章节组织的正文",
                    "items": {
                        "type": "object",
                        "properties": {
                            "heading": {"type": "string", "description": "章节标题，可为空"},
                            "paragraphs": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "段落列表",
                            },
                            "bullets": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "要点列表",
                            },
                        },
                    },
                },
            },
            "required": ["title", "sections"],
        },
    },
}

CREATE_XLSX_TOOL: dict[str, object] = {
    "type": "function",
    "function": {
        "name": CREATE_XLSX,
        "description": (
            "生成可下载的 Excel (.xlsx) 表格。每个 sheet 可包含 name、headers（表头字符串数组）和 rows"
            "（每行是单元格数组）。工具返回真实文件名与下载链接，请把文件名告知用户，不要编造链接。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "表格标题，也用于文件名"},
                "sheets": {
                    "type": "array",
                    "description": "工作表列表",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string", "description": "工作表名"},
                            "headers": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "表头",
                            },
                            "rows": {
                                "type": "array",
                                "description": "数据行，每行是一个单元格数组",
                                "items": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                },
                            },
                        },
                    },
                },
            },
            "required": ["title", "sheets"],
        },
    },
}

TOOLS: list[dict[str, object]] = [
    SEARCH_WEB_TOOL,
    CREATE_DOCX_TOOL,
    CREATE_PPTX_TOOL,
    CREATE_PDF_TOOL,
    CREATE_XLSX_TOOL,
]

# ---- 工具名索引：Skill 只能在这 5 个内置工具里收窄允许集合 ----
TOOL_BY_NAME: dict[str, dict[str, object]] = {
    str(tool["function"]["name"]): tool  # type: ignore[index]
    for tool in TOOLS
}
ALL_TOOL_NAMES: tuple[str, ...] = tuple(TOOL_BY_NAME)


def tool_specs_for(
    names: list[str] | tuple[str, ...] | None = None,
) -> list[dict[str, object]]:
    """按允许的工具名筛选 schema；None 表示保持现状的全部工具。"""
    if names is None:
        return list(TOOLS)
    return [TOOL_BY_NAME[name] for name in names if name in TOOL_BY_NAME]
