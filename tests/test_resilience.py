"""上游韧性契约：双形态限流识别、指数退避、并发闸。"""

import asyncio

from mcp_gateway.errors import ERROR_RATE_LIMITED
from mcp_gateway.providers.mock import MockProvider
from mcp_gateway.resilience import UpstreamGate, call_with_backoff


async def test_http_429_retries_then_succeeds():
    provider = MockProvider(rate_limit_first_n=2)
    delays: list[float] = []

    async def fake_sleep(d):
        delays.append(d)

    outcome = await call_with_backoff(
        lambda: provider.call("enterprise_profile", {}),
        retries=3, base_delay=0.5, sleep=fake_sleep,
    )
    status, envelope = outcome
    assert status == 200 and envelope["ok"] is True
    assert delays == [0.5, 1.0]  # 指数退避


async def test_envelope_429_also_retried():
    provider = MockProvider(rate_limit_first_n=1, envelope_rate_limit=True)
    outcome = await call_with_backoff(
        lambda: provider.call("enterprise_profile", {}),
        retries=2, base_delay=0.01,
    )
    status, envelope = outcome
    assert status == 200 and envelope["ok"] is True


async def test_exhausted_retries_return_actionable_error():
    provider = MockProvider(rate_limit_first_n=10)
    outcome = await call_with_backoff(
        lambda: provider.call("enterprise_profile", {}),
        retries=1, base_delay=0.01,
    )
    assert isinstance(outcome, dict)
    assert outcome["ok"] is False
    assert outcome["error_type"] == ERROR_RATE_LIMITED
    assert "retry_hint" in outcome


async def test_non_rate_limit_error_not_retried():
    provider = MockProvider(fail_auth=True)
    outcome = await call_with_backoff(
        lambda: provider.call("enterprise_profile", {}),
        retries=3, base_delay=0.01,
    )
    status, envelope = outcome
    assert status == 401
    assert len(provider.calls) == 1  # 鉴权失败不重试


async def test_gate_caps_concurrency():
    gate = UpstreamGate(2)
    active = 0
    peak = 0

    async def work():
        nonlocal active, peak
        async with gate:
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.02)
            active -= 1

    await asyncio.gather(*(work() for _ in range(8)))
    assert peak <= 2


def test_gate_rejects_invalid_capacity():
    for bad in (0, 33):
        try:
            UpstreamGate(bad)
        except ValueError:
            continue
        raise AssertionError(f"capacity {bad} should be rejected")
