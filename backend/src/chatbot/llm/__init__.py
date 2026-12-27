"""模型调用封装：供应商注册、OpenAI 兼容调用，以及 DeepSeek 兼容层。"""

from .chat import complete_chat, create_client, stream_chat
from .deepseek import build_client
from .providers import Provider, build_providers, resolve_model, resolve_provider

__all__ = [
    "Provider",
    "build_client",
    "build_providers",
    "complete_chat",
    "create_client",
    "resolve_model",
    "resolve_provider",
    "stream_chat",
]
