"""区域桥接节点：只信任主节点签发的短时 HS256 JWT。

桥接节点不维护第二套用户登录；最终用户鉴权留在主节点。
共享密钥缺失或过短时拒绝一切请求（fail-closed），而不是关闭鉴权。
"""

from __future__ import annotations

import logging
import os
from typing import Any

from fastmcp import FastMCP
from fastmcp.server.auth import AuthContext
from fastmcp.server.auth.providers.jwt import JWTVerifier, StaticTokenVerifier
from fastmcp.server.middleware import AuthMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from .errors import ERROR_INVALID_ARGUMENT, ERROR_TOOL, error_result, http_error_type
from .jwt_bridge import BRIDGE_SCOPE, MIN_SECRET_BYTES
from .providers.base import Provider
from .gateway import MAX_PARAMS_BYTES, TOOL_ID_PATTERN, _validate_call

log = logging.getLogger("mcp-bridge")


def _trusted_caller(context: AuthContext, subject: str) -> bool:
    if context.token is None:
        return False
    return str(context.token.claims.get("sub", "")).strip() == subject


def build_bridge(
    provider: Provider,
    *,
    shared_secret: str | None,
    auth_enabled: bool = True,
    issuer: str = "mcp-gateway",
    audience: str = "mcp-bridge",
    subject: str = "gateway-node",
) -> FastMCP:
    if not auth_enabled:
        log.warning("bridge auth disabled explicitly; local development only")
        mcp = FastMCP("mcp-bridge")
    else:
        secret = (shared_secret or "").strip()
        if len(secret.encode("utf-8")) < MIN_SECRET_BYTES:
            log.error("bridge shared secret missing or too short; rejecting all requests")
            mcp = FastMCP(
                "mcp-bridge",
                auth=StaticTokenVerifier(tokens={}, required_scopes=[BRIDGE_SCOPE]),
            )
        else:
            verifier = JWTVerifier(
                public_key=secret,
                issuer=issuer,
                audience=audience,
                algorithm="HS256",
                required_scopes=[BRIDGE_SCOPE],
            )
            mcp = FastMCP(
                "mcp-bridge",
                auth=verifier,
                middleware=[AuthMiddleware(auth=lambda ctx: _trusted_caller(ctx, subject))],
            )

    @mcp.custom_route("/health", methods=["GET"], include_in_schema=False)
    async def health(_: Request) -> JSONResponse:
        return JSONResponse({"ok": True, "service": "mcp-bridge"})

    async def _forward(fn, *args) -> dict:
        status, envelope = await fn(*args)
        if status is not None and status >= 400:
            return error_result(http_error_type(status), str(envelope.get("error", envelope)), status_code=status)
        if isinstance(envelope, dict) and envelope.get("ok") is False:
            return error_result(ERROR_TOOL, str(envelope.get("error", "upstream tool error")))
        return envelope

    @mcp.tool()
    async def bridge_discover(query: str, limit: int = 5) -> dict:
        """发现企业数据工具（仅接受主节点 JWT）。"""
        if not query.strip():
            return error_result(ERROR_INVALID_ARGUMENT, "query must not be empty")
        return await _forward(provider.discover, query.strip(), limit)

    @mcp.tool()
    async def bridge_call(tool_id: str, params: dict[str, Any]) -> dict:
        """调用 bridge_discover 返回的企业数据工具。"""
        invalid = _validate_call(tool_id, params)
        if invalid:
            return invalid
        return await _forward(provider.call, tool_id.strip(), params)

    return mcp


def main() -> None:
    from .providers.mock import MockProvider

    logging.basicConfig(level=logging.INFO)
    auth_enabled = os.environ.get("BRIDGE_AUTH_ENABLED", "1").strip().lower() not in {"0", "false", "no", "off"}
    mcp = build_bridge(
        MockProvider(),
        shared_secret=os.environ.get("BRIDGE_SHARED_SECRET"),
        auth_enabled=auth_enabled,
    )
    mcp.run(
        transport="http",
        host=os.environ.get("BRIDGE_HOST", "127.0.0.1"),
        port=int(os.environ.get("BRIDGE_PORT", "8001")),
        stateless_http=True,
        show_banner=False,
    )


if __name__ == "__main__":
    main()
