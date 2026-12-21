# MCP Gateway Showcase

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](LICENSE)

双节点 MCP 网关的**脱敏展示仓库**：面向 AI 客户端的受控金融/企业数据工具接入架构。

> 生产实现私有（商业数据 provider 凭据、部署拓扑与账户策略不公开）。
> 本仓库是按相同架构**重新实现**的可运行最小版本，含确定性 mock provider 与离线协议测试；
> 不是生产代码副本，不包含任何真实凭据、生产端点、账户白名单或商业数据。

## 解决什么问题

AI 客户端擅长表达研究问题，但不应该直接猜测商业 API 的参数形状，也不应该持有数据商凭据。
网关在客户端与数据 provider 之间提供一层受控边界：

- 客户端只看到稳定的 MCP 工具契约（discover → call）；
- 凭据、配额、并发与错误语义留在服务端；
- 上游失败保持为可操作的错误，不被包装成"看起来完整"的数据。

## 架构

```mermaid
flowchart LR
    A[AI 客户端] -->|MCP + 访问密钥/OAuth| B[主节点 gateway]
    B --> C[鉴权与调用方策略<br/>fail-closed]
    C --> D[工具契约校验<br/>tool_id / params 边界]
    D --> E[并发闸 + 429 指数退避]
    E --> F[Provider 接口]
    F --> G[Mock provider<br/>全合成数据]
    B -->|短时 HS256 JWT<br/>5 分钟 / iss·aud·sub·scope| H[区域桥接节点 bridge]
    H --> I[JWT 校验 + 受信调用方]
    I --> J[企业数据 Provider 接口]
```

生产拓扑为两个节点：主节点部署在境外 PaaS 容器（面向 AI 客户端的 OAuth 入口），
桥接节点部署在国内 Serverless HTTP 云函数（靠近数据 provider、满足区域合规）。
桥接节点不维护第二套用户登录，只信任主节点签发的短时 JWT。详见 [ARCHITECTURE.md](ARCHITECTURE.md)。

## 本仓库实现了什么（可运行、可测试）

| 层 | 实现 | 测试 |
| --- | --- | --- |
| 调用方鉴权 | SHA-256 哈希访问密钥注册表，常数时间比较，空注册表拒绝一切 | `test_auth.py` |
| 节点间鉴权 | 5 分钟 HS256 JWT，iss/aud/sub/scope 全校验，密钥 <32 字节 fail-closed | `test_jwt_bridge.py` |
| 上游韧性 | 全局并发闸（默认 3）、HTTP 429 与信封内 429 双形态识别、指数退避 | `test_resilience.py` |
| 错误语义 | 公开错误分类；上游失败不变成数据；密钥值从错误文本脱敏 | `test_redaction.py` |
| 协议契约 | 真实回环 HTTP 上的未授权拒绝、discover→call、参数边界、双节点代理全链路 | `test_protocol.py` |

**验证记录**：`44 passed`（2026-12-05，Python 3.12，fastmcp 3.4.11，全部离线）。
CI 在每次推送时复跑，见徽章。

生产实现中另有 GitHub OAuth（Redis + Fernet 加密状态存储）与按调用方白名单策略，
其设计在 ARCHITECTURE.md 中说明；本展示仓库用访问密钥路径保证无需外部 OAuth 应用即可本地运行。

## 快速运行

```bash
uv sync --extra dev

# 离线协议测试（回环 HTTP，不访问外网）
uv run pytest -q

# 一键双节点演示：启动 gateway + bridge（mock provider），执行 discover→call 全链路
uv run python scripts/run_demo.py
```

手动启动两个节点（均为回环监听 + mock provider）：

```bash
# 终端 1：桥接节点
BRIDGE_SHARED_SECRET=demo-bridge-secret-0123456789abcdef uv run python -m mcp_gateway.bridge

# 终端 2：主节点（演示用关闭鉴权仅限本机；生产默认 fail-closed）
GATEWAY_AUTH_ENABLED=0 BRIDGE_URL=http://127.0.0.1:8001/mcp \
  BRIDGE_SHARED_SECRET=demo-bridge-secret-0123456789abcdef uv run python -m mcp_gateway.gateway
```

MCP 端点为 `/mcp`，健康检查 `/health`。任何真实 provider 接入都需要操作者自己的授权凭据，
本仓库不提供。

## 目录

```text
src/mcp_gateway/
  auth.py          哈希访问密钥与 fail-closed
  jwt_bridge.py    短时 JWT 签发/校验
  resilience.py    并发闸与退避重试
  errors.py        错误分类与脱敏
  gateway.py       主节点（含桥接代理）
  bridge.py        区域桥接节点
  providers/       Provider 协议 + 确定性 mock
tests/             44 项离线契约与协议测试
examples/          Agent 调用序列示例
scripts/run_demo.py 一键双节点演示
```

## 安全边界

见 [SECURITY.md](SECURITY.md)。简而言之：无真实凭据、无生产端点、无账户白名单、
无商业数据、无 provider 受限代码；mock 数据全合成；全新 Git 历史。

## License

本仓库原创代码采用 [MIT + NO CLAUDE License (MITNC-1.0)](LICENSE)。该许可基于 MIT
条款，但不向 Anthropic, PBC 及其关联方授予任何权利。FastMCP、httpx、PyJWT 等依赖见
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)，其许可与上游数据条款不因本仓库而改变。
