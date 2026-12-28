"""本地 R1 受约束 JSON 工具适配器（不依赖真实 Ollama）。"""

from __future__ import annotations

import json

from chatbot.core.config import Settings
from chatbot.llm.chat import should_use_local_json_tools
from chatbot.llm.providers import resolve_provider
from chatbot.llm.tools import tool_specs_for
from chatbot.repositories.search_repository import SearchResult
from chatbot.services.agent_loop import run_agent
from tests.harness import (
    FakeAgentClient,
    FakeSearchRepository,
    completion,
    message,
)

BASE_MESSAGES = [
    {"role": "system", "content": "系统提示"},
    {"role": "user", "content": "请按技能生成交付物"},
]


class FakeArtifacts:
    def __init__(self, fail_times: dict[str, int] | None = None) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.fail_times = dict(fail_times or {})

    def create_from_tool(self, name: str, args: dict) -> dict:
        self.calls.append((name, dict(args)))
        if self.fail_times.get(name, 0) > 0:
            self.fail_times[name] -= 1
            raise RuntimeError("生成失败")
        return {
            "id": f"file-{len(self.calls)}",
            "kind": "artifact",
            "name": f"{args.get('title', '文件')}.out",
            "mime_type": "application/octet-stream",
            "size": 123,
            "download_url": f"/api/files/file-{len(self.calls)}/download",
            "created_at": "2026-12-28T00:00:00+00:00",
        }


def _json_response(payload: dict) -> object:
    return completion(message(content=json.dumps(payload, ensure_ascii=False)))


def _run(client: FakeAgentClient, search: FakeSearchRepository, **kwargs):
    return run_agent(
        BASE_MESSAGES,
        client=client,
        model="deepseek-r1:8b",
        search=search,
        json_tool_adapter=True,
        **kwargs,
    )


def test_required_tools_flow_uses_schema_and_sanitizes_arguments() -> None:
    client = FakeAgentClient(
        [
            _json_response(
                {
                    "action": "tool",
                    "tool": "create_pptx",
                    "arguments": {
                        "title": "T",
                        "slides": [{"title": "封面", "bullets": []}],
                        "extra": "drop",
                    },
                }
            ),
            _json_response(
                {
                    "action": "tool",
                    "tool": "create_docx",
                    "arguments": {
                        "title": "S",
                        "sections": [{"heading": "h", "paragraphs": ["p"], "bullets": []}],
                        "slides": [{"title": "噪声"}],
                    },
                }
            ),
        ]
    )
    artifacts = FakeArtifacts()
    search = FakeSearchRepository()

    run = _run(
        client,
        search,
        tools=tool_specs_for(["create_pptx", "create_docx"]),
        artifacts=artifacts,
        allowed_tools=["create_pptx", "create_docx"],
    )

    assert "已生成交付物" in run.reply and "T.out" in run.reply and "S.out" in run.reply
    assert len(run.files) == 2
    assert [item["name"] for item in run.files] == ["T.out", "S.out"]
    assert artifacts.calls[0][0] == "create_pptx"
    assert "extra" not in artifacts.calls[0][1]
    assert artifacts.calls[0][1]["title"] == "T"
    assert artifacts.calls[1][0] == "create_docx"
    assert "slides" not in artifacts.calls[1][1]
    assert artifacts.calls[1][1]["sections"][0]["heading"] == "h"

    calls = client.completions.calls
    assert len(calls) == 2
    assert all("tools" not in call for call in calls)
    assert calls[0]["response_format"]["type"] == "json_schema"
    assert calls[1]["response_format"]["type"] == "json_schema"
    assert calls[0]["max_tokens"] == 8192 and calls[1]["max_tokens"] == 8192
    first_schema = calls[0]["response_format"]["json_schema"]["schema"]
    second_schema = calls[1]["response_format"]["json_schema"]["schema"]
    assert first_schema["properties"]["tool"]["enum"] == ["create_pptx"]
    assert first_schema["properties"]["arguments"]["required"] == ["title", "slides"]
    assert second_schema["properties"]["tool"]["enum"] == ["create_docx"]
    assert "受约束 JSON" in calls[0]["messages"][0]["content"]
    # 工具结果以普通 user 消息回传（R1 模板没有原生 tool_calls，不使用 role=tool）
    assert all(m["role"] != "tool" for call in calls for m in call["messages"])
    assert any(
        m["role"] == "user" and "create_pptx" in m["content"] and "已执行" in m["content"]
        for m in calls[1]["messages"]
    )
    # 不修改调用方传入的消息与系统提示
    assert BASE_MESSAGES[0]["content"] == "系统提示"


def test_general_agent_decision_flow_search_then_final() -> None:
    client = FakeAgentClient(
        [
            _json_response(
                {
                    "action": "tool",
                    "tool": "search_web",
                    "arguments": {"query": "DeepSeek 新模型", "count": 2, "extra": "x"},
                }
            ),
            _json_response({"action": "final", "answer": "根据搜索结果，……"}),
        ]
    )
    search = FakeSearchRepository([SearchResult("A", "https://a.example", "sa")])

    run = _run(client, search, tools=tool_specs_for(["search_web"]), artifacts=None)

    assert run.reply == "根据搜索结果，……"
    assert run.steps == [{"type": "search", "query": "DeepSeek 新模型", "count": 1}]
    assert [item["url"] for item in run.sources] == ["https://a.example"]
    assert search.calls == [("DeepSeek 新模型", 2)]
    calls = client.completions.calls
    assert len(calls) == 2
    assert calls[0]["response_format"]["json_schema"]["schema"]["properties"]["action"]["enum"] == [
        "tool",
        "final",
    ]
    assert all("tools" not in call for call in calls)
    assert any(
        m["role"] == "user" and "search_web" in m["content"] and "已执行" in m["content"]
        for m in calls[1]["messages"]
    )


def test_unlisted_tool_is_rejected_even_if_model_outputs_it() -> None:
    client = FakeAgentClient(
        [
            _json_response(
                {"action": "tool", "tool": "delete_everything", "arguments": {"x": 1}}
            ),
            _json_response(
                {
                    "action": "tool",
                    "tool": "create_pptx",
                    "arguments": {
                        "title": "T",
                        "slides": [{"title": "封面", "bullets": []}],
                    },
                }
            ),
        ]
    )
    artifacts = FakeArtifacts()

    run = _run(
        client,
        FakeSearchRepository(),
        tools=tool_specs_for(["create_pptx"]),
        artifacts=artifacts,
        allowed_tools=["create_pptx"],
    )

    assert "已生成交付物" in run.reply
    assert [name for name, _ in artifacts.calls] == ["create_pptx"]
    assert len(client.completions.calls) == 2
    # 第一次非法输出只收到协议纠正提示，没有产生任何工具调用
    assert any(
        m["role"] == "user" and "下一步必须调用工具 create_pptx" in m["content"]
        for m in client.completions.calls[1]["messages"]
    )


def test_general_agent_rejects_unknown_tool_without_executing() -> None:
    client = FakeAgentClient(
        [
            _json_response(
                {"action": "tool", "tool": "delete_everything", "arguments": {"x": 1}}
            ),
            _json_response({"action": "final", "answer": "直接回答"}),
        ]
    )
    artifacts = FakeArtifacts()

    run = _run(
        client,
        FakeSearchRepository(),
        tools=tool_specs_for(["search_web"]),
        artifacts=artifacts,
        allowed_tools=None,
    )

    assert run.reply == "直接回答"
    assert artifacts.calls == []
    assert any(
        m["role"] == "user" and "不在允许列表" in m["content"]
        for m in client.completions.calls[1]["messages"]
    )


def test_invalid_json_and_failed_tool_are_retried() -> None:
    client = FakeAgentClient(
        [
            completion(message(content="这不是 JSON")),
            _json_response(
                {
                    "action": "tool",
                    "tool": "create_pptx",
                    "arguments": {"title": "T", "slides": [{"title": "A", "bullets": []}]},
                }
            ),
            _json_response(
                {
                    "action": "tool",
                    "tool": "create_pptx",
                    "arguments": {"title": "T2", "slides": [{"title": "A", "bullets": []}]},
                }
            ),
        ]
    )
    artifacts = FakeArtifacts(fail_times={"create_pptx": 1})

    run = _run(
        client,
        FakeSearchRepository(),
        tools=tool_specs_for(["create_pptx"]),
        artifacts=artifacts,
        allowed_tools=["create_pptx"],
    )

    assert "已生成交付物" in run.reply and "T2.out" in run.reply
    assert [args["title"] for _, args in artifacts.calls] == ["T", "T2"]
    assert len(run.files) == 1
    # 每次工具规划都用 response_format；失败重试时仍只允许 create_pptx
    calls = client.completions.calls
    assert len(calls) == 3
    assert all("response_format" in call for call in calls)
    assert calls[2]["response_format"]["json_schema"]["schema"]["properties"]["tool"]["enum"] == [
        "create_pptx"
    ]


def test_local_tool_mode_selection() -> None:
    settings = Settings(api_key="sk-test", _env_file=None)

    def provider(model: str):
        return resolve_provider(settings.model_copy(update={"ollama_model": model}), "ollama")

    assert should_use_local_json_tools(provider("deepseek-r1:8b"), settings) is True
    assert should_use_local_json_tools(provider("qwen3:8b"), settings) is False
    assert should_use_local_json_tools(
        provider("deepseek-r1:8b"), settings.model_copy(update={"ollama_tool_mode": "native"})
    ) is False
    assert should_use_local_json_tools(
        provider("qwen3:8b"), settings.model_copy(update={"ollama_tool_mode": "json"})
    ) is True
    cloud = resolve_provider(settings, "deepseek")
    forced_json = settings.model_copy(update={"ollama_tool_mode": "json"})
    assert should_use_local_json_tools(cloud, forced_json) is False


def test_general_agent_repairs_missing_tool_arguments() -> None:
    client = FakeAgentClient(
        [
            # 决策 schema 不强制 arguments：模型可能只给工具名
            _json_response({"action": "tool", "tool": "create_pptx"}),
            # 适配器用 tool-only schema 补一次参数（required 含 arguments）
            _json_response(
                {
                    "action": "tool",
                    "tool": "create_pptx",
                    "arguments": {"title": "T", "slides": [{"title": "封面", "bullets": []}]},
                }
            ),
            _json_response({"action": "final", "answer": "已生成"}),
        ]
    )
    artifacts = FakeArtifacts()

    run = _run(
        client,
        FakeSearchRepository(),
        tools=tool_specs_for(["create_pptx"]),
        artifacts=artifacts,
        allowed_tools=None,
    )

    assert run.reply == "已生成"
    assert [name for name, _ in artifacts.calls] == ["create_pptx"]
    assert artifacts.calls[0][1]["title"] == "T"
    calls = client.completions.calls
    assert len(calls) == 3
    first_required = calls[0]["response_format"]["json_schema"]["schema"]["required"]
    repair_schema = calls[1]["response_format"]["json_schema"]["schema"]
    assert "arguments" not in first_required
    assert "arguments" in repair_schema["required"]
    assert repair_schema["properties"]["tool"]["enum"] == ["create_pptx"]


def test_required_tool_missing_arguments_is_rejected_then_retried() -> None:
    client = FakeAgentClient(
        [
            _json_response({"action": "tool", "tool": "create_pptx"}),
            _json_response(
                {
                    "action": "tool",
                    "tool": "create_pptx",
                    "arguments": {"title": "T", "slides": [{"title": "A", "bullets": []}]},
                }
            ),
        ]
    )
    artifacts = FakeArtifacts()

    run = _run(
        client,
        FakeSearchRepository(),
        tools=tool_specs_for(["create_pptx"]),
        artifacts=artifacts,
        allowed_tools=["create_pptx"],
    )

    assert "已生成交付物" in run.reply
    assert [name for name, _ in artifacts.calls] == ["create_pptx"]
    assert len(client.completions.calls) == 2
    assert any(
        m["role"] == "user" and "缺少合法的 arguments" in m["content"]
        for m in client.completions.calls[1]["messages"]
    )
