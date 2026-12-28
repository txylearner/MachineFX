"""聊天业务：校验输入、组装消息、调用所选模型、把一轮对话原子地写回。

路由层不碰仓库细节，也不碰模型参数；这些顺序约束都收在 Service 里，
所以 /chat 和 /chat/stream 不会出现两份不一样的业务逻辑。

事务边界：模型调用不能放进事务里——一次调用可能耗时数秒，而 SQLite 同一时刻
只允许一个写事务，长事务会让其他请求全部排队。所以这里先只读地取历史，
在内存里拼上本轮提问，等模型返回后再用一个事务把“提问 + 回复”一起写入。
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

from openai import OpenAI

from ..core.config import Settings
from ..core.exceptions import ChatbotError, EmptyFieldError, ServiceUnavailableError
from ..llm.chat import (
    complete_chat,
    describe_model_error,
    ensure_local_model_ready,
    stream_chat,
)
from ..llm.history import trim_history
from ..llm.providers import Provider, resolve_model
from ..models.schemas import Message
from ..repositories.session_repository import SessionRepository
from .file_service import FileService


class ChatService:
    def __init__(
        self,
        repository: SessionRepository,
        settings: Settings,
        client: OpenAI | None = None,
        clients: Mapping[str, Any] | None = None,
        provider_keys: Mapping[str, str] | None = None,
        files: FileService | None = None,
    ) -> None:
        self._repository = repository
        self._settings = settings
        self._client = client
        self._clients = dict(clients or {})
        self._provider_keys = dict(provider_keys or {})
        self._files = files

    @staticmethod
    def _clean(session_id: str, message: str) -> tuple[str, str]:
        session_id = session_id.strip()
        message = message.strip()
        if not session_id:
            raise EmptyFieldError("session_id 不能为空")
        if not message:
            raise EmptyFieldError("message 不能为空")
        return session_id, message

    def _binding(self, provider_id: str | None) -> tuple[Provider, Any | None]:
        """解析供应商并校验 Key；未知供应商是 400，未配置 Key 是 503。"""
        return resolve_model(
            self._settings,
            provider_id,
            key_overrides=self._provider_keys,
            client=self._client,
            clients=self._clients,
        )

    def _pending_messages(
        self,
        session_id: str,
        message: str,
        attachment_ids: list[str] | None = None,
    ) -> tuple[list[Message], list[str]]:
        """发给模型的消息：系统提示 + 已存历史 + 本轮提问 + 附件上下文。"""
        content = message
        upload_ids: list[str] = []
        if attachment_ids:
            if self._files is None:
                raise ServiceUnavailableError("附件功能不可用")
            context, upload_ids = self._files.attachment_context(attachment_ids)
            content += context
        built = self._repository.build_messages(session_id)
        system = [item for item in built[:1] if item.get("role") == "system"]
        history = built[len(system) :]
        return (
            [
                *system,
                *trim_history(history, self._settings.max_history),
                {"role": "user", "content": content},
            ],
            upload_ids,
        )

    def reply(
        self,
        session_id: str,
        message: str,
        provider_id: str | None = None,
        attachment_ids: list[str] | None = None,
    ) -> str:
        """一次性回复：模型成功返回后，提问与回复在同一事务里写入。"""
        session_id, message = self._clean(session_id, message)
        provider, client = self._binding(provider_id)
        pending, upload_ids = self._pending_messages(session_id, message, attachment_ids)

        try:
            answer = complete_chat(
                pending,
                provider=provider,
                settings=self._settings,
                client=client,
            )
        except Exception as exc:  # noqa: BLE001 - 统一转成 502，不泄露上游细节
            raise describe_model_error(provider, exc) from exc

        user_message_id, _ = self._repository.append_turn(session_id, message, answer)
        if upload_ids and self._files is not None:
            self._files.link(upload_ids, user_message_id)
        return answer

    def stream(
        self,
        session_id: str,
        message: str,
        provider_id: str | None = None,
        attachment_ids: list[str] | None = None,
    ) -> Iterator[str]:
        """流式回复：边产出边发送，结束时把这一轮整体写回历史。"""
        session_id, message = self._clean(session_id, message)
        provider, client = self._binding(provider_id)
        # 流式响应一旦开始就难以再返回 503；先对本地模型做一次轻量就绪检查，
        # Ollama 未启动/模型未拉取时直接返回清晰错误（云端不受影响）。
        if client is None:
            ensure_local_model_ready(provider, self._settings)
        messages, upload_ids = self._pending_messages(
            session_id, message, attachment_ids
        )

        def generate() -> Iterator[str]:
            chunks: list[str] = []
            try:
                for delta in stream_chat(
                    messages,
                    provider=provider,
                    settings=self._settings,
                    client=client,
                ):
                    chunks.append(delta)
                    yield delta
            except ChatbotError:
                raise
            except Exception as exc:  # noqa: BLE001 - 与 /chat 一致地转成清晰错误
                raise describe_model_error(provider, exc) from exc
            finally:
                # 正常结束、报错、客户端断开都会走到这里；
                # 一个字节都没生成时什么都不写，避免留下空的半轮对话
                if chunks:
                    user_message_id, _ = self._repository.append_turn(
                        session_id, message, "".join(chunks)
                    )
                    if upload_ids and self._files is not None:
                        self._files.link(upload_ids, user_message_id)

        return generate()
