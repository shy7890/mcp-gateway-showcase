"""Provider 中立接口。

真实商业 provider 适配器不在本仓库内；任何实现只要满足该协议，
即可接入网关的鉴权、限流、脱敏与错误语义层。
"""

from __future__ import annotations

from typing import Any, Protocol


class Provider(Protocol):
    async def discover(self, query: str, limit: int) -> tuple[int | None, dict[str, Any]]:
        """按能力描述发现工具；返回 (status_code, envelope)。"""
        ...

    async def call(self, tool_id: str, params: dict[str, Any]) -> tuple[int | None, dict[str, Any]]:
        """调用 discover 返回的工具；返回 (status_code, envelope)。"""
        ...
