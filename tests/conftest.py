"""协议测试夹具：在回环地址启动真实 HTTP 服务（离线，不访问外网）。"""

from __future__ import annotations

import pytest

from mcp_gateway.testing import LoopbackServer


@pytest.fixture
def serve():
    servers: list[LoopbackServer] = []

    def _serve(mcp) -> str:
        server = LoopbackServer(mcp)
        servers.append(server)
        return server.start()

    yield _serve
    for server in servers:
        server.stop()
