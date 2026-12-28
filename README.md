# <img src="web/public/ddc.png" width="34" alt="" /> DataDance Merchant Agent · 商户只读工作台

个人项目，仅供本机验证。默认使用合成订单和会员记录，可查询固定版本的 SDK 源码。可按需启用本机模型、自托管 Langfuse 和三组 DDC-Dev 公开样本。工作台没有签名、付款或广播入口。[员工模式](docs/STAFF.md)支持本地登录、服务端门店白名单与开发网商户资料查询。[M1.4 单机部署与验收](docs/PRODUCTION.md)提供独立 OIDC 入口。企业租户联调与真实门店订单仍待接入。

首页支持连续提问、恢复历史、按轮查看证据，以及显式选择 DDC-Dev 公开样本进行真实只读核验。演示对话存储在本机，请勿输入密钥和客户信息。原表单移至 /tools。

[统一工作台与验收步骤](docs/WORKBENCH.md) · [商户 BDD](bdd/README.md) · [本机追踪](docs/LANGFUSE.md)

## 不用任何依赖：运行离线 Demo
需要 Python 3.10+，进入解压后的仓库根目录执行：

~~~bash
python3 -m merchant_mvp.cli demo
python3 -m merchant_mvp.cli onboard fixture-v1
python3 -m unittest discover -s tests -p test_core.py -v
~~~

同一笔成功回执在区块 120，三种 Explorer 情况分别输出：
- 会员索引水位 118：confirmed / mint_observed / behind；
- 无水位：confirmed / mint_observed / unknown；
- 水位 125、区块哈希匹配但无记录：confirmed / mint_observed / mismatch。

另有 visible、reverted、pending、wrong_chain、undecodable、index_fork 等 fixture。结果中的 source、chain_id、tx_hash、observed_at 是模拟证据，不代表真实测试网。

## 可选：本机启动 API 和运行全部测试

~~~bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock -r requirements-bdd.lock -r requirements-langfuse.lock
python -m unittest discover -s tests -v
python -m uvicorn merchant_mvp.api:app --host 127.0.0.1 --port 8000
~~~

API 仅供本机演示。/docs 可查看请求；POST /onboarding/checks 输入 version（fixture-v1 或 fixture-v2）；POST /cases/diagnose 输入 chain_id=31337、tx_hash（0x 后 32 个 aa）、scenario=behind/unknown/mismatch 等。当前没有真实登录或租户隔离，不应公开部署。

## 文件与下一批

- docs/PROJECT_SPEC.md：范围、证据、端口和接口；docs/ADR-001-scope.md：为什么先 fixture。
- docs/acceptance-matrix.md：正常、失败和不确定场景。
- merchant_mvp/core.py：可单测规则；fixtures.py：离线数据与适配器；cli.py / api.py：真实入口。


## P02 商户工作台（只读演示）

前端：Node.js 24、Next.js。后端：Python 3.12、FastAPI、LangGraph。
安装并构建：`python -m pip install -r requirements.lock`、`npm ci --prefix web`、`npm run build --prefix web`。
运行后端：`python -m uvicorn merchant_mvp.api:app --host 127.0.0.1 --port 8000`。
另开终端运行前端：`npm run start --prefix web -- --hostname 127.0.0.1`，打开 http://127.0.0.1:3000。

`bash scripts/run-smoke.sh` 会启动两个本地进程，验证 HTML、工作台代理、四种 Explorer 结果、SDK 证据与写入拒绝，结束即关闭进程。若端口占用，可设置 `API_PORT` 和 `WEB_PORT`。CI 打包源码、样例输出与冒烟结果，不是常驻部署。工作台只应绑定回环地址。

## 面试演示顺序

1. 本地打开工作台，依次选择「索引落后」「无水位」「索引已覆盖但缺记录」，展开链回执与 Explorer 证据。
2. 查询 SDK 文档，对比同一问题在不同版本的引用；没有该版本时不借用别的版本。
3. 在最近一次 Actions 的 Artifacts 下载 `approval-lifecycle.json`，说明不同操作者审批及 FakeWallet 边界；下载 `ingestion-example.json` 和 `evaluation-report.json` 查看验证证据。
4. 可选读 `campaign-evidence.json`，它只证明模拟活动到回执的关联路径，不证明实际销售成效。

| 阶段 | 文档 |
| --- | --- |
| P00–P01 | [项目规格](docs/PROJECT_SPEC.md) · [验收矩阵](docs/acceptance-matrix.md) |
| P02 | [只读工作台](docs/P02-VERIFICATION.md) |
| P03 | [审批账本](docs/P03-APPROVAL.md) |
| P04 | [版本知识库](docs/P04-RETRIEVAL.md) |
| P05 | [资料接入与 MCP](docs/P05-INGESTION-MCP.md) |
| P06 | [离线评测](docs/P06-EVALUATION.md) |
| P07 | [可选 Neo4j 扩展](docs/ADR-007-optional-campaign-graph.md) |

Actions 只启动一次性测试环境。企业账户与生产部署尚待验收。

## Docker 部署（默认离线工作台）

```bash
docker compose up --build --wait
# 在同一台机器打开 http://127.0.0.1:3000
docker compose down
```

可用 `MERCHANT_WEB_PORT=13000 docker compose up --build --wait` 改宿主端口。FastAPI 只在容器网络可达；Next.js 默认只绑定宿主回环地址。在远程主机运行时，建议通过 SSH 转发访问，不要直接公开没有登录保护的演示。完整 PostgreSQL、检索及异步组件的集成验证仍由项目 CI 启动；默认 Compose 是最小可运行工作台，不会启动生产数据库或写链。

可从 `.env.example` 复制本地 `.env`，用于配置端口及测试网工具。测试网和本地钱包脚本见 [测试网准备](docs/TESTNET-SETUP.md)。设置 `MERCHANT_DDC_READONLY=1` 后重启 API 可启用固定样本对账。

## P15 商户随机交易与 BDD

见[运行说明与验收边界](bdd/README.md)。在本地链生成交易，或通过工作台代理离线回放固定样本。

## P16 支付与核销恢复

在工作台选择“核对支付与核销”，通过原交易回执判断是否已付款、是否已核销以及何时需要人工处理。详见[本地故障测试与验收范围](bdd/README.md#p16-支付和核销中断)。

## P17 本机模型问答

[启用说明和真实模型 BDD](docs/P17-LOCAL-PLANNER.md)介绍如何使用本机 qwen3.5:4b 选择只读工具、核对答案与原始证据。默认关闭。

## Langfuse 追踪与 BDD 评分

按[接入说明](docs/LANGFUSE.md)启用可选服务端追踪，使用本机自托管 Langfuse OSS。在工作台查看 Trace ID，区分模型原始选择、应用改判和真实工具调用。默认关闭。
