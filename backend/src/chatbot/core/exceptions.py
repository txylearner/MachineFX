"""领域异常：Service 抛出语义化错误，应用层统一翻译成 HTTP 响应。

这样路由里不需要写 try/except，也不会把第三方错误的细节泄露给调用方。
"""

from __future__ import annotations


class ChatbotError(Exception):
    """所有业务异常的基类，status_code 决定返回给客户端的 HTTP 状态码。"""

    status_code = 500

    def __init__(
        self, message: str, *, headers: dict[str, str] | None = None
    ) -> None:
        super().__init__(message)
        self.message = message
        self.headers = headers


class EmptyFieldError(ChatbotError):
    """必填字段为空，属于调用方的请求错误。"""

    status_code = 400


class UnsupportedProviderError(ChatbotError):
    """请求了未注册的模型供应商，属于调用方的请求错误。"""

    status_code = 400


class ProviderKeyNotSupportedError(ChatbotError):
    """本地供应商不需要 API Key，不能保存或清除密钥。"""

    status_code = 400


class UnauthorizedError(ChatbotError):
    """未登录、登录已过期，或登录凭据不正确。"""

    status_code = 401


class ForbiddenError(ChatbotError):
    """已登录，但缺少 CSRF 令牌或不允许执行该操作。"""

    status_code = 403


class TooManyRequestsError(ChatbotError):
    """登录失败次数过多，短暂拒绝继续尝试。"""

    status_code = 429


class PasswordPolicyError(ChatbotError):
    """新密码不符合长度或可用性要求。"""

    status_code = 400


class InvalidPasswordError(ChatbotError):
    """修改密码时提供的当前密码不正确。"""

    status_code = 400


class InvalidUploadError(ChatbotError):
    """上传文件类型、大小或内容不合法。"""

    status_code = 400


class MissingFileError(ChatbotError):
    """请求的文件不存在。"""

    status_code = 404


class SessionNotFoundError(ChatbotError):
    """会话不存在。"""

    status_code = 404


class ModelCallError(ChatbotError):
    """上游模型调用失败。"""

    status_code = 502


class StorageError(ChatbotError):
    """数据库读写失败：一次事务已经整体回滚，调用方可以安全重试。"""

    status_code = 500


class EmptyReplyError(ModelCallError):
    """模型返回空内容：按上游失败处理（502），且不写入历史。"""


class ServiceUnavailableError(ChatbotError):
    """依赖未配置或暂不可用（例如没填 API Key）。"""

    status_code = 503


class ProjectNotFoundError(ChatbotError):
    """项目不存在。"""

    status_code = 404


class ProjectArchivedError(ChatbotError):
    """项目已归档，不能新建运行。"""

    status_code = 409


class ProjectValidationError(ChatbotError):
    """项目字段、技能或资料不合法。"""

    status_code = 400


class UnsupportedSkillError(ChatbotError):
    """Skill 不存在或版本不可用。"""

    status_code = 400


class DeliveryNotAvailableError(ChatbotError):
    """没有可导出的成功运行。"""

    status_code = 404


class SearchError(Exception):
    """搜索数据源失败。

    它刻意不继承 ChatbotError：搜索属于“工具执行失败”，
    由 Agent 循环捕获后作为工具结果回传给模型，不能直接变成 HTTP 错误。
    """
