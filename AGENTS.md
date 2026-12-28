# 商户工作台协作约定

| 仍需判断的规则 | 自动验证 |
| --- | --- |
| 回答与证据只标记本轮实际查询的来源。拒绝、澄清和未绑定要保留未查询状态 | SourceLabel 共用来源，evaluations/dialog/dialog.feature 的选择测试网不代表已经查询，staff.feature 的无绑定与故障场景 |
| 话术改写只改变表达，不扩大原对象。缩短时保留已付款与核销未明的区别 | evaluations/dialog/dialog.feature 的顾客转述用例和 staff.feature 的缩写追问 |
| 授权、资料绑定和本地回放由后端决定。开发网商户资料无法证明真实订单 | tests/test_staff.py、evaluations/dialog/staff.feature、scripts/check-staff.py |
| 生产入口仅接受受信身份与服务端授权，回放需标明来源。禁止用开发配置降级 | tests/test_production.py、evaluations/production/security.feature、evaluations/production/stack.py |

CI 及本机都用 python -m behave evaluations/dialog --format progress --no-capture 运行对话场景。Web 代理检查在构建后执行 python scripts/check-staff.py。
