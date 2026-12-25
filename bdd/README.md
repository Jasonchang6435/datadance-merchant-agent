# P15 商户交易 BDD

[行为规格](journeys.feature)覆盖订单、查单、索引恢复、接入知识和只读边界。交易由 SDK 模拟器在独立 Anvil 上生成。Agent 只读回放，每次查询都经过 HTTP、LangGraph、工具白名单和 MembershipService。测试进程替换服务工厂，以同一批回执、订单推导的模拟索引和 1 次本地确认构造真实对账服务。

## 不需要钱包的回归

在仓库根目录和 Python 3.12 虚拟环境内运行。

```bash
python -m pip install -r requirements.lock -r requirements-bdd.lock
python -m behave bdd --no-capture
npm ci --prefix web
npm run build --prefix web
bash bdd/run-web.sh
```

第一种方式用 FastAPI TestClient。第二种经生产构建的 Next.js 代理访问隔离的测试 API，使用 127.0.0.1 的 19181 和 19182 端口。可用 API_PORT 和 WEB_PORT 指定空闲端口。CI 分别运行两种，使用 [spring 样本](data/spring.json)。样本来自 5 个临时用户、8 张券和 55 笔本地业务交易。快照仅包含回放所需的公开合成数据，不含密钥和交易输入。

## 生成新交易

需要可信的本地 DDC-Market-SDK 工作目录，包括已构建的 dist/esm/index.js、src/abi、tools/token-simulator 及两处已安装的 node_modules。还需要 Node 22 和 PATH 中的 anvil。当前模拟器文件尚未进入 SDK 的 Git 版本，只有 SDK 提交号无法重建生成器。CI 不依赖生成器。

```bash
python bdd/capture.py --web /path/to/DDC-Market-SDK
python bdd/capture.py --web /path/to/DDC-Market-SDK spring summer autumn
```

省略种子会自动生成并打印随机种子。去掉 --web 可仅跑 API。每批固定 5 个用户、8 张券、最多 60 笔业务交易，随机分配持有人、赠送、转账、金额、到期和复购。在有效期内倾向全量核销，以覆盖发卡。每批在临时目录复制指定 SDK 文件，校验 Membership 产物哈希，使用本地链 31337 和临时账户。生成器选用库存模式，无远端 URL、钱包配置或签名入口。只在可信机器上使用可信 SDK 及依赖，临时目录不提供系统级隔离。

同种子重现行为计划，地址、哈希、区块和 Token ID 每次不同。完整回放使用输出目录里的 replay.json。SDK 日志和新样本保留在已忽略的 artifacts/journeys 下，Web 报告保留在 artifacts/web-bdd-* 下。运行失败即停止，先按日志检查失败步骤。

```bash
python -m behave bdd -D replay=artifacts/journeys/RUN/replay.json
bash bdd/run-web.sh artifacts/journeys/RUN/replay.json
```

## 验收边界

- 对照订单与原始事件检查商户实收、持券人、核销先后、首购发卡和复购前置条件。支付和优惠券由测试代码核账，当前 Agent 只判断 Membership。
- 每笔业务交易都交给 Agent，随机打乱并重复查询。发卡依据由合约地址和原始 topics 解码，预期由订单独立提供。索引延迟、缺失、冲突、不可用及恢复由测试构造。
- 大于 JavaScript 安全整数上限的 token_id 与 token_ids 元素在两个 HTTP 诊断入口都返回十进制字符串。小编号保留数字类型，内部规则仍用整数。消费者应将编号视作标识符，避免用 Number 转换。
- 这套回归使用确定性规划器、fixture 知识库和固定 SDK 源码，另测测试网入口默认关闭，未验证真实模型规划、浏览器点击、DDC 远端索引或外部钱包签名。数据服务集成由原 CI 另测。

## P16 支付和核销中断

在工作台选择“核对支付与核销”。[新增规格](checkout.feature)覆盖 9 种回执快照和 12 个并发查单请求。CI 同时跑原有 6 个商户场景。固定样本 [checkout.json](../data/checkout.json) 来自一次单独的 Anvil 故障测试，与 spring 的订单分开。

用前述环境和已构建的工作台生成一份全新故障样本。

```bash
python -m bdd.faults /path/to/DDC-Market-SDK
bash bdd/run-web.sh bdd/data/spring.json artifacts/faults-RUN/checkout.json
```

第一条命令启动临时链并自动走工作台回放。第二条用于单独复查已保存的样本。常规 capture.py 随机改变商户活动，故障订单仍使用固定样本。

1. 在本地发一张券，先让余额不足的付款交易真实回滚。随后提供两倍应付金额，便于发现多扣款。
2. 支付和核销各竞争 12 次。测试程序按订单与步骤独占创建文件，发送前记录交易哈希，丢弃发送响应后只按已存哈希取回回执。未获取回执时保留占用记录。
3. 用错误的合成券密钥模拟核销失败。测试程序按预设剧本完成一次正确核销，再单独绕过文件保护尝试第二次核销。检查商户和买方实际余额，并保留成功及回滚回执。全过程只使用临时链上的合成账户。
4. 测试 API 从文件加载订单和回执。超时及乱序由隐藏、重复或重新排列回执模拟，冲突由修改实验副本的事件生成。Agent 核对付款双方、币种、整数金额、合约、券编号、持有人哈希、核销事件及区块先后。相同哈希的重复通知合并，独立成功多次、证据不一致或无法绑定时转人工。

**验证范围**　Agent 只从已核对的本地证据恢复判断，不提交任何交易。工作台不能上传订单或回执。样本固定为单链、单商户、单订单、逐笔出块，事件形状与本地合约绑定。文件独占仅用于本次本地模拟，未验证断电持久性、多机器防重、链重组或生产钱包。测试模拟丢失响应，没有在广播时强杀进程。生产接入仍需可信订单来源、租户隔离、持久化唯一约束及独立链上回查。
