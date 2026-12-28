# 商户工作台 · 整合验收

## M1.2 对话工作台

以下是默认演示模式。另见[员工登录与门店权限](STAFF.md)。

首页可直接提问，侧栏可新建、恢复或删除对话。「高级工具」保留原表单。试问“我已经付款了，为什么券还在？”，接着问“那我下一步该怎么办？”，展开本轮依据，再问“这笔会员交易到账了吗？”。新建空对话后直接问“那怎么办？”应请求补充对象。切换样本时先新建对话，打开输入框下方的演示数据。仅有一笔合成订单的多种状态，无法借此查询任意订单。

- 浏览器通过 `POST /api/agent/dialog` 到达 `/agent/dialog`。list 初始化 HttpOnly SameSite Cookie，open 恢复，send 提交一轮，delete 删除。流式传送规划、工具和经核验的答案分段，最后收到 done 才更新对话。中断后先刷新历史确认是否已保存。单轮最多调用两个只读业务工具。
- LangGraph 负责解析、读取、组合。明确的上下文追问复查原工具，普通问题交给本机模型，附带已核实的上一业务类别。付款与会员联合查询分别出示依据。新问题含自填标识、跨商户要求或写入意图时停止处理。只有在新对话中显式选择 DDC-Dev 数据源才会只读查询服务端绑定的三个公开样本之一。网络不可用时停止，不回退到模拟订单。未启用模型也可使用四个演示入口和限定追问。
- 只在本人可信设备使用。服务端按浏览器凭证、所选演示店、会话编号分隔历史。两个店均可选，共享合成数据，不具备生产身份认证与租户授权。只用模拟数据。会话内容以明文存放在本地 SQLite，默认目录 `.merchant-state`，可用 MERCHANT_DIALOG_DIR 指定。每店每浏览器上限 50 个对话，每个 40 轮，最后更新七天后在下次数据库访问时清理。容器重建需另挂持久卷保留历史。清除 Cookie 会失去历史访问权。新一轮不允许客户端提交历史、工具或更改样本。并发按版本写入，迟到的响应无法恢复已删记录。
- Langfuse 使用独立随机会话标识关联多轮，仅记录限定摘要。离线验收运行 `python -m behave evaluations/dialog`。真实模型验收运行 `python scripts/check-dialog.py 3000 --traces`，端口替换为当前 Web 端口。未启用追踪时去掉 --traces。

### 数据来源与解释

- 确认本机 API 已以 MERCHANT_DDC_READONLY=1 启动。在首页选择 DDC-Dev · Membership 或两个 DDCTEST 样本，提问“请核对链上回执和日志”。每次链上查询均重新读取。用 `python scripts/check-ddc-dialog.py 3000` 对三组样本进行真实回查。不会自动查询用户输入的地址、订单或哈希。模拟门店不能证明真实商户交易。
- 规则出具事实卡。本机模型开启时，可以根据已核验业务类型和知识原理补充一段说明，客户话术、下一步和问题原因采用不同提示。模型无法调用工具，内容过滤不通过、无证据或模型故障时只保留规则结果。解释仅作辅助，无法保证与原始证据语义完全一致。可用 MERCHANT_DIALOG_WRITER=0 关闭解释。流式事件为 planning、tool、可选 explanation、delta 和 done，delta 传递规则核验后的分段文本，不展示模型生成中的未验证字词。

## 高级工具

原单次查询路径 `/api/agent/query` → `/agent/query`。每次成功读取仅调用一次业务工具，分析节点另记为 `analyze`。拒绝、澄清、模型超时均不生成业务结论。分析失败时仍保留原工具证据。

| 任务 | 证据与边界 | 来源草稿 |
| --- | --- | --- |
| 核对 Membership 交易 | 31337 模拟回执与指定事件流。检查代币编号、水位和区块，索引进度不明时保留未知 | #14、#15 |
| 核对支付与核销 | 固定的本地链订单，核销中断后只复查原付款，不自动补扣 | #15、#16 |
| 查询 SDK 知识库 | 0.4.0 源码固定在 SDK 提交 `38cc6ac5`，返回原文、版本、文件行号及摘要。模型只从候选引用中选择。生成接入清单仍使用演示版本 | #11、#12 |
| 自然语言问答 | 本机 Qwen 选择上述四个只读工具之一。参数绑定所选数据，拒绝签名、跨商户及重发请求 | #17 |
| DDC-Dev 对账 | 独立选择已知公开交易，服务端校验 44508 和创世块。禁用任意哈希、RPC 地址和钱包参数 | #10、#13 |
| 结果与证据 | 展示主线分析子代理的规则结论和来源。启用自托管 Langfuse 时显示 Trace ID，追踪只上传受限状态字段 | #18、#19 和主线 #20–22 |

## 启动

使用 Python 3.12 虚拟环境和 Node 24，在仓库根目录构建。默认可离线运行。Docker Compose 入口见 [README](../README.md)，容器默认不共享宿主模型、凭据或追踪。

```bash
python -m pip install -r requirements.lock -r requirements-bdd.lock -r requirements-langfuse.lock
npm ci --prefix web
npm run build --prefix web
python -m uvicorn merchant_mvp.api:app --host 127.0.0.1 --port 8000
```

在第二个终端运行 `npm run start --prefix web -- --hostname 127.0.0.1`，打开[商户工作台](http://127.0.0.1:3000)。

- 本机模型按[规划器说明](P17-LOCAL-PLANNER.md)准备。可分别复制 `config/planner.example.toml` 和 `config/llm.example.toml` 到对应的 `.local.toml`，用 `enabled = true` 开启意图选择和 SDK 引用筛选。后者还需要本机 bge-m3。模型不可用时，SDK 保留关键词引用并标记回退。请勿输入密钥或用户隐私。
- 启用[本机 Langfuse](LANGFUSE.md)时用其 API 启动命令替换上面的 uvicorn，并按该文档切换前端端口。已有实例可给 uvicorn 进程配置 `MERCHANT_LANGFUSE_ENABLED=1` 和 `MERCHANT_LANGFUSE_ENV_FILE` 指向原有的 agent.env，无需复制密钥。
- 需要只读测试网时，启动 API 前设置 `MERCHANT_DDC_READONLY=1`。页面只在点击运行后查询。确认页和钱包工具仍在[独立目录](../scripts/membership/README.md)，API 镜像仅引入对账函数。不得公开暴露未鉴权服务。

## 验收

```bash
python -m unittest discover -s tests -v
python -m merchant_mvp.evaluate
python -m behave bdd --no-capture
bash scripts/run-smoke.sh
bash bdd/run-web.sh
```

以上两个脚本需使用空闲端口。固定 BDD 隔离模型、追踪与公网查询。CI 另启数据库、检索、队列和对象存储测试。新订单与断点恢复见[随机交易和故障注入](../bdd/README.md)，只用独立 Anvil。真实模型回归和评分见[追踪验收](LANGFUSE.md)。

已启用测试网时，运行 `python scripts/check-workbench-ddc.py 3000`，将 3000 改为实际 Web 端口。结果保存至 `artifacts/ddc-*.json`。

1. Membership 依据[公开样本](../data/membership_ddc_dev.json)比对部署输入与运行时代码的 SHA-256、发卡输入、所有者、总量、持有人、区块及两侧事件。合约状态取查询时的 latest，后续变更可能导致重新核验不通过。此样本直接部署，不能证明工厂登记或商户后台查回。
2. DDCTEST 部署双方均无日志时单列 `deployment_consistent_no_logs`。必须另用事件样本证明非空日志按内容及次数匹配。
3. 失败回执、目标不符、未查到、日志缺失或差异与服务不可用分别报告。没有验证最终性，不据此重发。

## M1.1 对账与客服结论

- 在仓库根目录运行 `python -m behave evaluations/evidence --format progress --no-capture`。这组离线验收使用合成 RPC、Explore、独立订单和固定路由，通过 FastAPI 调用工作台。真实模型回归仍单独运行。
- DDCTEST 和 Membership 均以回执为准，核对目标日志中提供的交易哈希、区块哈希与区块高度。Explore 行和嵌套日志均须一致。可省略可选字段，提供空值或矛盾值时返回 `log_identity_conflict`，并标记来源、阶段与原因。禁止据此重发。
- 只有服务端提供独立的订单、Token 编号与接收者时，才能核对目标。当前首购回放有订单绑定，普通演示交易默认只确认事件与索引。一次订单无法唯一对应事件时转人工。即使身份匹配也没有验证当前权益可用性。
- 错链演示保留输入的 Chain ID，模拟无可用的受支持网络。直接查询和问答均应在读取回执或索引前停止。交易哈希与网络匹配且明确失败的回执可先判执行失败，成功结论仍需验证区块和确认数。
