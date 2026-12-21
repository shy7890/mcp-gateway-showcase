# 安全边界与发布审查

## 本仓库不包含

- 真实 API key、OAuth client secret、访问密钥、HMAC 共享密钥、Cookie、Authorization 头；
- 生产 URL、云函数标识、PaaS 服务标识、Redis 连接串、部署 runbook；
- 账户白名单、用户/朋友配置、配额与账户权益细节；
- 商业 provider 的受限实现代码、接口文档或响应数据；
- 任何真实企业、真实证券代码对应的查询结果。

mock provider 的企业、人物、资本与记录全部合成（`demo-org-*` / 示例*），链接与标识均为占位。
测试密钥（`gwsk_v1_demo-*`、`demo-bridge-secret-*`）是公开的演示值，不是任何系统的真实凭据。

## Git 历史

本仓库使用全新初始化的 Git 历史，不携带任何私有仓库提交。
发布前审查清单（已执行，记录见作品集工作区 `docs/01-security-audit.md`）：

1. 全文件扫描生产域名、云函数标识、密钥形态字符串；
2. 确认无 `.env`、部署目录、第三方打包依赖；
3. 确认测试仅用合成数据与回环地址；
4. 确认许可证与第三方声明齐全。

## 运行时安全默认

- 鉴权默认开启；配置缺失/过短 → 拒绝一切请求（fail-closed），不降级为无鉴权；
- `*_AUTH_ENABLED=0` 仅限本机开发，启动时打印警告；
- 服务默认回环监听；桥接 URL 强制 HTTPS（本机演示例外回环）；
- 错误文本脱敏；日志只记录异常类型；
- 参数边界：tool_id 白名单正则、params ≤64KB、discover 候选裁剪。

## 再分发边界

本仓库 MITNC-1.0 许可仅覆盖原创展示代码。FastMCP/httpx/PyJWT 等依赖按其各自许可分发（见
THIRD_PARTY_NOTICES.md）。商业数据 provider 的接口、数据与商标不因本仓库获得任何再分发授权；
接入真实 provider 需操作者自行确认授权与条款。
