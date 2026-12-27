"""学习功能：单词讲解。只负责编排提示词与模型调用。"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from openai import OpenAI

from ..core.config import Settings
from ..core.exceptions import EmptyFieldError, ModelCallError
from ..core.prompts import build_word_messages
from ..llm.chat import complete_chat
from ..llm.providers import resolve_model


class StudyService:
    def __init__(
        self,
        settings: Settings,
        client: OpenAI | None = None,
        clients: Mapping[str, Any] | None = None,
        provider_keys: Mapping[str, str] | None = None,
    ) -> None:
        self._settings = settings
        self._client = client
        self._clients = dict(clients or {})
        self._provider_keys = dict(provider_keys or {})

    def explain(self, word: str, provider_id: str | None = None) -> str:
        word = word.strip()
        if not word:
            raise EmptyFieldError("word 不能为空")
        provider, client = resolve_model(
            self._settings,
            provider_id,
            key_overrides=self._provider_keys,
            client=self._client,
            clients=self._clients,
        )
        try:
            return complete_chat(
                build_word_messages(word),
                provider=provider,
                settings=self._settings,
                client=client,
            )
        except Exception as exc:  # noqa: BLE001
            raise ModelCallError(f"模型调用失败：{type(exc).__name__}") from exc
