# P02 只读工作台

Next.js 同源 API → FastAPI → LangGraph → P01 确定性数据端口。
FakeModel 只提出一个工具调用。流程严格核对工具名称和参数与已提交的只读任务是否一致；输出来自工具，规划器不能添加权限或编造结果。当前只有一次工具调用，六次为配置上限，保留给后续流程。超时测试模拟工具或规划器主动抛出 TimeoutError；不声称 Python 会中断任意阻塞调用。本阶段工具没有外部 I/O；工作台代理设 5 秒请求截止。

本地验证：39 项 Python 测试通过；Next.js 生产构建通过；两个回环服务运行时，工作台 HTML 与 API 代理通过冒烟，覆盖 Behind、Unknown、Mismatch、Visible、SDK 版本来源与拒绝写操作。此记录不是 GitHub Actions 已运行或部署到公网的证明。
