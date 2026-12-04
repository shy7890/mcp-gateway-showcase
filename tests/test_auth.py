"""访问密钥鉴权契约：哈希注册表、常数时间比较、fail-closed。"""

import pytest

from mcp_gateway.auth import KEY_PREFIX, KEY_SCOPE, build_verifier, key_sha256, parse_key_hashes

RAW_KEY = KEY_PREFIX + "demo-secret-key-0001"
HASHES = '{"demo-client": "' + key_sha256(RAW_KEY) + '"}'


def test_parse_valid_registry():
    parsed = parse_key_hashes(HASHES)
    assert parsed == {"demo-client": key_sha256(RAW_KEY)}


def test_parse_empty_is_empty():
    assert parse_key_hashes(None) == {}
    assert parse_key_hashes("  ") == {}


@pytest.mark.parametrize("raw", [
    "not-json",
    '["array"]',
    '{"BAD ID": "' + "a" * 64 + '"}',
    '{"ok-id": "too-short"}',
    '{"ok-id": "' + "g" * 64 + '"}',
])
def test_parse_invalid_raises(raw):
    with pytest.raises(RuntimeError):
        parse_key_hashes(raw)


async def test_verifier_accepts_registered_key():
    verifier = build_verifier(HASHES)
    token = await verifier.verify_token(RAW_KEY)
    assert token is not None
    assert token.claims["principal_id"] == "demo-client"
    assert KEY_SCOPE in token.scopes


async def test_verifier_rejects_wrong_key():
    verifier = build_verifier(HASHES)
    assert await verifier.verify_token(KEY_PREFIX + "wrong") is None


async def test_verifier_rejects_wrong_prefix():
    verifier = build_verifier(HASHES)
    assert await verifier.verify_token("Bearer " + RAW_KEY) is None


async def test_empty_registry_rejects_everything():
    verifier = build_verifier(None)
    assert await verifier.verify_token(RAW_KEY) is None
    assert await verifier.verify_token(KEY_PREFIX + "anything") is None
