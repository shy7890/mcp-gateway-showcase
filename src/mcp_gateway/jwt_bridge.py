"""双节点之间的短时 JWT 桥接鉴权。

主节点为每次桥接调用签发 5 分钟 HS256 令牌（iss/aud/sub/scope 全校验）；
桥接节点不维护第二套用户登录，只信任主节点签发的令牌。
共享密钥至少 32 字节；缺失或过短时拒绝一切请求（fail-closed）。
"""

from __future__ import annotations

import time

import jwt

MIN_SECRET_BYTES = 32
DEFAULT_TTL_SECONDS = 300
BRIDGE_SCOPE = "bridge:read"


class BridgeConfigError(RuntimeError):
    pass


def require_secret(secret: str) -> str:
    if len(secret.encode("utf-8")) < MIN_SECRET_BYTES:
        raise BridgeConfigError(
            f"bridge shared secret must be at least {MIN_SECRET_BYTES} bytes"
        )
    return secret


def issue_bridge_token(
    secret: str,
    *,
    issuer: str = "mcp-gateway",
    audience: str = "mcp-bridge",
    subject: str = "gateway-node",
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    now: int | None = None,
) -> str:
    require_secret(secret)
    now = int(time.time()) if now is None else now
    return jwt.encode(
        {
            "iss": issuer,
            "aud": audience,
            "sub": subject,
            "scope": BRIDGE_SCOPE,
            "iat": now,
            "nbf": now - 5,
            "exp": now + ttl_seconds,
        },
        secret,
        algorithm="HS256",
    )


def decode_bridge_token(
    token: str,
    secret: str,
    *,
    issuer: str = "mcp-gateway",
    audience: str = "mcp-bridge",
    subject: str = "gateway-node",
    now: int | None = None,
) -> dict:
    """独立校验函数（测试与运维检查用）；服务端运行时由 JWTVerifier 执行同等校验。"""
    require_secret(secret)
    claims = jwt.decode(
        token,
        secret,
        algorithms=["HS256"],
        issuer=issuer,
        audience=audience,
        options={"require": ["exp", "iss", "aud", "sub"]},
    )
    if claims.get("sub") != subject:
        raise jwt.InvalidTokenError("unexpected subject")
    if BRIDGE_SCOPE not in str(claims.get("scope", "")).split():
        raise jwt.InvalidTokenError("missing bridge scope")
    return claims
