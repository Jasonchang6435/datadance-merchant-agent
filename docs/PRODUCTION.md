# M1.4 单机部署与验收

本配置用于企业登录预演。工作台只查授权门店的合成回放。API 在内部网络，默认关闭外部模型、Langfuse 及 DDC-Dev。不要录入真实订单、个人资料或密钥。开发模式的访问码和历史库不迁移。生产入口只用 compose.production.yaml，禁止叠加演示端口。

## 先准备身份与存储

1. 为工作台注册独立 OIDC 客户端，授权码流程，HTTPS 回调为 MERCHANT_ORIGIN 加 `/oauth2/callback`。只给这个客户端签发对应受众的 ID Token，不与资源 API 共用受众。要求已验证企业邮箱，提供 groups 声明或可用的 UserInfo。网关校验 nonce 并使用 PKCE S256，服务端用固定发行者、单值受众、时间、kid 和预置 RSA 公钥复核 RS256 令牌。外部组无门店授权能力。参见 [OIDC 校验](https://openid.net/specs/openid-connect-core-1_0.html#IDTokenValidation) 和 [网关配置](https://oauth2-proxy.github.io/oauth2-proxy/configuration/overview/)。
2. 由密钥管理系统在仓库外分别挂载两个只读目录。限制到对应容器运行用户可读。网关目录放 client（客户端密钥）、cookie（随机 32 字节 ASCII，均无尾换行）、tls.crt（含证书链）、tls.key。网关镜像按 [7.15.6](https://github.com/oauth2-proxy/oauth2-proxy/releases/tag/v7.15.6) 摘要固定。
3. API 目录放 security.json 和 staff.json。以下占位符须替换。公钥按可信渠道核对 kid，至少 2048 位。数据密钥由独立的 32 个随机字节编码为 64 位小写十六进制，监控令牌另生成 32 个随机字节并采用无填充 Base64URL。禁止将文件内容放入日志、镜像、聊天或 PR。

```json
{
  "issuer":"https://id.example.org",
  "audience":"merchant-workbench",
  "origin":"https://merchant.example.org",
  "public_keys":{"issuer-key-id":"<RSA public key PEM>"},
  "active":"k1",
  "keys":{"k1":"<data key>"},
  "metrics_token":"<metrics token>",
  "session_minutes":30,
  "requests_per_minute":90,
  "logins_per_minute":5
}
```

```json
{
  "shops":{"north":{"name":"北店回放","replay":"paid"}},
  "staff":{"clerk":{"subject":"opaque-idp-sub","shops":["north"]}}
}
```

## 部署和回退

用同一提交构建经过测试的 api 和 web 镜像，分别发布并记录摘要。在仓库外创建仅含引用的 release.env。origin 与浏览器地址完全一致，无末尾斜杠。仅在回环地址发布 TLS 端口，外部入口需提供受控的四层转发，保留域名并限制访问和请求大小。

```dotenv
MERCHANT_API_IMAGE=registry.example.org/merchant-api@sha256:<digest>
MERCHANT_WEB_IMAGE=registry.example.org/merchant-web@sha256:<digest>
MERCHANT_CONFIG_DIR=/srv/merchant/api
MERCHANT_GATEWAY_DIR=/srv/merchant/gateway
MERCHANT_ORIGIN=https://merchant.example.org
MERCHANT_ISSUER=https://id.example.org
MERCHANT_CLIENT=merchant-workbench
MERCHANT_DOMAIN=example.org
MERCHANT_HTTPS_PORT=8443
```

```bash
docker compose -f compose.production.yaml --env-file /srv/merchant/release.env config --quiet
docker compose -f compose.production.yaml --env-file /srv/merchant/release.env up -d --wait
curl -fsS https://merchant.example.org/ping
```

仅运行一个 API 进程。SQLite 状态使用专用持久卷。会话标题和正文分开用 AES-GCM 加密，绑定归属、门店、对话、版本和字段。元数据仍可见，卷与备份需另加密并限制访问。离线备份前停写，保存一致的卷快照和对应密钥版本，隔离环境演练恢复。轮换时先添加新键再切换 active，避免复用 kid。保留在用旧密钥直至相关记录及备份失效。启动、开始对话及事务写入前按密钥抽查可解密性，不能替代全量恢复验证。回退时恢复上一对镜像及兼容配置，保留在用密钥和卷，重新执行上方检查。不要用 down -v。

## 验收和告警

- 网关 /ping、内部 API /health、/ready 和 Web /api/ready 分别检查进程与就绪。额外用两名企业测试员工走浏览器登录、越权拒绝、撤权、退出和重启。应用退出不保证身份服务的全局会话结束。检查来源标记，订单必须显示回放。
- 仅在内部网络用独立 Bearer 令牌抓取 API /metrics。merchant_events_total 按事件和结果统计，进程重启清零，slow_headers 表示响应头等待超过一秒。告警关注持续未就绪、5xx、maintenance failed、限流和拒绝激增。接入外部采集端并做一次告警演练后再放行。
- merchant.audit 只记录时间、动作、结果、门店和主体摘要。摘要仍可关联，限制日志读取、导出与保留期限。不要开启带查询串的入口访问日志。
- CI 运行 `python -m behave evaluations/production`，使用临时发行者及真实 TLS 网关验证登录、授权、重启和退出。手动复跑先按 Docker 工作流构建镜像，导出 MERCHANT_API_IMAGE 和 MERCHANT_WEB_IMAGE，再运行 `python evaluations/production/stack.py`。测试只使用临时合成身份，不能替代企业租户联调。
