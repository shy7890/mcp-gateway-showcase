"""短时 JWT 桥接契约：签发、校验、过期/错配拒绝、fail-closed。"""

import time

import jwt
import pytest

from mcp_gateway.jwt_bridge import (
    BRIDGE_SCOPE,
    BridgeConfigError,
    decode_bridge_token,
    issue_bridge_token,
    require_secret,
)

SECRET = "demo-bridge-secret-0123456789abcdef"  # 32+ 字节，仅演示


def test_issue_and_decode_roundtrip():
    token = issue_bridge_token(SECRET)
    claims = decode_bridge_token(token, SECRET)
    assert claims["iss"] == "mcp-gateway"
    assert claims["aud"] == "mcp-bridge"
    assert claims["sub"] == "gateway-node"
    assert claims["scope"] == BRIDGE_SCOPE
    assert claims["exp"] - claims["iat"] == 300


def test_short_secret_fails_closed():
    with pytest.raises(BridgeConfigError):
        require_secret("short")
    with pytest.raises(BridgeConfigError):
        issue_bridge_token("short")


def test_expired_token_rejected():
    now = int(time.time())
    token = issue_bridge_token(SECRET, ttl_seconds=10, now=now - 3600)
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_bridge_token(token, SECRET)


def test_wrong_audience_rejected():
    token = issue_bridge_token(SECRET, audience="someone-else")
    with pytest.raises(jwt.InvalidAudienceError):
        decode_bridge_token(token, SECRET)


def test_wrong_issuer_rejected():
    token = issue_bridge_token(SECRET, issuer="rogue-issuer")
    with pytest.raises(jwt.InvalidIssuerError):
        decode_bridge_token(token, SECRET)


def test_wrong_subject_rejected():
    token = issue_bridge_token(SECRET, subject="not-the-gateway")
    with pytest.raises(jwt.InvalidTokenError):
        decode_bridge_token(token, SECRET)


def test_wrong_secret_rejected():
    token = issue_bridge_token(SECRET)
    with pytest.raises(jwt.InvalidSignatureError):
        decode_bridge_token(token, "another-secret-0123456789abcdef-xx")


def test_missing_scope_rejected():
    now = int(time.time())
    token = jwt.encode(
        {"iss": "mcp-gateway", "aud": "mcp-bridge", "sub": "gateway-node",
         "scope": "other:read", "iat": now, "exp": now + 300},
        SECRET, algorithm="HS256",
    )
    with pytest.raises(jwt.InvalidTokenError):
        decode_bridge_token(token, SECRET)
