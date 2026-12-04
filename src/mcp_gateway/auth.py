"""调用方鉴权：SHA-256 哈希访问密钥注册表 + fail-closed 策略。

服务端只保存 key_id -> SHA-256 摘要，不保存原始密钥；
验证使用常数时间比较；注册表为空时拒绝一切请求而不是放行。
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from collections.abc import Mapping

from fastmcp.server.auth import AccessToken, TokenVerifier

KEY_PREFIX = "gwsk_v1_"
KEY_SCOPE = "gateway:read"
_KEY_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def key_sha256(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def parse_key_hashes(raw: str | None) -> dict[str, str]:
    """解析环境变量中的 JSON 注册表；任何非法输入直接抛错（fail-closed）。"""
    if raw is None or not raw.strip():
        return {}
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"GATEWAY_KEY_HASHES is invalid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise RuntimeError("GATEWAY_KEY_HASHES must be a JSON object")
    parsed: dict[str, str] = {}
    for key_id, digest in value.items():
        if not isinstance(key_id, str) or _KEY_ID_RE.fullmatch(key_id) is None:
            raise RuntimeError("GATEWAY_KEY_HASHES contains an invalid key_id")
        if not isinstance(digest, str) or _SHA256_RE.fullmatch(digest) is None:
            raise RuntimeError(f"GATEWAY_KEY_HASHES contains an invalid digest for {key_id}")
        parsed[key_id] = digest
    return parsed


class HashedKeyVerifier(TokenVerifier):
    def __init__(self, hashes: Mapping[str, str]) -> None:
        super().__init__(required_scopes=[KEY_SCOPE])
        self._hashes = dict(hashes)

    async def verify_token(self, token: str) -> AccessToken | None:
        if not token.startswith(KEY_PREFIX):
            return None
        candidate = key_sha256(token)
        matched: str | None = None
        for key_id, expected in self._hashes.items():
            if hmac.compare_digest(candidate, expected):
                matched = key_id
        if matched is None:
            return None
        principal = f"access-key:{matched}"
        return AccessToken(
            token=token,
            client_id=principal,
            scopes=[KEY_SCOPE],
            expires_at=None,
            claims={"sub": principal, "principal_id": matched, "auth_method": "access_key"},
        )


def build_verifier(raw: str | None) -> HashedKeyVerifier:
    """空注册表返回一个拒绝所有令牌的验证器，而不是关闭鉴权。"""
    hashes = parse_key_hashes(raw)
    return HashedKeyVerifier(hashes)
