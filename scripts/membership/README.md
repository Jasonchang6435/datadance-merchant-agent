# P13 · Membership 独立验证

SDK 提交 38cc6ac5 的 src/abi/Membership.json 包含构造和运行时代码。
脚本用完整提交号与文件 SHA-256 锁定。Solidity 源码来自 DDC-Market-Contracts
b12bf19d 的 src/Membership.sol，Keccak 与 SDK metadata 一致。
直接部署构造函数，未调用厂商 API 或工厂注册，不能据此认定商户后台自动识别合约。

## 本机 EVM

在仓库根目录使用锁文件中的 Python 3.12 环境，并确保 anvil 在 PATH 中。

```sh
python scripts/membership/verify.py ../DDC-Market-SDK
```

程序创建独立的 31337 环回节点，使用临时测试账户，验证部署、运行时代码、所有者、
总供应量、持有人及一条完整 Transfer。重复发放和非所有者操作用 eth_call 验证回退。
程序结束时关闭该节点。不能传入自定义 RPC。

## DDC-Dev 人工确认

```sh
python scripts/membership/serve.py ../DDC-Market-SDK
```

另一个工作区可改用 SDK 绝对路径。Chrome 访问 http://127.0.0.1:18731/ 。
本地服务提供四个固定资源和同源 POST /verify，只接收两笔公开交易的哈希，禁止页面嵌入。
交易请求由用户选择的 MetaMask 发起。切换网络按钮只请求已配置的 DDC-Dev。
仅使用 DDC-Dev 44508 专用钱包，连接后检查账户、创世块、原生测试币余额和费用。
输入总预算，按顺序在插件确认 DATM 部署和 tokenId=1 的 mint。两笔 value 均为零。
页面按 gasPrice 和估算量加 20% 建议，部署时另预留 150000 gas 给 mint。
预算是客户端提交前的限制。钱包可能改写费率，必须以钱包最终显示的费用为准。
如果拒绝、状态未知或余额不足，请核对 MetaMask 活动，禁止盲目重发。
收到哈希后使用只读刷新。可用已有交易哈希恢复，不需要密钥。
在同一个浏览器配置文件和来源保留状态。更换配置文件或清除站点数据后需要手工恢复。
页面收到哈希后最多轮询 10 次，每次隔 2 秒。两笔钱包回执和链上状态通过后，
自动请求本机 /verify。该端点独立校验 DDC-Dev 网络身份、交易输入、发送者、回执所在区块、
运行时代码、owner、总量和合成持有人，再比对 Explore 的两笔详情和目标合约日志。
单笔日志必须完整落在第一页，否则返回 incomplete_page。不会跟随重定向或接收任意 URL。
核验报告只包含阶段、区块、日志数和错误分类。未检查最终性。若页面等待超时或索引未出现，
请使用只读刷新，不能据此重发。曾用旧版页面完成的交易可在同一来源重新连接后核验。

该独立工具不接入工作台、MCP 或审批账本，也不属于默认 Compose 服务。
