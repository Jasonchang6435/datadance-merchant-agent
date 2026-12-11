# P00 项目规格：商户接入与运营工作台

## 业务目标
在同一个工作台支持接入 DDC、查询与监控、审批与外部钱包执行、Explorer 对账。两条 Demo 业务是授予 Membership 和分发已有测试 Token。不做主网运行、Token 发行、自动签名、私钥保管或真实用户数据。

## 第一批的实际契约
单一合成链、单商户逻辑，部署链与合约地址均未核实。会员判定参照 [公开 Membership 合约固定提交](https://github.com/DataDanceChain/DDC-Market-Contracts/blob/b12bf19d91cfbac5dc93c1a9801f1a9c468587d5/src/Membership.sol)：mint 产生 Transfer(bytes32,bytes32,uint256)，from 为零，to 为非零；burn 不计入授予。当前适配器提供预解码的合成事件，不是对真实日志的 ABI 解码器。SDK/Explorer 接口由 ports 承接，版本化 onboarding 清单来自两套合成文档。Explorer 水位须对应会员事件流，覆盖回执区块的否定结论还需要可比较的区块哈希。成功回执与成功授予是不同的结论。

| 入口 | 输入 | 输出 |
|---|---|---|
| OnboardingPort / POST /onboarding/checks | 精确版本 | 清单及来源，或 unknown_version |
| ChainReadPort / ExplorerIndexPort | chain_id + tx_hash | 对应证据或明确的不可用、未找到等状态 |
| POST /cases/diagnose | chain_id、tx_hash、fixture scenario | 独立的 chain_status、membership_status、explorer_status，依据和证据 |
| CLI demo | 无 | 同一合成交易的三个独立索引快照 |

## 后续边界
P02 加工具编排和工作台，仍只读。P03 加 PostgreSQL 与真实租户边界、RBAC、Membership/Token 草案、审批及 FakeWallet。权限矩阵目标：viewer 读本租户；operator 建草案；approver 审批他人意图；auditor 只读审计；跨租户默认拒绝。当前批次不实施或宣称此矩阵已经生效。后续审批必须绑定经规范化的意图摘要，一旦修改参数要重新审批。独立读取外部回执，不以客户端上报为事实。实时 SDK、Explorer 和链连接须另核实后再做。

