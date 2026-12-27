"""DeepSeek 旧调用签名的兼容层。

模型调用已经改为供应商无关（见 llm/chat.py 与 llm/providers.py）。
这里保留原来的 build_client / stream_chat / complete_chat 签名，
内部固定使用 DeepSeek，避免外部脚本或旧测试导入时失效。
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from openai import OpenAI

from ..core.config import Settings
from . import chat
from .providers import resolve_provider


def build_client(settings: Settings) -> OpenAI:
    """创建指向 DeepSeek 的 OpenAI 兼容客户端。"""
    return chat.create_client(resolve_provider(settings, "deepseek"), settings)


def stream_chat(
    messages: list[dict[str, str]],
    settings: Settings,
    client: Any | None = None,
) -> Iterator[str]:
    """逐块产出 DeepSeek 回复；新代码应使用 llm/chat.py 并显式传 Provider。"""
    provider = resolve_provider(settings, "deepseek")
    return chat.stream_chat(messages, provider=provider, settings=settings, client=client)


def complete_chat(
    messages: list[dict[str, str]],
    settings: Settings,
    client: Any | None = None,
) -> str:
    """把 DeepSeek 流式片段拼成完整回复。"""
    return "".join(stream_chat(messages, settings, client=client))
