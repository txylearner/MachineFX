"""登录门禁的请求/响应模型。

响应里永远不出现密码、密码哈希、会话令牌或 CSRF 以外的认证秘密；
会话令牌只通过 HttpOnly Cookie 传输。
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64, description="登录名")
    password: str = Field(min_length=1, max_length=128, description="登录密码")


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128, description="当前密码")
    new_password: str = Field(min_length=1, max_length=128, description="新密码")


class AuthStatusResponse(BaseModel):
    """公开状态：只告诉登录页账号是否已经初始化，不泄露用户名。"""

    initialized: bool


class AuthStateResponse(BaseModel):
    """登录成功或 /auth/me 的响应；会话令牌只在 Cookie 中。"""

    username: str
    csrf_token: str = Field(description="后续写请求需放在 X-CSRF-Token 请求头")


class LogoutResponse(BaseModel):
    logged_out: bool = True


class ChangePasswordResponse(BaseModel):
    changed: bool = True
