"""上游韧性：并发闸 + 双形态限流识别 + 指数退避。

上游账号级并发阈值是实测出来的（生产环境 4 并发必触发 429），
因此默认把并发压到阈值以内，超出的请求在服务端排队而不是被上游拒绝；
限流重试使用指数退避，重试耗尽后返回可操作的错误而不是原样抛出上游文本。
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from .errors import ERROR_RATE_LIMITED, error_result, is_rate_limited

DEFAULT_CAPACITY = 3
DEFAULT_RETRIES = 3
DEFAULT_BASE_DELAY = 0.6


class UpstreamGate:
    """全局上游并发闸；所有 provider 调用共享同一个信号量。"""

    def __init__(self, capacity: int = DEFAULT_CAPACITY) -> None:
        if not 1 <= capacity <= 32:
            raise ValueError("capacity must be between 1 and 32")
        self._sem = asyncio.Semaphore(capacity)
        self.capacity = capacity

    async def __aenter__(self) -> "UpstreamGate":
        await self._sem.acquire()
        return self

    async def __aexit__(self, *exc: Any) -> None:
        self._sem.release()


async def call_with_backoff(
    attempt: Callable[[], Awaitable[tuple[int | None, Any]]],
    *,
    retries: int = DEFAULT_RETRIES,
    base_delay: float = DEFAULT_BASE_DELAY,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    secrets: list[str] | None = None,
) -> tuple[int | None, Any] | dict:
    """重复调用 attempt 直到成功或重试耗尽。

    attempt 返回 (status_code, body)；限流形态（HTTP 429 或信封内 429 文本）
    触发指数退避重试。非限流结果原样返回，由调用方分类。
    """
    last_status: int | None = None
    last_body: Any = None
    for i in range(retries + 1):
        last_status, last_body = await attempt()
        if not is_rate_limited(last_status, last_body):
            return last_status, last_body
        if i < retries:
            await sleep(base_delay * (2**i))
    return error_result(
        ERROR_RATE_LIMITED,
        "上游限流（429）：已自动退避重试仍失败。请降低并发或稍后重试，不要立即原样重发。",
        secrets=secrets,
        status_code=429,
        retry_hint="降低并发（同时最多 2-3 个工具调用），间隔数秒后重试",
    )
