"""OpenAI 兼容协议的模型调用：供应商差异都封装在 Provider 里。

DeepSeek、Kimi、GLM、千问都提供 Chat Completions 兼容接口，因此只保留一份
流式读取与参数拼装逻辑；切换模型只改变 provider 的 base_url、model 和 Key。
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from openai import OpenAI

from ..core.config import Settings
from .providers import Provider


def create_client(provider: Provider, settings: Settings) -> OpenAI:
    """按供应商配置创建 OpenAI 兼容客户端。"""
    return OpenAI(
        api_key=provider.api_key_value,
        base_url=provider.base_url,
        timeout=settings.model_timeout,
    )


def _safe_text(value: str) -> str:
    """处理被拆开的代理对，避免流式分片在 UTF-8 编码时中断。

    SSE 分片可能把一个 emoji 的 UTF-8/UTF-16 表示切断，JSON 里就会留下孤立代理字符
    （U+DC80–U+DCFF 区间）。直接打印或编码成 UTF-8 会抛 UnicodeEncodeError，
    所以这里把无法编码的部分替换掉，保证流式输出不会中断。
    """
    return value.encode("utf-8", errors="replace").decode("utf-8")


def stream_chat(
    messages: list[dict[str, str]],
    *,
    provider: Provider,
    settings: Settings,
    client: Any | None = None,
) -> Iterator[str]:
    """逐块产出所选供应商的模型回复；client 参数用于测试注入假客户端。"""
    client = client or create_client(provider, settings)
    stream = client.chat.completions.create(
        model=provider.model,
        messages=messages,
        temperature=settings.temperature,
        stream=True,
    )

    for chunk in stream:
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta.content
        if delta:
            yield _safe_text(delta)


def complete_chat(
    messages: list[dict[str, str]],
    *,
    provider: Provider,
    settings: Settings,
    client: Any | None = None,
) -> str:
    """把流式片段拼成完整回复，供 /chat、/study/word 这类一次性接口使用。"""
    return "".join(stream_chat(messages, provider=provider, settings=settings, client=client))
