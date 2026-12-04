# 架构说明（脱敏）

本文描述生产系统的设计决策。生产实现私有；本仓库代码是按这些决策重写的展示实现。
文中不含生产 URL、账户标识、部署标识符或凭据。

## 1. 为什么是双节点

| 约束 | 单节点的问题 | 双节点的处理 |
| --- | --- | --- |
| AI 客户端入口 | 客户端（ChatGPT/Codex 等）需要稳定的境外 HTTPS OAuth 入口 | 主节点部署在境外 PaaS 容器，承担 OAuth 与工具目录 |
| 数据 provider 区域 | 企业数据 provider 接口在国内，跨境直连延迟高且不稳定 | 桥接节点部署在国内 Serverless HTTP 云函数，就近调用 |
| 鉴权复杂度 | 每个节点各维护一套用户登录会翻倍攻击面与运维成本 | 桥接节点只信任主节点签发的短时 JWT，无第二套 OAuth |
| 凭据边界 | 数据商凭据分散在多节点难以审计 | 每类凭据只存在于其必需节点的环境变量/密钥存储 |

## 2. 调用方鉴权（主节点）

生产主节点使用 FastMCP `MultiAuth` 组合两条路径：

1. **GitHub OAuth**（`GitHubProvider`）：面向交互式 AI 客户端。
   - OAuth 状态与客户端注册持久化在 Redis，外层 Fernet 加密（密钥派生自 OAuth client secret + 固定 salt）；
   - 授权同意记忆（`require_authorization_consent="remember"`），同一客户端复用凭据不重复登录；
   - 中间件按 GitHub login 白名单放行（单用户/小范围授权场景）。
2. **静态访问密钥**（`TokenVerifier`）：面向受控集成。
   - 服务端只存 `key_id -> SHA-256` 注册表（环境变量 JSON），不存原始密钥；
   - 密钥带版本前缀，验证用常数时间比较；每个密钥可独立吊销；
   - 与 OAuth 共用一个 fail-closed 中间件谓词，两种 claim 形态统一授权。

**fail-closed 启动**：生产鉴权开启时，缺少任何必需配置（公开 base URL、白名单、OAuth secret、Redis URL）
直接拒绝启动；密钥注册表为空时拒绝一切请求，而不是退化为无鉴权。
`MCP_AUTH_ENABLED=0` 仅允许本机开发。

展示仓库实现了路径 2 与 fail-closed 策略（`auth.py`），路径 1 的设计在此说明，
因为它依赖真实 OAuth 应用与 Redis，不适合无凭据本地运行。

## 3. 节点间鉴权（短时 JWT）

主节点为**每次**桥接调用签发 HS256 JWT：

```json
{
  "iss": "<主节点标识>", "aud": "<桥接节点标识>", "sub": "<主节点客户端标识>",
  "scope": "bridge:read", "iat": now, "nbf": now - 5, "exp": now + 300
}
```

- TTL 5 分钟，`nbf` 回拨 5 秒容忍节点间时钟漂移；
- 桥接节点用 `JWTVerifier` 校验签名、iss、aud、scope，中间件再校验 sub 等于受信主节点；
- 共享密钥 ≥32 字节；缺失/过短时桥接节点拒绝一切请求（fail-closed）；
- 桥接节点 URL 必须 HTTPS（本机演示允许回环 HTTP）。

展示实现见 `jwt_bridge.py` / `bridge.py`，测试覆盖过期、错配 iss/aud/sub、错签名、缺 scope。

## 4. 工具契约：discover-then-call

上游企业数据工具的名称与参数 schema 由 provider 定义，客户端不应猜测：

1. `discover(query)`：按中文能力描述匹配工具，返回 tool_id + 参数说明（候选数裁剪 1–20）；
2. `call(tool_id, params)`：tool_id 必须匹配 `^[A-Za-z0-9_-]{1,128}$`，params 为对象且 ≤64KB。

主节点对 provider 自有工具（股票/基金/宏观/公告等）直接暴露结构化参数工具；
对上游定义 schema 的工具（企业数据、官方金融服务）走 discover-then-call 桥接。

## 5. 上游韧性

- **并发闸**：全局 `asyncio.Semaphore`，默认 3。依据：生产上游账号 4 并发必触发 HTTP 429（实测），
  压到阈值内让超额请求在服务端排队，而不是被上游拒绝。
- **双形态限流识别**：HTTP 429，或 HTTP 200 + 信封内 `call failed, status: 429` 工具错误文本；
  两者都触发指数退避重试（默认 3 次，base 0.6s）。
- **重试耗尽**：返回 `upstream_rate_limited` + 可操作 retry_hint（降并发、稍后重试），
  不把上游原始错误文本直接抛给客户端。
- **会话与初始化**：provider 会话按 server 类型维护，初始化加锁，需要串行语义的调用单独加锁。
- **桥接 503**：云函数冷启动/上游临时故障返回 503 时，间隔重试一次，仍失败则标注上游暂不可用。

## 6. 错误语义与脱敏

公开错误分类：`upstream_auth` / `upstream_rate_limited` / `upstream_unavailable` /
`upstream_tool_error` / `not_configured` / `invalid_argument`。

原则：
- 上游 401/403/429/5xx 与 JSON-RPC 错误保持为错误，不补零、不包装空成功；
- 错误文本返回前经过脱敏（替换所有已配置密钥值）；日志只记录异常类型名；
- 测试断言凭据不出现在日志与错误响应中。

## 7. 部署形态（生产，脱敏描述）

| 节点 | 形态 | 关键配置 |
| --- | --- | --- |
| 主节点 | 境外 PaaS 容器，Streamable HTTP MCP | OAuth 应用凭据、Redis、密钥哈希注册表、上游 token，全部平台密钥注入 |
| 桥接节点 | 国内 Serverless HTTP 云函数（Python 运行时，平台规定端口） | 上游 API key、共享 HMAC 密钥；依赖预打包进部署目录 |

两节点均无状态（会话状态在 Redis/上游），可水平重启；健康检查与未授权 401 是部署后首验项。

## 8. 展示仓库与生产的差异（诚实清单）

| 项 | 生产 | 展示仓库 |
| --- | --- | --- |
| 调用方鉴权 | OAuth + 访问密钥 MultiAuth | 仅访问密钥路径 |
| Provider | 商业金融数据 + 企业数据 + 官方金融服务 | 确定性 mock（全合成） |
| 工具数量 | 20+ 结构化工具 + 桥接 discover/call | 2 网关工具 + 2 桥接工具 |
| 部署 | PaaS 容器 + Serverless 云函数 | 本机回环 HTTP |
| 代码来源 | 私有实现 | 按本架构重写，非复制 |
