"""OpenAI 兼容协议的模型调用：供应商差异都封装在 Provider 里。

DeepSeek、Kimi、GLM、千问与本地 Ollama 都提供 Chat Completions 兼容接口，
因此只保留一份流式读取与参数拼装逻辑；切换模型只改变 provider 的
base_url、model 和 Key（本地 Ollama 不需要 Key，用占位 Key 满足 SDK 入参）。

本地 R1 蒸馏版的思考过程可能出现在不同字段（实测 Ollama 0.40.26：OpenAI 兼容
接口的流式/非流式用 `reasoning`，原生 `/api/chat` 用 `thinking`，正文 `content`
只含最终答案；部分实现/模板也可能把 `<think>...</think>` 写进正文）：
- 各种思考字段（reasoning / reasoning_content / thinking）都不进入最终回答；
- 若正文里出现 <think>...</think>，只对本地供应商做流式过滤，保留标签之后的
  最终答案，不丢正文。
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

import httpx
from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI

from ..core.config import LOCAL_PROVIDER_IDS, Settings
from ..core.exceptions import ChatbotError, ModelCallError, ServiceUnavailableError
from .providers import Provider

LOCAL_UNAVAILABLE_MESSAGE = (
    "本地 Ollama 服务不可用，请确认 Ollama 已启动、模型已加载后重试，或切换回云端模型"
)


def create_client(provider: Provider, settings: Settings) -> OpenAI:
    """按供应商配置创建 OpenAI 兼容客户端。

    本地 Ollama 免 Key，但 OpenAI SDK 要求 api_key 非空；Ollama 忽略该占位值。
    本地供应商使用独立的 CHATBOT_OLLAMA_TIMEOUT（默认 180 秒），云端沿用
    CHATBOT_MODEL_TIMEOUT（默认 60 秒）。
    """
    api_key = provider.api_key_value.strip()
    if not api_key and not provider.requires_key:
        api_key = "ollama"
    timeout = (
        settings.ollama_timeout
        if provider.id in LOCAL_PROVIDER_IDS
        else settings.model_timeout
    )
    options: dict[str, Any] = {
        "api_key": api_key,
        "base_url": provider.base_url,
        "timeout": timeout,
    }
    if provider.id in LOCAL_PROVIDER_IDS:
        # 本地模型超时已特意放宽；不叠加 SDK 的自动重试，避免一次等待变成数分钟
        options["max_retries"] = 0
    return OpenAI(**options)


def should_use_local_json_tools(provider: Provider, settings: Settings) -> bool:
    """本地 R1 原生 tool_calls 不可用：按配置选择受约束 JSON 工具适配器。

    auto：仅在本地 deepseek-r1 模型上启用（Ollama 0.40.26 的该模型模板不注入 tools，
    实测三组请求均无 tool_calls）；qwen3 等其它本地模型仍走原生 tools；
    json：强制本地适配器；native：强制原生 tools（仅用于对比/调试）。
    云端供应商始终返回 False，行为不变。
    """
    if provider.id not in LOCAL_PROVIDER_IDS:
        return False
    mode = (settings.ollama_tool_mode or "auto").strip().lower()
    if mode == "json":
        return True
    if mode == "native":
        return False
    return "deepseek-r1" in provider.model.lower()


def ensure_local_model_ready(provider: Provider, settings: Settings) -> None:
    """流式请求开始前检查本地模型是否就绪，避免先回 200 再中断。

    只对本地供应商生效，测试注入假客户端时不会走到这里；请求的是
    /v1/models（OpenAI 兼容目录），不向客户端泄露 base_url 或上游响应内容。
    """
    if provider.id not in LOCAL_PROVIDER_IDS:
        return
    url = provider.base_url.rstrip("/") + "/models"
    try:
        response = httpx.get(
            url, timeout=min(max(settings.ollama_timeout, 1.0), 5.0), trust_env=False
        )
    except Exception as exc:  # noqa: BLE001 - 连接失败统一转清晰错误
        raise ServiceUnavailableError(LOCAL_UNAVAILABLE_MESSAGE) from exc
    if response.status_code != 200:
        raise ServiceUnavailableError(LOCAL_UNAVAILABLE_MESSAGE)
    try:
        payload = response.json()
        models = payload.get("data") if isinstance(payload, dict) else None
        ids = {
            str(item.get("id", ""))
            for item in (models or [])
            if isinstance(item, dict)
        }
    except Exception as exc:  # noqa: BLE001 - 非 JSON 视作服务异常
        raise ServiceUnavailableError(LOCAL_UNAVAILABLE_MESSAGE) from exc
    if provider.model not in ids:
        pull_hint = f"ollama pull {provider.model}"
        raise ServiceUnavailableError(
            f"本地 Ollama 未找到模型 {provider.model}，请先执行 {pull_hint}，"
            "或切换回云端模型"
        )


def describe_model_error(
    provider: Provider, exc: Exception, *, prefix: str = "模型调用失败"
) -> ChatbotError:
    """把上游异常翻译成面向用户的错误：本地不可用给明确 503，云端保持原样。"""
    if provider.requires_key:
        return ModelCallError(f"{prefix}：{type(exc).__name__}")
    if isinstance(
        exc,
        (
            APIConnectionError,
            APITimeoutError,
            ConnectionError,
            TimeoutError,
            OSError,
            httpx.HTTPError,
        ),
    ):
        return ServiceUnavailableError(LOCAL_UNAVAILABLE_MESSAGE)
    if isinstance(exc, APIStatusError) and exc.status_code == 404:
        pull_hint = f"ollama pull {provider.model}"
        return ServiceUnavailableError(
            f"本地 Ollama 未找到模型 {provider.model}，请先执行 {pull_hint}，"
            "或切换回云端模型"
        )
    return ModelCallError(f"本地 Ollama 调用失败：{type(exc).__name__}")


def _safe_text(value: str) -> str:
    """处理被拆开的代理对，避免流式分片在 UTF-8 编码时中断。

    SSE 分片可能把一个 emoji 的 UTF-8/UTF-16 表示切断，JSON 里就会留下孤立代理字符
    （U+DC80–U+DCFF 区间）。直接打印或编码成 UTF-8 会抛 UnicodeEncodeError，
    所以这里把无法编码的部分替换掉，保证流式输出不会中断。
    """
    return value.encode("utf-8", errors="replace").decode("utf-8")


_THINK_OPEN = "<think>"
_THINK_CLOSE = "</think>"


class ThinkTagFilter:
    """流式移除 <think>...</think> 块，跨分片保持状态。

    只在本地供应商流式输出上使用。没有 <think> 标签时基本原样透传；
    结束标签之后的内容（最终答案）会保留。
    """

    def __init__(self) -> None:
        self._buffer = ""
        self._in_think = False

    def feed(self, chunk: str) -> str:
        self._buffer += chunk
        out: list[str] = []
        while self._buffer:
            if self._in_think:
                index = self._buffer.find(_THINK_CLOSE)
                if index == -1:
                    # 保留可能是 </think> 前缀的尾部，其余思考内容丢弃
                    keep = len(_THINK_CLOSE) - 1
                    if len(self._buffer) > keep:
                        self._buffer = self._buffer[-keep:]
                    break
                self._buffer = self._buffer[index + len(_THINK_CLOSE) :]
                self._in_think = False
                continue
            index = self._buffer.find(_THINK_OPEN)
            if index == -1:
                # 保留可能是 <think> 前缀的尾部，防止标签被分片切断
                safe = len(self._buffer)
                for size in range(1, min(len(_THINK_OPEN) - 1, len(self._buffer)) + 1):
                    if self._buffer.endswith(_THINK_OPEN[:size]):
                        safe = len(self._buffer) - size
                out.append(self._buffer[:safe])
                self._buffer = self._buffer[safe:]
                break
            out.append(self._buffer[:index])
            self._buffer = self._buffer[index + len(_THINK_OPEN) :]
            self._in_think = True
        return "".join(out)

    def flush(self) -> str:
        """流结束时输出缓冲区：未闭合的 <think> 视为思考草稿丢弃。"""
        if self._in_think:
            self._buffer = ""
            return ""
        rest, self._buffer = self._buffer, ""
        return rest


_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.IGNORECASE | re.DOTALL)
_THINK_UNCLOSED = re.compile(r"<think>.*$", re.IGNORECASE | re.DOTALL)


def strip_think_tags(text: str) -> str:
    """移除非流式回复中的 <think> 块（仅本地供应商使用）。"""
    cleaned = _THINK_BLOCK.sub("", text)
    cleaned = _THINK_UNCLOSED.sub("", cleaned)
    cleaned = cleaned.replace("</think>", "")
    return cleaned.strip()


def stream_chat(
    messages: list[dict[str, str]],
    *,
    provider: Provider,
    settings: Settings,
    client: Any | None = None,
) -> Iterator[str]:
    """逐块产出所选供应商的模型回复；client 参数用于测试注入假客户端。

    本地供应商只产出最终回答：reasoning / reasoning_content / thinking 字段不读取，
    正文中的 <think> 块由 ThinkTagFilter 过滤。
    """
    client = client or create_client(provider, settings)
    stream = client.chat.completions.create(
        model=provider.model,
        messages=messages,
        temperature=provider.temperature,
        stream=True,
    )

    think_filter = ThinkTagFilter() if provider.id in LOCAL_PROVIDER_IDS else None
    for chunk in stream:
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta.content
        if not delta:
            continue
        text = _safe_text(delta)
        if think_filter is not None:
            text = think_filter.feed(text)
        if text:
            yield text
    if think_filter is not None:
        tail = think_filter.flush()
        if tail:
            yield tail


def complete_chat(
    messages: list[dict[str, str]],
    *,
    provider: Provider,
    settings: Settings,
    client: Any | None = None,
) -> str:
    """把流式片段拼成完整回复，供 /chat、/study/word 这类一次性接口使用。"""
    return "".join(stream_chat(messages, provider=provider, settings=settings, client=client))
