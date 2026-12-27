"""测试替身：脚本化的模型客户端与可配置的搜索结果。

放在 tests/ 根目录而不是某个用例文件里，unit 与 integration 两层都能复用。
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from chatbot.repositories.search_repository import SearchResult

DEFAULT_CHUNKS = ("你好", "，我是助手。")


def tool_call(
    call_id: str = "call_1",
    name: str = "search_web",
    arguments: str = '{"query": "DeepSeek 新模型"}',
) -> SimpleNamespace:
    """构造一个 tool_call，形状与 OpenAI SDK 的对象一致。"""
    return SimpleNamespace(
        id=call_id,
        type="function",
        function=SimpleNamespace(name=name, arguments=arguments),
    )


def message(content: str | None = None, tool_calls: list[Any] | None = None) -> SimpleNamespace:
    """构造一条 assistant message。"""
    return SimpleNamespace(content=content, tool_calls=tool_calls)


def completion(msg: SimpleNamespace) -> SimpleNamespace:
    """把 message 包成一次 chat.completions.create 的返回值。"""
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


class FakeAgentCompletions:
    """按脚本依次返回模型响应；脚本用完还继续调用说明逻辑跑飞了。"""

    def __init__(self, responses: list[Any] | None = None) -> None:
        self.responses: list[Any] = list(responses or [])
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if not self.responses:
            raise AssertionError("脚本里没有更多模型响应了")
        return self.responses.pop(0)


class FakeCompletions:
    """模仿流式 chat.completions.create：记录参数并产出固定片段。"""

    def __init__(self, chunks: tuple[str, ...] = DEFAULT_CHUNKS) -> None:
        self.chunks = chunks
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return iter(
            [
                SimpleNamespace(
                    choices=[SimpleNamespace(delta=SimpleNamespace(content=chunk))]
                )
                for chunk in self.chunks
            ]
        )

    @property
    def last_call(self) -> dict[str, Any]:
        assert self.calls, "模型一次都没有被调用"
        return self.calls[-1]


class FakeClient:
    """模仿 OpenAI 客户端，覆盖普通/流式聊天与 Agent（脚本化替身另见 FakeAgentClient）。"""

    def __init__(self, chunks: tuple[str, ...] = DEFAULT_CHUNKS) -> None:
        self.completions = FakeCompletions(chunks)
        self.chat = SimpleNamespace(completions=self.completions)


class FakeAgentClient:
    """只暴露 chat.completions.create 的假客户端。"""

    def __init__(self, responses: list[Any] | None = None) -> None:
        self.completions = FakeAgentCompletions(responses)
        self.chat = SimpleNamespace(completions=self.completions)


class FakeSearchRepository:
    """固定结果的搜索仓库；error 非空时抛出，用来验证降级路径。"""

    def __init__(
        self,
        results: list[SearchResult] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.results = list(results or [])
        self.error = error
        self.calls: list[tuple[str, int]] = []

    def search(self, query: str, count: int = 3) -> list[SearchResult]:
        self.calls.append((query, count))
        if self.error is not None:
            raise self.error
        return self.results[:count]
