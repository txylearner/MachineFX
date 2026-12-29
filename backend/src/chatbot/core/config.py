"""应用配置：唯一读取环境变量和 .env 的地方。

所有可调参数都集中在 Settings 里，其他模块通过 get_settings() 取，
测试时用 cache_clear() 重新读取。
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# 固定的供应商顺序：4 家云端 + 1 家本地 Ollama（OpenAI 兼容接口）
PROVIDER_IDS: tuple[str, ...] = ("deepseek", "kimi", "glm", "qwen", "ollama")
# 本地供应商：不需要 API Key；不参与运行时 Key 保存，也不暴露 base_url
LOCAL_PROVIDER_IDS: tuple[str, ...] = ("ollama",)


class Settings(BaseSettings):
    """运行时配置，可被 CHATBOT_ 前缀的环境变量或 .env 覆盖。"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="CHATBOT_",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- 模型供应商 ----
    default_provider: str = "deepseek"
    # 前端保存的供应商 Key 存放位置（服务端文件，已加入 .gitignore）
    provider_keys_path: str = "provider_keys.json"
    # ---- 单账号登录门禁 ----
    # 密码哈希使用标准库 scrypt（N=2^n）；默认 65536（64 MiB），不要低于 32768。
    # 测试环境会调低以加速；生产默认无需修改。必须是 2 的幂。
    auth_scrypt_n: int = Field(default=65536, ge=1024, le=262144)
    # 登录会话：空闲超时（分钟）与绝对最长有效期（天）
    auth_idle_minutes: int = Field(default=720, ge=5, le=10080)
    auth_max_age_days: int = Field(default=7, ge=1, le=30)
    # Cookie 的 Secure 标志：留空时按请求是否 HTTPS 自动判断；生产环境建议显式 true。
    auth_cookie_secure: bool | None = None
    # 同一来源 IP 在窗口内允许的登录失败次数；超过后暂时返回 429
    login_max_attempts: int = Field(default=5, ge=1, le=50)
    login_window_seconds: int = Field(default=900, ge=30, le=86400)

    # ---- 上传附件与生成产物 ----
    # 文件落盘目录（生产环境建议绝对路径，例如 /srv/chatbot/data/files）
    files_dir: str = "files"
    upload_max_bytes: int = Field(default=10 * 1024 * 1024, ge=1)
    upload_max_chars: int = Field(default=12000, ge=100)
    max_attachments: int = Field(default=3, ge=1, le=5)

    # DeepSeek 沿用旧变量名（CHATBOT_API_KEY / CHATBOT_BASE_URL / CHATBOT_MODEL），
    # 已有 .env 不需要迁移。其余供应商各自使用 CHATBOT_<NAME>_* 变量。
    model: str = "deepseek-chat"
    base_url: str = "https://api.deepseek.com"
    api_key: SecretStr | None = None

    # Kimi（Moonshot）
    kimi_api_key: SecretStr | None = None
    kimi_base_url: str = "https://api.moonshot.cn/v1"
    kimi_model: str = "kimi-k3.1-pro"
    # Kimi 新版模型（如 kimi-k3.1-pro）只接受 1；需要时可单独覆盖。
    kimi_temperature: float = Field(default=1.0, ge=0.0, le=2.0)

    # 智谱 GLM
    glm_api_key: SecretStr | None = None
    glm_base_url: str = "https://open.bigmodel.cn/api/paas/v4"
    glm_model: str = "glm-5.4"

    # 通义千问（阿里云百炼 DashScope 的 OpenAI 兼容模式）
    qwen_api_key: SecretStr | None = None
    qwen_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    qwen_model: str = "qwen-plus"

    # 本地 Ollama（OpenAI 兼容模式；无需 API Key；默认只连本机回环）
    ollama_base_url: str = "http://127.0.0.1:11434/v1"
    ollama_model: str = "deepseek-r1:8b"
    # R1 蒸馏版思考较长，Agent 还是非流式整包返回；单独给本地模型更宽的超时
    ollama_timeout: float = Field(default=180.0, gt=0)
    # 工具调用模式：auto=deepseek-r1 走受约束 JSON 适配器、其它模型用原生 tools；
    # json=强制适配器；native=强制原生
    ollama_tool_mode: str = "auto"

    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    # 带入模型的历史轮数上限（当前轮提问不计；0 轮=不带上文）
    max_history: int = Field(default=20, ge=1, le=100)
    db_path: str = "chat.db"

    # ---- Agent 与搜索 ----
    model_timeout: float = Field(default=60.0, gt=0)
    search_url: str = "https://api.deepseek.com/v1/tools/search"
    search_timeout: float = Field(default=15.0, gt=0)
    search_count: int = Field(default=3, ge=1, le=5)
    agent_max_steps: int = Field(default=5, ge=1, le=10)

    @field_validator("default_provider", mode="before")
    @classmethod
    def _normalize_default_provider(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip().lower()
        if value not in PROVIDER_IDS:
            raise ValueError("default_provider 必须是 " + " / ".join(PROVIDER_IDS) + " 之一")
        return value

    @field_validator("ollama_tool_mode", mode="before")
    @classmethod
    def _normalize_ollama_tool_mode(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip().lower()
        if value not in ("auto", "json", "native"):
            raise ValueError("ollama_tool_mode 必须是 auto / json / native 之一")
        return value

    @field_validator("auth_scrypt_n")
    @classmethod
    def _validate_auth_scrypt_n(cls, value: int) -> int:
        if value & (value - 1):
            raise ValueError("auth_scrypt_n 必须是 2 的幂")
        return value

    @field_validator("auth_cookie_secure", mode="before")
    @classmethod
    def _empty_cookie_secure_is_auto(cls, value: object) -> object:
        if value == "":
            return None
        return value

    @property
    def api_key_value(self) -> str:
        """DeepSeek Key 的明文；未配置时为空串，绝不用于日志或响应。"""
        return self.api_key.get_secret_value() if self.api_key else ""

@lru_cache
def get_settings() -> Settings:
    """返回唯一的 Settings 实例；测试里调用 cache_clear() 重置。"""
    return Settings()
