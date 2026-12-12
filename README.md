# DataDance Merchant Agent · 第一批 MVP（P00 + P01）

个人作品，不是 DataDance 官方产品。当前只是 **Membership 只读对账核心**，不是已接好生产的 Agent。所有输入和来源均为合成 fixture，无 RPC、Explorer、钱包、签名、模型、数据库或云服务调用。不修改现有 DataDance GitHub 仓库。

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
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m uvicorn merchant_mvp.api:app --host 127.0.0.1 --port 8000
~~~

API 仅供本机演示。/docs 可查看请求；POST /onboarding/checks 输入 version（fixture-v1 或 fixture-v2）；POST /cases/diagnose 输入 chain_id=31337、tx_hash（0x 后 32 个 aa）、scenario=behind/unknown/mismatch 等。当前没有真实登录或租户隔离，不应公开部署。

## 文件与下一批

- docs/PROJECT_SPEC.md：范围、证据、端口和接口；docs/ADR-001-scope.md：为什么先 fixture。
- docs/acceptance-matrix.md：正常、失败和不确定场景。
- merchant_mvp/core.py：可单测规则；fixtures.py：离线数据与适配器；cli.py / api.py：真实入口。
- 下一批才做 P02（商户工作台、LangGraph 和只读工具）。Token/RBAC/审批留给 P03，不把模拟对账误写成已集成。


## P02 商户工作台（只读演示）

前端：Node.js 24、Next.js。后端：Python 3.12、FastAPI、LangGraph。
安装并构建：`python -m pip install -r requirements.lock`、`npm ci --prefix web`、`npm run build --prefix web`。
运行后端：`python -m uvicorn merchant_mvp.api:app --host 127.0.0.1 --port 8000`。
另开终端运行前端：`npm run start --prefix web -- --hostname 127.0.0.1`，打开 http://127.0.0.1:3000。

`bash scripts/run-smoke.sh` 会启动两个本地进程，验证 HTML、工作台代理、四种 Explorer 结果、SDK 证据与写入拒绝，结束即关闭进程。若端口占用，可设置 `API_PORT` 和 `WEB_PORT`。CI 打包源码、样例输出与冒烟结果，不是常驻部署。工作台仅用于合成数据；不含用户身份验证或真实模型，不应该公开绑定或接入生产数据。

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

这是个人作品集，不是 DataDance 官方产品。Actions 启动的是一次性测试环境；没有持续运行的公网服务。模型、链数据、钱包、业务资料均是离线或合成模拟；真实 DDC/Explore 集成、企业账户和生产环境部署不在此演示范围。

## Docker 部署（默认离线工作台）

```bash
docker compose up --build --wait
# 在同一台机器打开 http://127.0.0.1:3000
docker compose down
```

可用 `MERCHANT_WEB_PORT=13000 docker compose up --build --wait` 改宿主端口。FastAPI 只在容器网络可达；Next.js 默认只绑定宿主回环地址。在远程主机运行时，建议通过 SSH 转发访问，不要直接公开没有登录保护的演示。完整 PostgreSQL、检索及异步组件的集成验证仍由项目 CI 启动；默认 Compose 是最小可运行工作台，不会启动生产数据库或写链。

可从 `.env.example` 复制本地 `.env`，用于配置端口及测试网工具。测试网和本地钱包脚本见 [测试网准备](docs/TESTNET-SETUP.md)。工作台仍固定为合成数据；真实测试网检查需单独执行预检命令。

## P11 · SDK 原始证据

在工作台选择「查询 SDK 知识库」及 0.4.0。可试「mintMembership 参数」或「会员总量」。
内置 11 段固定提交的 Membership、BaseManager 和网络配置源码，来源和行号随结果返回。
人工检索标签只参与召回。未覆盖整个 SDK，也不能用 SDK 文档推断某笔交易已成功。
默认交易诊断仍使用合成样本。仓库中的 DDC-Market-SDK.LICENSE 对应这些摘录。

维护时可执行 `python scripts/extract_sdk.py ../DDC-Market-SDK --check` 校验版本、源码和许可证。
去掉 --check 只会重建清单中的指定片段。提取器只读取固定 Git 对象，不遍历工作目录。

## P12 · 可选模型筛选

使用宿主机后端时，复制 config/llm.example.toml 为 config/llm.local.toml，权限设为 600。
本机 Ollama 已安装 qwen3.5:4b 和 bge-m3 时，设置 enabled = true 即可。
兼容接口需同时支持 /v1/embeddings 和 /v1/chat/completions 的 JSON 输出。使用远程模型时，
在本机私有文件中填写 HTTPS base_url、model、embedding_model、api_key 和 allow_remote = true。
启用远程服务会发送 SDK 问题和公开源码片段，可能产生费用。不要在问题中填写钱包凭据。
此文件默认被 Git 和 Docker 忽略。Compose 不挂载配置，默认仍离线。

只对 0.4.0 有候选证据的知识问题运行。BGE 对候选重排，LLM 只能选择一个已有 ID 或拒答。
界面显示原文及出处。模型超时或响应不合规会保留词法候选并标明降级。
编排器仍使用 FakeModel，模型无法发起交易。无候选的查询不会传给模型。
