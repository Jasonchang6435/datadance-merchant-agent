# P17 本机自然语言问答

本阶段基于草稿 #16。付款和核销读取 P16 的本地链快照，会员诊断和 SDK 资料使用原有演示数据。未引入 #12 的真实 SDK 片段重排，也没有连接 DDC、钱包或外部模型。

## 在开发机启用

Python 3.12 环境加载 requirements.lock 和 requirements-bdd.lock。需要本机 Ollama 已提供 qwen3.5:4b。默认不启用，不自动下载模型。

1. 在项目根目录复制 config/planner.example.toml 为 config/planner.local.toml。已有文件请保留。
2. 将 enabled 改为 true。保留指定模型和本机地址，超时范围为 1 到 45 秒。配置不需要密钥。
3. 启动 API 和工作台，在任务中选择“自然语言问答（本机模型）”。展开“演示数据”可切换订单快照、会员交易状态和 SDK 版本。模型只接收问题和固定分类说明。请仅输入合成问题，不要粘贴任何密钥、个人资料或真实业务数据。

以下命令分别在两个终端运行。Web 需要先运行 npm ci --prefix web 和 npm run build --prefix web。

```bash
python -m uvicorn merchant_mvp.api:app --host 127.0.0.1 --port 19271
MERCHANT_API_ORIGIN=http://127.0.0.1:19271 node web/node_modules/next/dist/bin/next start web --hostname 127.0.0.1 --port 19272
```

## 执行和核对

```bash
python -m unittest discover -s tests -p test_planner.py
python -m behave evaluations/chat --format progress --no-capture
python -m behave evaluations/chat -D web_port=19272 -D seed=merchant-17 --format progress --no-capture
```

第一条使用模拟 HTTP 响应，在 CI 运行。后两条需要本机模型，分别通过 TestClient 和工作台代理执行。模型未启用时显式失败。每次将结果写到已忽略的 artifacts/chat-report.json，保留多次报告时请分别归档。

[规格](../evaluations/chat/merchant.feature)含 21 个固定问题及 12 个随机组合。种子改变问题顺序及匹配的订单状态。每次检查模型原始分类、应用最终选择、调用次数、拒绝或澄清、证据字段和回答。成功查单再与相同参数的显式工具结果逐字段对比。原始分类和最终处理分开计数。用例可见且参与提示词调试，分数不能外推到生产或陌生业务。

## 运行边界

- 仅 task=chat 使用新路径。原有指定任务继续使用确定性规划器。配置关闭、模型超时、响应无效、选择越权或上下文缺失时不静默切换其他工具。
- Ollama 只可返回六个分类之一。四个只读工具分别查询订单、会员交易、SDK 知识和接入清单。另外两个分类为澄清、拒绝。模型无权填写参数。订单号、哈希、链、场景和文档版本来自受校验的请求。提问中的常见显式标识符会触发重新选择提示。
- 每轮只有一个问题，不存会话历史。当前问题只用于分类和知识检索。答案用工具返回的规范状态、原文摘录或接入清单拼装。模型不生成交易结论，也不能签名、重发、转账或发卡。
- 针对明确写入指令、跨商户请求和过于模糊的问法有附加规则。这些规则不能识别所有自然语言表达。实际权限边界是只读白名单和固定演示数据。尚未接入生产身份鉴权或租户隔离。
- 部署中不要公开暴露该开发服务。将 enabled 设为 false 并刷新页面即可恢复指定任务模式。配置仅作用于当前工作树。
