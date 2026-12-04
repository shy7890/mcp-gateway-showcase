"""错误语义与凭据脱敏。

上游失败必须保持为错误：不能把缺失字段补成 0，也不能把拒绝包装成空成功。
错误文本在返回客户端前经过脱敏，任何已配置的密钥值不得出现在响应或日志中。
"""

from __future__ import annotations

import re
from typing import Any

# 公开错误分类：客户端可据此决定重试、降并发或人工介入
ERROR_AUTH = "upstream_auth"
ERROR_RATE_LIMITED = "upstream_rate_limited"
ERROR_UNAVAILABLE = "upstream_unavailable"
ERROR_TOOL = "upstream_tool_error"
ERROR_NOT_CONFIGURED = "not_configured"
ERROR_INVALID_ARGUMENT = "invalid_argument"

_RATE_LIMIT_PATTERN = re.compile(
    r"status[:\s]*429|too\s+many\s+requests|rate\s*-?\s*limit", re.IGNORECASE
)

REDACTED = "[REDACTED]"


def http_error_type(status_code: int) -> str:
    if status_code in (401, 403):
        return ERROR_AUTH
    if status_code == 429:
        return ERROR_RATE_LIMITED
    if status_code >= 500:
        return ERROR_UNAVAILABLE
    return ERROR_TOOL


def is_rate_limited(status_code: int | None, body: Any) -> bool:
    """识别两种限流形态：HTTP 429，或 HTTP 200 + 信封内工具错误文本。

    部分上游把限流包装成正常响应里的工具错误；只认 HTTP 状态会漏掉一半。
    """
    if status_code == 429:
        return True
    text = body if isinstance(body, str) else str(body)
    return bool(_RATE_LIMIT_PATTERN.search(text))


def redact(text: str, secrets: list[str]) -> str:
    """把错误文本中出现的密钥值替换为占位符；空密钥忽略。"""
    for secret in secrets:
        if secret:
            text = text.replace(secret, REDACTED)
    return text


def error_result(
    error_type: str,
    message: str,
    *,
    secrets: list[str] | None = None,
    status_code: int | None = None,
    retry_hint: str | None = None,
) -> dict:
    result: dict = {
        "ok": False,
        "error": redact(message, secrets or []),
        "error_type": error_type,
    }
    if status_code is not None:
        result["status_code"] = status_code
    if retry_hint:
        result["retry_hint"] = retry_hint
    return result
