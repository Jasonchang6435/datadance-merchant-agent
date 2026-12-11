# P01 验证结果 · 2026-12-11

- 环境：Python 3.12.16，FastAPI 0.141.1，HTTPX 0.28.1，Uvicorn 0.52.1；依赖使用此环境已有版本。
- python3 -m unittest discover -s tests -v：32 项通过。其中核心/CLI 27 项（含 19 个具名业务场景），API 5 项。Starlette TestClient 发出 HTTPX 集成弃用提醒，未造成失败。
- python3 -m merchant_mvp.cli demo：已实际执行；三种模拟快照见 demo-output.json。
- 额外启动 Uvicorn 在本机随机端口，通过真实 HTTP 验证 /health 和三种 /cases/diagnose 状态，均符合预期。服务已停止。
- 未验证：真实 DDC RPC、真实 SDK/Explorer 接口、原始日志 ABI 解码、链上写入、模型、租户与权限。不能凭此报告宣称生产可用。
