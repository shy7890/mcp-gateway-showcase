"""脱敏与错误语义契约：密钥不出现在错误文本；上游失败不被包装成数据。"""

from mcp_gateway.errors import (
    ERROR_AUTH,
    ERROR_RATE_LIMITED,
    ERROR_UNAVAILABLE,
    REDACTED,
    http_error_type,
    is_rate_limited,
    redact,
)
from mcp_gateway.gateway import _classify


def test_redaction_removes_secrets():
    secret = "super-secret-token-value"
    text = f"upstream rejected Authorization: Bearer {secret} (key={secret})"
    out = redact(text, [secret])
    assert secret not in out
    assert out.count(REDACTED) == 2


def test_redaction_ignores_empty_secrets():
    assert redact("unchanged", ["", None]) == "unchanged"


def test_http_error_taxonomy():
    assert http_error_type(401) == ERROR_AUTH
    assert http_error_type(403) == ERROR_AUTH
    assert http_error_type(429) == ERROR_RATE_LIMITED
    assert http_error_type(503) == ERROR_UNAVAILABLE


def test_rate_limit_dual_form():
    assert is_rate_limited(429, {})
    assert is_rate_limited(200, "call failed, status: 429")
    assert is_rate_limited(200, {"error": "Too Many Requests"})
    assert not is_rate_limited(200, {"ok": True})


def test_upstream_auth_failure_stays_error():
    out = _classify(401, {"ok": False, "error": "credential rejected"}, [])
    assert out["ok"] is False
    assert out["error_type"] == ERROR_AUTH
    assert "data" not in out


def test_upstream_error_text_redacted_in_classify():
    secret = "leaked-secret-abc"
    out = _classify(500, {"ok": False, "error": f"boom {secret}"}, [secret])
    assert secret not in out["error"]
    assert out["error_type"] == ERROR_UNAVAILABLE


def test_success_passthrough():
    envelope = {"ok": True, "data": {"x": 1}}
    assert _classify(200, envelope, []) is envelope
