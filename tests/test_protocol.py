"""端到端 MCP 协议契约：鉴权拒绝、discover-then-call、参数边界、双节点 JWT 代理。

在 127.0.0.1 回环地址启动真实 Streamable HTTP 服务，全程离线。
"""

import pytest
from fastmcp import Client

from mcp_gateway.auth import KEY_PREFIX, key_sha256
from mcp_gateway.bridge import build_bridge
from mcp_gateway.gateway import build_gateway
from mcp_gateway.jwt_bridge import issue_bridge_token
from mcp_gateway.providers.mock import MockProvider

RAW_KEY = KEY_PREFIX + "demo-secret-key-0001"
HASHES = '{"demo-client": "' + key_sha256(RAW_KEY) + '"}'
SECRET = "demo-bridge-secret-0123456789abcdef"


def _payload(result):
    return result.structured_content or result.data


async def test_unauthenticated_rejected(serve):
    url = serve(build_gateway(MockProvider(), key_hashes_raw=HASHES))
    with pytest.raises(Exception):
        async with Client(url) as client:
            await client.call_tool("gateway_discover", {"query": "企业"})


async def test_wrong_key_rejected(serve):
    url = serve(build_gateway(MockProvider(), key_hashes_raw=HASHES))
    with pytest.raises(Exception):
        async with Client(url, auth=KEY_PREFIX + "wrong-key") as client:
            await client.call_tool("gateway_discover", {"query": "企业"})


async def test_empty_registry_fail_closed(serve):
    url = serve(build_gateway(MockProvider(), key_hashes_raw=None))
    with pytest.raises(Exception):
        async with Client(url, auth=RAW_KEY) as client:
            await client.call_tool("gateway_discover", {"query": "企业"})


async def test_discover_then_call_flow(serve):
    url = serve(build_gateway(MockProvider(), key_hashes_raw=HASHES))
    async with Client(url, auth=RAW_KEY) as client:
        found = _payload(await client.call_tool("gateway_discover", {"query": "企业模糊搜索"}))
        assert found["ok"] is True
        tool_id = found["tools"][0]["tool_id"]
        result = _payload(await client.call_tool(
            "gateway_call", {"tool_id": tool_id, "params": {"keyword": "示例"}}
        ))
        assert result["ok"] is True
        assert "全合成" in result["source"]


async def test_invalid_tool_id_rejected(serve):
    url = serve(build_gateway(MockProvider(), key_hashes_raw=HASHES))
    async with Client(url, auth=RAW_KEY) as client:
        out = _payload(await client.call_tool("gateway_call", {"tool_id": "../etc/passwd", "params": {}}))
        assert out["ok"] is False
        assert out["error_type"] == "invalid_argument"


async def test_oversized_params_rejected(serve):
    url = serve(build_gateway(MockProvider(), key_hashes_raw=HASHES))
    async with Client(url, auth=RAW_KEY) as client:
        out = _payload(await client.call_tool(
            "gateway_call",
            {"tool_id": "enterprise_profile", "params": {"blob": "x" * (64 * 1024 + 1)}},
        ))
        assert out["ok"] is False
        assert out["error_type"] == "invalid_argument"


async def test_bridge_rejects_missing_jwt(serve):
    url = serve(build_bridge(MockProvider(), shared_secret=SECRET))
    with pytest.raises(Exception):
        async with Client(url) as client:
            await client.call_tool("bridge_discover", {"query": "企业"})


async def test_bridge_rejects_short_secret_fail_closed(serve):
    url = serve(build_bridge(MockProvider(), shared_secret="short"))
    with pytest.raises(Exception):
        async with Client(url, auth=issue_bridge_token(SECRET)) as client:
            await client.call_tool("bridge_discover", {"query": "企业"})


async def test_bridge_accepts_valid_jwt(serve):
    url = serve(build_bridge(MockProvider(), shared_secret=SECRET))
    async with Client(url, auth=issue_bridge_token(SECRET)) as client:
        out = _payload(await client.call_tool("bridge_discover", {"query": "工商基本信息"}))
        assert out["ok"] is True
        assert out["tools"][0]["tool_id"] == "enterprise_profile"


async def test_bridge_rejects_wrong_subject(serve):
    url = serve(build_bridge(MockProvider(), shared_secret=SECRET))
    token = issue_bridge_token(SECRET, subject="rogue-client")
    with pytest.raises(Exception):
        async with Client(url, auth=token) as client:
            await client.call_tool("bridge_discover", {"query": "企业"})


async def test_dual_node_proxy_flow(serve):
    """主节点签发短时 JWT -> HTTP 代理 -> 桥接节点校验 -> mock provider。"""
    bridge_url = serve(build_bridge(MockProvider(), shared_secret=SECRET))
    gateway_url = serve(build_gateway(
        MockProvider(), key_hashes_raw=HASHES,
        bridge_url=bridge_url, bridge_secret=SECRET,
    ))
    async with Client(gateway_url, auth=RAW_KEY) as client:
        found = _payload(await client.call_tool("bridge_discover", {"query": "工商基本信息"}))
        assert found["ok"] is True
        result = _payload(await client.call_tool(
            "bridge_call", {"tool_id": "enterprise_profile", "params": {"orgid": "demo-org-001"}}
        ))
        assert result["ok"] is True
        assert result["data"]["name"] == "示例科技有限公司"


async def test_rate_limit_surfaced_as_actionable_error(serve):
    provider = MockProvider(rate_limit_first_n=10)
    url = serve(build_gateway(provider, key_hashes_raw=HASHES, retries=1, base_delay=0.01))
    async with Client(url, auth=RAW_KEY) as client:
        out = _payload(await client.call_tool("gateway_call", {"tool_id": "enterprise_profile", "params": {}}))
        assert out["ok"] is False
        assert out["error_type"] == "upstream_rate_limited"
        assert "retry_hint" in out
