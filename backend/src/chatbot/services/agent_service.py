"""Agent 业务：校验输入、读历史、调循环、成功后原子地写回一问一答。

事务边界与 /chat 一致：模型调用在事务之外，成功后才用一个事务把
“用户消息 + 最终回复”一起写入；任何失败都不留半轮历史。
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from openai import OpenAI

from ..core.config import LOCAL_PROVIDER_IDS, Settings
from ..core.exceptions import (
    ChatbotError,
    EmptyFieldError,
    EmptyReplyError,
    ServiceUnavailableError,
)
from ..core.prompts import AGENT_SYSTEM_PROMPT
from ..llm.chat import (
    create_client,
    describe_model_error,
    should_use_local_json_tools,
    strip_think_tags,
)
from ..llm.history import trim_history
from ..llm.providers import Provider, resolve_model, resolve_provider
from ..llm.tools import ARTIFACT_TOOLS, tool_specs_for
from ..repositories.search_repository import DeepSeekSearchRepository, SearchRepository
from ..repositories.session_repository import SessionRepository
from .agent_loop import AgentRun, run_agent
from .artifact_service import ArtifactService
from .file_service import FileService


@dataclass
class AgentResult:
    session_id: str
    reply: str
    steps: list[dict[str, Any]] = field(default_factory=list)
    sources: list[dict[str, str]] = field(default_factory=list)
    files: list[dict[str, Any]] = field(default_factory=list)
    elapsed_ms: int = 0
    provider_id: str = ""
    model: str = ""


class AgentService:
    def __init__(
        self,
        repository: SessionRepository,
        settings: Settings,
        client: OpenAI | None = None,
        search: SearchRepository | None = None,
        clients: Mapping[str, Any] | None = None,
        provider_keys: Mapping[str, str] | None = None,
        files: FileService | None = None,
    ) -> None:
        self._repository = repository
        self._settings = settings
        self._client = client
        self._search = search
        self._clients = dict(clients or {})
        self._provider_keys = dict(provider_keys or {})
        self._files = files

    def run(
        self,
        session_id: str,
        message: str,
        provider_id: str | None = None,
        attachment_ids: list[str] | None = None,
        system_prompt: str | None = None,
        allowed_tools: list[str] | None = None,
        persist_messages: bool = True,
    ) -> AgentResult:
        started = time.perf_counter()
        session_id, message = self._clean(session_id, message)
        provider, client = resolve_model(
            self._settings,
            provider_id,
            key_overrides=self._provider_keys,
            client=self._client,
            clients=self._clients,
        )

        attachment_text = ""
        upload_ids: list[str] = []
        if attachment_ids:
            if self._files is None:
                raise ServiceUnavailableError("附件功能不可用")
            attachment_text, upload_ids = self._files.attachment_context(attachment_ids)

        messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": AGENT_SYSTEM_PROMPT if system_prompt is None else system_prompt,
            },
            *trim_history(
                self._repository.history_for_model(session_id),
                self._settings.max_history,
            ),
            {"role": "user", "content": message + attachment_text},
        ]

        try:
            run = self._run_loop(
                messages,
                provider=provider,
                client=client,
                allowed_tools=allowed_tools,
            )
        except ChatbotError:
            raise
        except Exception as exc:  # noqa: BLE001 - 统一转 502，不泄露上游细节
            raise describe_model_error(
                provider, exc, prefix="Agent 调用失败"
            ) from exc

        reply = (run.reply or "").strip()
        if provider.id in LOCAL_PROVIDER_IDS:
            reply = strip_think_tags(reply)
        if not reply:
            raise EmptyReplyError("模型没有返回内容")

        elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
        if not persist_messages:
            # 项目运行只写 runs 表（ProjectService）：不建聊天会话、不写消息，
            # 避免出现在“会话”列表，也避免删除聊天会话时连带清掉产物文件元数据。
            return AgentResult(
                session_id=session_id,
                reply=reply,
                steps=list(run.steps),
                sources=list(run.sources),
                files=list(run.files),
                elapsed_ms=elapsed_ms,
                provider_id=provider.id,
                model=provider.model,
            )

        user_message_id, assistant_message_id = self._repository.append_turn(
            session_id, message, reply
        )
        if upload_ids and self._files is not None:
            self._files.link(upload_ids, user_message_id)
        if run.files and self._files is not None:
            self._files.link([item["id"] for item in run.files], assistant_message_id)
        return AgentResult(
            session_id=session_id,
            reply=reply,
            steps=list(run.steps),
            sources=list(run.sources),
            files=list(run.files),
            elapsed_ms=elapsed_ms,
            provider_id=provider.id,
            model=provider.model,
        )

    def _run_loop(
        self,
        messages: list[dict[str, Any]],
        *,
        provider: Provider,
        client: Any | None,
        allowed_tools: list[str] | None = None,
    ) -> AgentRun:
        tools = None if allowed_tools is None else tool_specs_for(allowed_tools)
        artifacts = None
        if self._files is not None and (
            allowed_tools is None or any(name in ARTIFACT_TOOLS for name in allowed_tools)
        ):
            artifacts = ArtifactService(self._files)
        return run_agent(
            messages,
            client=client or create_client(provider, self._settings),
            model=provider.model,
            search=self._search or self._default_search(),
            temperature=provider.temperature,
            max_steps=self._settings.agent_max_steps,
            tools=tools,
            artifacts=artifacts,
            allowed_tools=allowed_tools,
            json_tool_adapter=should_use_local_json_tools(provider, self._settings),
        )

    def _default_search(self) -> SearchRepository:
        # Agent 搜索固定走 DeepSeek 搜索接口；Key 也遵守“运行时覆盖优先”的规则，
        # 否则前端只填 DeepSeek Key、未设环境变量时会出现“能聊天但搜索不可用”。
        provider = resolve_provider(
            self._settings, "deepseek", key_overrides=self._provider_keys
        )
        return DeepSeekSearchRepository(
            provider.api_key_value,
            url=self._settings.search_url,
            timeout=self._settings.search_timeout,
        )

    @staticmethod
    def _clean(session_id: str, message: str) -> tuple[str, str]:
        session_id = session_id.strip()
        message = message.strip()
        if not session_id:
            raise EmptyFieldError("session_id 不能为空")
        if not message:
            raise EmptyFieldError("message 不能为空")
        return session_id, message
