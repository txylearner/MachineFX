"""API 数据模型与消息结构。

Pydantic 模型负责请求体校验与响应序列化；
Message 是仓库与模型之间传递的统一消息形状。
"""

from __future__ import annotations

from pydantic import BaseModel, Field

Message = dict[str, str]


class FileInfo(BaseModel):
    """上传附件或生成产物的前端元数据；不包含磁盘路径和提取正文。"""

    id: str
    kind: str
    name: str
    mime_type: str
    size: int
    download_url: str
    created_at: str


class ChatRequest(BaseModel):
    session_id: str = Field(description="由调用方提供的会话 ID")
    message: str = Field(description="用户这一轮说的话")
    provider: str | None = Field(
        default=None,
        max_length=32,
        description="模型供应商 deepseek / kimi / glm / qwen / ollama；不传时用服务端默认",
    )
    attachment_ids: list[str] = Field(
        default_factory=list,
        description="已上传附件的 file_id 列表，会作为上下文放进本轮消息",
    )


class ChatResponse(BaseModel):
    session_id: str
    reply: str


class AgentRequest(ChatRequest):
    """与 /chat 相同的请求体；单独声明是为了在 OpenAPI 里区分用途。"""


class AgentStep(BaseModel):
    """一次工具调用：前端据此展示“正在/已经搜索了什么”。"""

    type: str = "search"
    query: str = ""
    count: int = 0


class AgentSource(BaseModel):
    """可点击的来源链接；同一个 URL 只出现一次。"""

    title: str = ""
    url: str


class ProviderInfo(BaseModel):
    """前端模型选择项；不包含 Key、base_url 等敏感配置。"""

    id: str
    label: str
    model: str
    available: bool
    is_default: bool
    key_source: str | None = None
    requires_key: bool = True


class ProvidersResponse(BaseModel):
    default_provider: str
    providers: list[ProviderInfo]
    admin_required: bool = False


class ProviderKeyRequest(BaseModel):
    """只用于写入：API Key 从请求体进入服务端，任何响应都不会回显。"""

    api_key: str = Field(min_length=1, max_length=512, description="供应商 API Key")


class AgentResponse(BaseModel):
    session_id: str
    reply: str
    steps: list[AgentStep] = Field(default_factory=list)
    sources: list[AgentSource] = Field(default_factory=list)
    files: list[FileInfo] = Field(default_factory=list)
    elapsed_ms: int = 0


class SessionOverview(BaseModel):
    id: str
    title: str = ""
    message_count: int = 0
    updated_at: str


class SessionOverviewResponse(BaseModel):
    sessions: list[SessionOverview]


class WordRequest(BaseModel):
    word: str = Field(description="要讲解的英语单词")
    provider: str | None = Field(
        default=None,
        max_length=32,
        description="模型供应商 id；不传时用服务端默认",
    )


class WordResponse(BaseModel):
    word: str
    explanation: str
