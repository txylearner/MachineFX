"""工具白名单在 Agent 循环内的服务端强制校验。"""

from __future__ import annotations

import json

from chatbot.llm.tools import tool_specs_for
from chatbot.services.agent_loop import run_agent
from tests.harness import FakeAgentClient, FakeSearchRepository, completion, message, tool_call

MESSAGES = [
    {"role": "system", "content": "系统"},
    {"role": "user", "content": "做个 PPT"},
]


class FakeArtifacts:
    def __init__(self) -> None:
        self.created: list[tuple[str, dict]] = []

    def create_from_tool(self, name: str, args: dict) -> dict:
        self.created.append((name, args))
        return {"id": "f1", "kind": "artifact", "name": "x.pptx"}


def test_forged_tool_call_outside_allowlist_is_rejected_without_side_effect() -> None:
    client = FakeAgentClient(
        [
            completion(
                message(
                    tool_calls=[
                        tool_call(
                            call_id="c1",
                            name="create_pptx",
                            arguments=json.dumps({"title": "x", "slides": [{"title": "a", "bullets": []}]}),
                        )
                    ]
                )
            ),
            completion(message(content="工具被拒绝，改为直接回答。")),
        ]
    )
    artifacts = FakeArtifacts()
    run = run_agent(
        MESSAGES,
        client=client,
        model="deepseek-chat",
        search=FakeSearchRepository(),
        tools=tool_specs_for(["search_web"]),
        allowed_tools={"search_web"},
        artifacts=artifacts,
    )
    assert artifacts.created == []
    assert run.files == []
    tool_messages = [item for item in client.completions.calls[1]["messages"] if item["role"] == "tool"]
    assert "工具未授权" in tool_messages[0]["content"]
    assert [tool["function"]["name"] for tool in client.completions.calls[0]["tools"]] == ["search_web"]


def test_allowed_file_tool_executes_and_is_returned_in_files() -> None:
    client = FakeAgentClient(
        [
            completion(
                message(
                    tool_calls=[
                        tool_call(
                            call_id="c1",
                            name="create_pptx",
                            arguments=json.dumps({"title": "x", "slides": [{"title": "a", "bullets": []}]}),
                        )
                    ]
                )
            ),
            completion(message(content="已生成 PPT。")),
        ]
    )
    artifacts = FakeArtifacts()
    run = run_agent(
        MESSAGES,
        client=client,
        model="deepseek-chat",
        search=FakeSearchRepository(),
        tools=tool_specs_for(["create_pptx"]),
        allowed_tools={"create_pptx"},
        artifacts=artifacts,
    )
    assert len(artifacts.created) == 1
    assert artifacts.created[0][0] == "create_pptx"
    assert [item["name"] for item in run.files] == ["x.pptx"]
    assert [tool["function"]["name"] for tool in client.completions.calls[0]["tools"]] == ["create_pptx"]


def test_empty_tool_list_calls_model_once_without_tools() -> None:
    client = FakeAgentClient([completion(message(content="只写文本"))])
    artifacts = FakeArtifacts()
    run = run_agent(
        MESSAGES,
        client=client,
        model="deepseek-chat",
        search=FakeSearchRepository(),
        tools=[],
        allowed_tools=set(),
        artifacts=artifacts,
        max_steps=5,
    )
    assert run.reply == "只写文本"
    assert artifacts.created == []
    assert len(client.completions.calls) == 1
    assert "tools" not in client.completions.calls[0]
    assert run.steps == [] and run.sources == [] and run.files == []
