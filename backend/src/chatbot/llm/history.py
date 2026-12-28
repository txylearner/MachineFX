"""会话历史裁剪：把送入模型的历史限制在最近若干轮，控制提示词长度。

CHATBOT_MAX_HISTORY 在早期版本是预留项；本地模型上下文更有限，因此现在
在普通聊天与 Agent 两条链路统一生效：只保留最近 max_rounds 轮
（一轮 = 一条 user 消息及其后的 assistant/tool 消息），当前轮提问不计入。
完整历史仍保存在 SQLite / 前端会话里，只是不再全部发送给模型。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any


def trim_history(
    messages: Sequence[Mapping[str, Any]], max_rounds: int
) -> list[dict[str, Any]]:
    """保留最近 max_rounds 轮历史；不修改入参，返回新的消息字典列表。"""
    if max_rounds <= 0:
        return []
    rounds: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for message in messages:
        item = dict(message)
        if item.get("role") == "user":
            if current:
                rounds.append(current)
            current = [item]
        elif current:
            current.append(item)
        else:
            current = [item]
    if current:
        rounds.append(current)
    return [item for group in rounds[-max_rounds:] for item in group]

