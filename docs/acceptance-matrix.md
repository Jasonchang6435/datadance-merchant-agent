# 第一批验收矩阵

| 场景 | 预期 |
|---|---|
| 同一回执、索引水位落后 / 无水位 / 已覆盖且缺记录 | behind / unknown / mismatch |
| 对应链上事件已被索引 | visible |
| 回执失败 / 未见回执 / 确认数不足 | reverted / pending / confirming |
| 不支持的链 / 查不到交易 / RPC 不可用 | wrong_chain / not_found / unavailable；不报告无业务事件 |
| 不相关合约 / burn / ABI 或目标日志不可解 | not_observed / not_observed / unknown |
| 错误区块分支 / 错误索引流 | unknown，不误报 mismatch |
| CLI 与 HTTP | 入口可运行；不合法输入拒绝；结果标记 fixture |
| 租户真正隔离、Token 和审批 | 范围外（P03） |

