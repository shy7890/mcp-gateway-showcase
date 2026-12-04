"""主节点 MCP 网关：鉴权、工具契约、上游韧性与错误语义。

生产架构中主节点面向 AI 客户端提供 GitHub OAuth + 访问密钥双鉴权；
本展示实现保留访问密钥路径（可本地运行），OAuth 路径见 ARCHITECTURE.md。
配置了桥接节点时，主节点为每次桥接调用签发短时 JWT 并代理 discover/call。
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

from fastmcp import Client, FastMCP
from fastmcp.server.auth.providers.jwt import StaticTokenVerifier
from starlette.requests import Request
from starlette.responses import JSONResponse

from .auth import build_verifier
from .errors import (
    ERROR_INVALID_ARGUMENT,
    ERROR_NOT_CONFIGURED,
    ERROR_TOOL,
    error_result,
    http_error_type,
)
from .jwt_bridge import issue_bridge_token
from .providers.base import Provider
from .resilience import UpstreamGate, call_with_backoff

log = logging.getLogger("mcp-gateway")

TOOL_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
MAX_PARAMS_BYTES = 64 * 1024


def _validate_call(tool_id: str, params: Any) -> dict | None:
    if not TOOL_ID_PATTERN.fullmatch(tool_id.strip()):
        return error_result(ERROR_INVALID_ARGUMENT, "invalid tool_id")
    if not isinstance(params, dict):
        return error_result(ERROR_INVALID_ARGUMENT, "params must be an object")
    size = len(json.dumps(params, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    if size > MAX_PARAMS_BYTES:
        return error_result(ERROR_INVALID_ARGUMENT, "params payload is too large")
    return None


def _classify(status: int | None, envelope: dict, secrets: list[str]) -> dict:
    """把上游响应分类为公开错误语义；成功响应原样透传。"""
    if status is not None and status >= 400:
        message = str(envelope.get("error", envelope))
        return error_result(
            http_error_type(status), message, secrets=secrets, status_code=status
        )
    if isinstance(envelope, dict) and envelope.get("ok") is False:
        return error_result(
            ERROR_TOOL, str(envelope.get("error", "upstream tool error")), secrets=secrets
        )
    return envelope


def build_gateway(
    provider: Provider,
    *,
    key_hashes_raw: str | None = None,
    auth_enabled: bool = True,
    capacity: int = 3,
    retries: int = 3,
    base_delay: float = 0.6,
    secrets: list[str] | None = None,
    bridge_url: str | None = None,
    bridge_secret: str | None = None,
) -> FastMCP:
    secrets = secrets or []
    gate = UpstreamGate(capacity)

    if auth_enabled:
        verifier = build_verifier(key_hashes_raw)  # 空注册表 => 拒绝一切
        mcp = FastMCP("mcp-gateway", auth=verifier)
    else:
        log.warning("gateway auth disabled explicitly; local development only")
        mcp = FastMCP("mcp-gateway")

    @mcp.custom_route("/health", methods=["GET"], include_in_schema=False)
    async def health(_: Request) -> JSONResponse:
        return JSONResponse({"ok": True, "service": "mcp-gateway"})

    async def _guarded(fn, *args) -> dict:
        async with gate:
            outcome = await call_with_backoff(
                lambda: fn(*args), retries=retries, base_delay=base_delay, secrets=secrets
            )
        if isinstance(outcome, dict):  # 重试耗尽的限流错误
            return outcome
        status, envelope = outcome
        return _classify(status, envelope, secrets)

    @mcp.tool()
    async def gateway_discover(query: str, limit: int = 5) -> dict:
        """按中文能力描述发现 provider 工具。必须先 discover 再 call，不得猜测 tool_id。"""
        if not query.strip():
            return error_result(ERROR_INVALID_ARGUMENT, "query must not be empty")
        return await _guarded(provider.discover, query.strip(), limit)

    @mcp.tool()
    async def gateway_call(tool_id: str, params: dict[str, Any]) -> dict:
        """调用 gateway_discover 返回的工具；params 严格按发现的参数说明填写。"""
        invalid = _validate_call(tool_id, params)
        if invalid:
            return invalid
        return await _guarded(provider.call, tool_id.strip(), params)

    if bridge_url and bridge_secret:
        async def _bridge_call(tool_name: str, arguments: dict) -> dict:
            if not bridge_url.startswith(("https://", "http://127.0.0.1", "http://localhost")):
                return error_result(ERROR_NOT_CONFIGURED, "bridge URL must be HTTPS (or loopback for local demo)")
            try:
                token = issue_bridge_token(bridge_secret)
                async with Client(bridge_url, auth=token, timeout=75.0) as client:
                    result = await client.call_tool_mcp(tool_name, arguments)
            except Exception as exc:  # noqa: BLE001 - 只暴露异常类型，不暴露细节
                log.warning("bridge proxy failed: %s", type(exc).__name__)
                return error_result(ERROR_TOOL, f"bridge call failed: {type(exc).__name__}", secrets=secrets)
            if isinstance(result.structuredContent, dict):
                return result.structuredContent
            for content in result.content:
                text = getattr(content, "text", None)
                if isinstance(text, str):
                    try:
                        parsed = json.loads(text)
                    except ValueError:
                        continue
                    if isinstance(parsed, dict):
                        return parsed
            return error_result(ERROR_TOOL, "bridge returned an unsupported response", secrets=secrets)

        @mcp.tool()
        async def bridge_discover(query: str, limit: int = 5) -> dict:
            """通过区域桥接节点发现企业数据工具（短时 JWT 代理）。"""
            return await _bridge_call("bridge_discover", {"query": query, "limit": limit})

        @mcp.tool()
        async def bridge_call(tool_id: str, params: dict[str, Any]) -> dict:
            """通过区域桥接节点调用企业数据工具。"""
            invalid = _validate_call(tool_id, params)
            if invalid:
                return invalid
            return await _bridge_call("bridge_call", {"tool_id": tool_id, "params": params})

    return mcp


def main() -> None:
    from .providers.mock import MockProvider

    logging.basicConfig(level=logging.INFO)
    auth_enabled = os.environ.get("GATEWAY_AUTH_ENABLED", "1").strip().lower() not in {"0", "false", "no", "off"}
    mcp = build_gateway(
        MockProvider(),
        key_hashes_raw=os.environ.get("GATEWAY_KEY_HASHES"),
        auth_enabled=auth_enabled,
        bridge_url=os.environ.get("BRIDGE_URL") or None,
        bridge_secret=os.environ.get("BRIDGE_SHARED_SECRET") or None,
    )
    mcp.run(
        transport="http",
        host=os.environ.get("GATEWAY_HOST", "127.0.0.1"),
        port=int(os.environ.get("GATEWAY_PORT", "8000")),
        stateless_http=True,
        show_banner=False,
    )


if __name__ == "__main__":
    main()
