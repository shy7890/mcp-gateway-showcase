"""一键双节点演示：回环启动 gateway + bridge（mock provider），执行 discover→call 全链路。

不访问外网、不需要任何真实凭据。用法：uv run python scripts/run_demo.py
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fastmcp import Client  # noqa: E402

from mcp_gateway.auth import KEY_PREFIX, key_sha256  # noqa: E402
from mcp_gateway.bridge import build_bridge  # noqa: E402
from mcp_gateway.gateway import build_gateway  # noqa: E402
from mcp_gateway.providers.mock import MockProvider  # noqa: E402
from mcp_gateway.testing import LoopbackServer  # noqa: E402

DEMO_KEY = KEY_PREFIX + "demo-secret-key-0001"
DEMO_SECRET = "demo-bridge-secret-0123456789abcdef"


def _show(label: str, payload) -> None:
    print(f"\n== {label} ==")
    print(json.dumps(payload, ensure_ascii=False, indent=2)[:600])


async def main() -> int:
    bridge = LoopbackServer(build_bridge(MockProvider(), shared_secret=DEMO_SECRET))
    bridge_url = bridge.start()
    gateway = LoopbackServer(build_gateway(
        MockProvider(),
        key_hashes_raw=json.dumps({"demo-client": key_sha256(DEMO_KEY)}),
        bridge_url=bridge_url,
        bridge_secret=DEMO_SECRET,
    ))
    gateway_url = gateway.start()
    print(f"bridge: {bridge_url}\ngateway: {gateway_url}")
    try:
        async with Client(gateway_url, auth=DEMO_KEY) as client:
            found = (await client.call_tool("gateway_discover", {"query": "企业模糊搜索"})).structured_content
            _show("gateway_discover", found)
            searched = (await client.call_tool(
                "gateway_call",
                {"tool_id": "enterprise_fuzzy_search", "params": {"keyword": "示例"}},
            )).structured_content
            _show("gateway_call · 企业模糊搜索", searched)
            profile = (await client.call_tool(
                "bridge_call",
                {"tool_id": "enterprise_profile", "params": {"orgid": "demo-org-001"}},
            )).structured_content
            _show("bridge_call · 工商基本信息（经短时 JWT 代理）", profile)
        print("\nOK: 双节点全链路演示完成（全合成数据）。")
        return 0
    finally:
        gateway.stop()
        bridge.stop()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
