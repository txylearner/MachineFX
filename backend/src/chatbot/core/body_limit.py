"""请求体大小限制中间件。

FastAPI 在执行路由依赖/解析 JSON 前，超大请求体可能先占用内存或被完整读入。
本中间件在 ASGI 入口、鉴权之前检查：

- 认证接口（`/api/auth/*`、根路径 `/auth/*`）：最多 16 KiB；
- 其它接口：最多 `CHATBOT_UPLOAD_MAX_BYTES + 2 MiB`（默认 12 MiB，兼容 10MB 上传与 multipart 开销）。

有 `Content-Length` 时直接按头部拒绝；无长度（chunked）的写请求会最多缓冲到上限，
超出立即返回 413，不会进入 FastAPI 解析或登录限流。生产环境 Caddy 仍应作为外围防线。
"""

from __future__ import annotations

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .config import get_settings

AUTH_BODY_LIMIT_BYTES = 16 * 1024
BODY_METHODS = frozenset({"POST", "PUT", "PATCH"})
AUTH_PATH_PREFIXES = ("/api/auth/", "/auth/")


async def _reject_too_large(send: Send) -> None:
    body = '{"detail":"请求体过大"}'.encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json"),
                (b"cache-control", b"no-store"),
                (b"content-length", str(len(body)).encode("ascii")),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class BodySizeLimitMiddleware:
    """在应用入口限制请求体字节数；超出时在鉴权/解析前返回 413。"""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    @staticmethod
    def _limit_for(path: str) -> int:
        if path.startswith(AUTH_PATH_PREFIXES):
            return AUTH_BODY_LIMIT_BYTES
        upload_limit = int(get_settings().upload_max_bytes)
        return upload_limit + 2 * 1024 * 1024

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = str(scope.get("method", "GET")).upper()
        limit = self._limit_for(path)
        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        raw_length = headers.get(b"content-length")

        if raw_length is not None:
            try:
                declared = int(raw_length)
            except ValueError:
                declared = None
            if declared is not None and declared > limit:
                await _reject_too_large(send)
                return

        # chunked（无 Content-Length）写请求：最多缓冲到上限后再交给应用；
        # 超限立即 413，不让超大 body 进入路由依赖/鉴权/解析。
        if raw_length is None and method in BODY_METHODS:
            chunks: list[bytes] = []
            total = 0
            while True:
                message: Message = await receive()
                if message["type"] != "http.request":
                    break
                chunk = message.get("body", b"")
                total += len(chunk)
                if total > limit:
                    await _reject_too_large(send)
                    return
                chunks.append(chunk)
                if not message.get("more_body", False):
                    break

            full_body = b"".join(chunks)
            delivered = False

            async def replay_receive() -> Message:
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": full_body, "more_body": False}
                return {"type": "http.disconnect"}

            await self.app(scope, replay_receive, send)
            return

        await self.app(scope, receive, send)
