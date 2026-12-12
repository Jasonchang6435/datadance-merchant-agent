# 商户 Agent 的 Langfuse 追踪

本阶段基于 P17，在 Python 端手动记录模型和只读工具的实际调用，复用课程仓库 langfuse-test 的项目配置。仅开启服务端追踪。默认关闭，原本的本地模型开关独立生效。

## 本机启动

先按 [P17](P17-LOCAL-PLANNER.md) 安装原有依赖并启用本机模型。下列命令在同一虚拟环境的仓库根目录执行。

```bash
python -m pip install -r requirements.lock -r requirements-bdd.lock -r requirements-langfuse.lock
export MERCHANT_LANGFUSE_ENV_FILE="$HOME/Documents/work/ai-agent-course-code/langfuse-test/.env"
export MERCHANT_LANGFUSE_ENABLED=1
python -m uvicorn merchant_mvp.api:app --host 127.0.0.1 --port 19281
```

另开终端，在构建过工作台的同一仓库运行以下命令。

```bash
MERCHANT_API_ORIGIN=http://127.0.0.1:19281 node web/node_modules/next/dist/bin/next start web --hostname 127.0.0.1 --port 19282
```

如需可点击的链接，在启动 API 前将 MERCHANT_LANGFUSE_PROJECT_ID 设为 Langfuse 项目页面 URL 中的项目 ID。未配置时只展示 Trace ID。项目 ID 不用于鉴权。若未指定文件，服务读取进程中的 LANGFUSE_PUBLIC_KEY、LANGFUSE_SECRET_KEY、LANGFUSE_BASE_URL。仅允许 https://jp.cloud.langfuse.com。文件按每行一项的 KEY=value 形式读取，只解析这三个键，不展开变量。不要将整个 demo 环境导入 shell 或放入前端、镜像和 Git。容器需要显式传入配置，Compose 默认不注入。重启后配置生效。取消 MERCHANT_LANGFUSE_ENABLED 并重启 API 即可关闭。

## 查看追踪

在 merchant-local 环境按 merchant.query 过滤，或从工作台打开当前请求的 Trace ID。

- AGENT 保存任务类型、最终选择、结果状态和工具调用数。
- GENERATION ollama.intent 保存实际模型调用的耗时、原始分类，以及 Ollama 有返回时的输入和输出 token 数。
- GUARDRAIL merchant.routing 标记应用检查后的选择和是否改判。此项是决策标记，其持续时间不代表整段策略耗时。
- TOOL 只在真正调用只读工具时创建。拒绝、澄清和缺少上下文均不应触发工具。直接指定任务时没有模型调用。

仅发送受限摘要，不将输入问题、回答、模型提示词、订单号、交易哈希、地址、工具参数或回执上报。不要把未筛选的 LangGraph 状态交给自动回调。导出采用异步队列，工作台显示 ID 仅表示本地生成。缺少配置、SDK 异常或网络问题不会触发交易重试。Langfuse 有权限的项目成员可以查看追踪，请仅使用合成案例。

## 真实本机模型 BDD 与分数

在已设置上述服务端环境变量的终端中运行。评分进程直接调用 TestClient，避免向外部提供的任意 Trace ID 写入分数。CI 只跑离线测试，测试中不使用云端密钥。

```bash
python -m behave evaluations/chat -D langfuse_scores=true --format progress --no-capture
python -m merchant_mvp.verify_langfuse
```

每个自然语言案例的原始选择与预期对比得到 merchant.intent_match，整个案例是否通过得到 merchant.bdd_pass。显式工具对照请求有独立追踪，不重复评分。此阶段写入 Trace 和 Score，未修改课程 demo 的 Dataset 或 Experiment。测试集及指标解释见 P17 文档。

本地 artifacts/chat-report.json 含合成问答原文与评分依据，后续运行会覆盖它。回查只按该报告里的 ID 读取 Observations 和 Scores，检查父子关系、工具、模型、token 用量、答案摘要与两项分数。云端需要一定的入库时间，回查失败可单独重跑校验命令，避免重复生成追踪。
