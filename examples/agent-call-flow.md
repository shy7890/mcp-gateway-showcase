# Agent 调用序列示例

一次典型的企业数据研究调用（全部为合成数据）：

```text
用户问题："示例科技有限公司的登记状态和法定代表人是什么？"

1. AI 客户端 → gateway_discover(query="企业模糊搜索")
   ← {ok: true, tools: [{tool_id: "enterprise_fuzzy_search", params: {keyword: ...}}]}

2. AI 客户端 → gateway_call(tool_id="enterprise_fuzzy_search", params={keyword: "示例科技"})
   ← {ok: true, data: {enterprises: [{orgid: "demo-org-001", name: "示例科技有限公司"}]},
      source: "mock-provider（全合成）"}

3. AI 客户端 → bridge_discover(query="工商基本信息")
   主节点签发 5 分钟 JWT → 桥接节点校验 iss/aud/sub/scope
   ← {ok: true, tools: [{tool_id: "enterprise_profile", params: {orgid: ...}}]}

4. AI 客户端 → bridge_call(tool_id="enterprise_profile", params={orgid: "demo-org-001"})
   ← {ok: true, data: {status: "存续（合成数据）", legal_representative: "示例人物", ...}}

5. 客户端向用户呈现结果，标注数据来源与合成性质；重要结论回到原始披露核验。
```

失败路径示例：

```text
上游限流（HTTP 429 或信封内 "status: 429"）
  → 服务端指数退避重试（默认 3 次）
  → 仍失败：{ok: false, error_type: "upstream_rate_limited",
             retry_hint: "降低并发（同时最多 2-3 个工具调用），间隔数秒后重试"}

未携带令牌 / 令牌过期 / sub 不受信
  → HTTP 401，不进入工具逻辑

共享密钥缺失或过短
  → 节点拒绝一切请求（fail-closed），而不是关闭鉴权
```

客户端责任：保留来源、时间范围、单位与缺失字段；不把网关返回当作投资结论。
