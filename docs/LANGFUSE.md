# 本机 Langfuse OSS 追踪

商户 Agent 使用 [Langfuse 开源核心](https://langfuse.com/handbook/chapters/open-source) 的追踪和评分功能。自托管服务和本机 Ollama 分别启动。默认运行 Agent 时不启用追踪。启用后仅接受 http://127.0.0.1:19300，原课程 demo 的云端配置会被拒绝。已有云端数据不会迁移或删除。

## 启动

在仓库根目录使用已激活的 Python 3.12 虚拟环境，先按 [P17](P17-LOCAL-PLANNER.md) 启用本机模型并构建工作台。需要 Docker Compose v2 和 curl。首次启动需要下载镜像，已有对应摘要的镜像可复用。

```bash
python -m pip install -r requirements.lock -r requirements-bdd.lock -r requirements-langfuse.lock
bash scripts/langfuse-local.sh up
bash scripts/langfuse-local.sh api
```

另开终端启动工作台。

```bash
MERCHANT_API_ORIGIN=http://127.0.0.1:19281 NEXT_TELEMETRY_DISABLED=1 node web/node_modules/next/dist/bin/next start web --hostname 127.0.0.1 --port 19282
```

打开[本机控制台](http://127.0.0.1:19300)，用 secrets/langfuse/login.txt 中的初始凭据登录。回到[工作台](http://127.0.0.1:19282)运行一次自然语言问答，点击结果中的 Trace ID。启动脚本在子进程中关闭 LangSmith 追踪并跳过回环代理。API 只读 agent.env 的地址、公钥和项目密钥，不需要管理员密码。关闭追踪时，停止 API 并按 P17 默认配置重新启动。

## 数据和凭据

- compose.langfuse.yaml 使用独立的 merchant-langfuse-oss 项目，镜像按摘要固定。本次验证的 Langfuse Web 和 Worker 为 3.225.7。只有 Web 发布回环端口。PostgreSQL、ClickHouse、MinIO、Valkey 和 Worker 只接入内部网络。Web 同时接入普通桥接网络以允许本机访问。关闭产品遥测和开放注册。仅用于本机开发。
- 首次启动生成 secrets/langfuse 下的 stack.env、agent.env、login.txt，权限为 0600。不要分享文件内容或包含已展开环境变量的 Compose 输出。备份时同时保护凭据和数据卷。不同工作树共用同一 Docker 项目，切换前需恢复对应文件，脚本不会覆盖已有凭据。
- 运行 bash scripts/langfuse-local.sh stop 可停止追踪服务并保留数据卷。用 up 重新启动。停止工作台和 API 分别在对应终端使用 Ctrl+C。

## 查看追踪

在 merchant-local 环境按 merchant.query 过滤，或从工作台打开当前请求的 Trace ID。

- AGENT 保存任务类型、最终选择、结果状态和工具调用数。
- GENERATION ollama.intent 保存实际模型调用的耗时、原始分类，以及 Ollama 有返回时的输入和输出 token 数。
- GUARDRAIL merchant.routing 标记应用检查后的选择和是否改判。此项是决策标记，其持续时间不代表整段策略耗时。
- TOOL 只在真正调用只读工具时创建。拒绝、澄清和缺少上下文均不应触发工具。直接指定任务跳过意图模型。SDK 源码筛选可另行使用模型。
- SPAN merchant.analyze 记录分析是否完成，不上传结论正文。

仅发送受限摘要，不将输入问题、回答、模型提示词、订单号、交易哈希、地址、工具参数或回执上报。不要把未筛选的 LangGraph 状态交给自动回调。导出采用异步队列，工作台显示 ID 仅表示本地生成。缺少配置、SDK 异常或网络问题不会触发交易重试。Langfuse 有权限的项目成员可以查看追踪，请仅使用合成案例。

## 真实本机模型 BDD 与分数

在已激活虚拟环境的终端执行。评分只使用本进程的 TestClient 和合成案例，CI 不依赖本机模型和追踪服务。

```bash
bash scripts/langfuse-local.sh evaluate
# 只回查已有报告，不产生新追踪
bash scripts/langfuse-local.sh verify
```

每个自然语言案例的原始选择与预期对比得到 merchant.intent_match，整个案例是否通过得到 merchant.bdd_pass。显式工具对照请求有独立追踪，不重复评分。测试集及指标解释见 P17 文档。

本地 artifacts/chat-report.json 含合成问答原文与评分依据，后续运行会覆盖它。回查只按该报告里的 ID 从自托管服务的 Trace 详情接口读取 Observations 和 Scores，检查父子关系、工具、模型、token 用量、答案摘要与两项分数。本机 Worker 异步入库，回查失败可单独重跑校验命令，避免重复生成追踪。
