"""Agent 循环：一个不碰 HTTP、不碰数据库的纯函数。

为什么单独拆出来：
    循环只依赖外部传入的工具能力——模型客户端、工具定义、搜索仓库、文件生成器；
    把这几样当参数传进来，就能在单元测试里完整验证
    “工具调用 → 结果回传 → 最终回答 → 轮数封顶”的全部路径。

协议约定：
    - 模型返回 tool_calls 时，逐个执行，把结果作为 role="tool" 追加；
    - 没有任何 tool_calls 时，就是最终回答；
    - 最多 max_steps 轮，超出后追加“直接回答”指令再请求一次（不带 tools）。
"""

from __future__ import annotations

import json
from collections.abc import Collection
from dataclasses import dataclass, field
from typing import Any

from ..llm.tools import ARTIFACT_TOOLS, SEARCH_WEB, TOOLS
from ..repositories.search_repository import (
    DEFAULT_COUNT,
    SearchRepository,
    SearchResult,
    clamp_count,
)

FORCE_ANSWER_PROMPT = "请基于已有的工具结果直接回答，不要再调用工具。"


@dataclass
class AgentRun:
    """一次 Agent 运行的产物：最终回答 + 过程 + 来源 + 生成的文件。"""

    reply: str
    steps: list[dict[str, Any]] = field(default_factory=list)
    sources: list[dict[str, str]] = field(default_factory=list)
    files: list[dict[str, Any]] = field(default_factory=list)


def run_agent(
    messages: list[dict[str, Any]],
    *,
    client: Any,
    model: str,
    search: SearchRepository,
    temperature: float = 0.7,
    max_steps: int = 5,
    tools: list[dict[str, object]] | None = None,
    artifacts: Any | None = None,
    allowed_tools: Collection[str] | None = None,
) -> AgentRun:
    """跑完整个工具循环，返回最终回答与过程记录。"""
    conversation: list[dict[str, Any]] = list(messages)
    steps: list[dict[str, Any]] = []
    sources: dict[str, dict[str, str]] = {}
    files: list[dict[str, Any]] = []
    tool_spec = TOOLS if tools is None else tools
    allowed = None if allowed_tools is None else set(allowed_tools)

    if not tool_spec:
        # 技能不允许任何工具时：只调用一次模型，不传 tools（部分供应商拒绝空数组）
        response = client.chat.completions.create(
            model=model,
            messages=conversation,
            temperature=temperature,
        )
        return AgentRun(reply=_content(response.choices[0].message))

    for _ in range(max(1, max_steps)):
        response = client.chat.completions.create(
            model=model,
            messages=conversation,
            tools=tool_spec,
            tool_choice="auto",
            temperature=temperature,
        )
        message = response.choices[0].message
        conversation.append(_assistant_message(message))

        calls = list(getattr(message, "tool_calls", None) or [])
        if not calls:
            return AgentRun(
                reply=_content(message),
                steps=steps,
                sources=list(sources.values()),
                files=list(files),
            )

        for call in calls:
            content, step, found, artifact = _run_tool(call, search, artifacts, allowed)
            if step is not None:
                steps.append(step)
            if artifact is not None:
                files.append(artifact)
            for item in found:
                sources.setdefault(item.url, {"title": item.title, "url": item.url})
            conversation.append(
                {"role": "tool", "tool_call_id": call.id, "content": content}
            )

    # 轮数封顶：再请求一次，但这次不给工具，逼模型基于已有结果收口
    conversation.append({"role": "user", "content": FORCE_ANSWER_PROMPT})
    final = client.chat.completions.create(
        model=model,
        messages=conversation,
        temperature=temperature,
    )
    return AgentRun(
        reply=_content(final.choices[0].message),
        steps=steps,
        sources=list(sources.values()),
        files=list(files),
    )


def _run_tool(
    call: Any,
    search: SearchRepository,
    artifacts: Any | None,
    allowed_tools: set[str] | None = None,
) -> tuple[str, dict[str, Any] | None, list[SearchResult], dict[str, Any] | None]:
    """执行一个 tool_call，返回（回传 JSON、步骤、搜索来源、生成的文件）。"""
    function = getattr(call, "function", None)
    name = getattr(function, "name", "")
    args = _parse_args(getattr(function, "arguments", ""))

    if allowed_tools is not None and name not in allowed_tools:
        # 服务端硬边界：模型即使伪造未授权的工具名，也不会被执行
        return _dump({"error": f"工具未授权：{name}"}), None, [], None

    if name == SEARCH_WEB:
        query = str(args.get("query") or "").strip()
        count = clamp_count(args.get("count", DEFAULT_COUNT))

        try:
            results = search.search(query, count) if query else []
            error = ""
        except Exception as exc:  # noqa: BLE001 - 工具失败要降级，不能中断整轮
            results, error = [], f"{type(exc).__name__}: {exc}"

        if error:
            # 把错误当成工具结果交给模型，由模型决定怎么向用户解释
            return _dump({"error": error}), _step(query, 0), [], None

        payload = [
            {"title": item.title, "url": item.url, "summary": item.summary}
            for item in results
        ]
        return _dump(payload), _step(query, len(results)), results, None

    if name in ARTIFACT_TOOLS:
        if artifacts is None:
            return _dump({"error": "文件生成工具不可用"}), None, [], None
        try:
            artifact = artifacts.create_from_tool(name, args)
        except Exception as exc:  # noqa: BLE001 - 生成失败也要让模型能解释
            return _dump({"error": f"文件生成失败：{type(exc).__name__}: {exc}"}), None, [], None
        return _dump(artifact), None, [], artifact

    return _dump({"error": f"未知工具：{name}"}), None, [], None


def _step(query: str, count: int) -> dict[str, Any]:
    return {"type": "search", "query": query, "count": count}


def _assistant_message(message: Any) -> dict[str, Any]:
    """把 SDK 的 message 对象转成可再次发送的 dict（只保留协议字段）。"""
    payload: dict[str, Any] = {
        "role": "assistant",
        "content": getattr(message, "content", None) or "",
    }
    calls = getattr(message, "tool_calls", None) or []
    if calls:
        payload["tool_calls"] = [
            {
                "id": getattr(call, "id", ""),
                "type": "function",
                "function": {
                    "name": getattr(getattr(call, "function", None), "name", ""),
                    "arguments": getattr(
                        getattr(call, "function", None), "arguments", ""
                    ),
                },
            }
            for call in calls
        ]
    return payload


def _parse_args(raw: Any) -> dict[str, Any]:
    """模型的参数是 JSON 字符串，坏了就当空参数，不让它炸掉整轮。"""
    try:
        parsed = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _content(message: Any) -> str:
    return str(getattr(message, "content", None) or "")


def _dump(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False)
