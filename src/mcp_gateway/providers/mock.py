"""确定性 mock provider：全合成企业数据，用于本地演示与离线协议测试。

不包含任何真实企业、真实接口或商业数据。可通过构造参数注入故障
（限流、鉴权失败、上游不可用），验证网关的错误语义与韧性层。
"""

from __future__ import annotations

import json
from typing import Any

from ..errors import ERROR_AUTH, ERROR_UNAVAILABLE

# 全合成工具目录与企业 fixture
_CATALOG = [
    {
        "tool_id": "enterprise_fuzzy_search",
        "description": "企业模糊搜索：按名称关键字查找企业标识",
        "params": {"keyword": "企业名称关键字（字符串）"},
    },
    {
        "tool_id": "enterprise_profile",
        "description": "企业工商基本信息：登记状态、法定代表人、注册资本",
        "params": {"orgid": "企业标识（来自模糊搜索）"},
    },
    {
        "tool_id": "risk_records",
        "description": "司法风险-被执行人：查询企业被执行记录",
        "params": {"orgid": "企业标识", "page": "页码（可选）"},
    },
]

_FIXTURES: dict[str, dict[str, Any]] = {
    "enterprise_fuzzy_search": {
        "enterprises": [
            {"orgid": "demo-org-001", "name": "示例科技有限公司"},
            {"orgid": "demo-org-002", "name": "示例制造有限公司"},
        ]
    },
    "enterprise_profile": {
        "orgid": "demo-org-001",
        "name": "示例科技有限公司",
        "status": "存续（合成数据）",
        "legal_representative": "示例人物",
        "registered_capital": "1000 万元（合成数据）",
    },
    "risk_records": {"orgid": "demo-org-001", "records": [], "note": "合成数据：无记录"},
}


class MockProvider:
    def __init__(
        self,
        *,
        rate_limit_first_n: int = 0,
        fail_auth: bool = False,
        fail_unavailable: bool = False,
        envelope_rate_limit: bool = False,
    ) -> None:
        self._rate_limit_left = rate_limit_first_n
        self._fail_auth = fail_auth
        self._fail_unavailable = fail_unavailable
        self._envelope_rate_limit = envelope_rate_limit
        self.calls: list[tuple[str, dict]] = []

    async def discover(self, query: str, limit: int) -> tuple[int | None, dict]:
        return await self._respond("discover", {"query": query})

    async def call(self, tool_id: str, params: dict[str, Any]) -> tuple[int | None, dict]:
        return await self._respond(tool_id, params)

    async def _respond(self, tool_id: str, params: dict) -> tuple[int | None, dict]:
        self.calls.append((tool_id, params))
        if self._fail_auth:
            return 401, {"ok": False, "error": "upstream credential rejected"}
        if self._fail_unavailable:
            return 503, {"ok": False, "error": "upstream temporarily unavailable"}
        if self._rate_limit_left > 0:
            self._rate_limit_left -= 1
            if self._envelope_rate_limit:
                # HTTP 200 + 信封内工具错误文本的限流形态
                return 200, {"ok": False, "error": "call failed, status: 429"}
            return 429, {"ok": False, "error": "too many requests"}
        if tool_id == "discover":
            query = str(params.get("query", ""))
            hits = [t for t in _CATALOG if query and query in t["description"]]
            return 200, {"ok": True, "tools": hits[: max(1, min(20, 5))]}
        if tool_id not in _FIXTURES:
            return 200, {"ok": False, "error": f"unknown tool_id: {tool_id}"}
        return 200, {"ok": True, "data": dict(_FIXTURES[tool_id]), "source": "mock-provider（全合成）"}
