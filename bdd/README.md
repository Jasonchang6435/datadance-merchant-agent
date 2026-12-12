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

第一种方式用 FastAPI TestClient。第二种经生产构建的 Next.js 代理访问隔离的测试 API，使用 127.0.0.1 的 19181 和 19182 端口。可用 API_PORT 和 WEB_PORT 指定空闲端口。CI 运行第二种，使用 [spring 样本](data/spring.json)。样本来自 5 个临时用户、8 张券和 55 笔本地业务交易。快照仅包含回放所需的公开合成数据，不含密钥和交易输入。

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
- 这套回归使用确定性规划器和 fixture 知识库，未验证真实模型规划、浏览器点击、DDC 远端索引、外部钱包签名或支付中断恢复。数据服务集成由原 CI 另测。
