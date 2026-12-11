# DataDance Merchant Agent · 第一批 MVP（P00 + P01）

个人作品，不是 DataDance 官方产品。当前只是 **Membership 只读对账核心**，不是已接好生产的 Agent。所有输入和来源均为合成 fixture，无 RPC、Explorer、钱包、签名、模型、数据库或云服务调用。不修改现有 DataDance GitHub 仓库。

## 不用任何依赖：运行离线 Demo
需要 Python 3.10+，进入解压后的仓库根目录执行：

~~~bash
python3 -m merchant_mvp.cli demo
python3 -m merchant_mvp.cli onboard fixture-v1
python3 -m unittest discover -s tests -p test_core.py -v
~~~

同一笔成功回执在区块 120，三种 Explorer 情况分别输出：
- 会员索引水位 118：confirmed / mint_observed / behind；
- 无水位：confirmed / mint_observed / unknown；
- 水位 125、区块哈希匹配但无记录：confirmed / mint_observed / mismatch。

另有 visible、reverted、pending、wrong_chain、undecodable、index_fork 等 fixture。结果中的 source、chain_id、tx_hash、observed_at 是模拟证据，不代表真实测试网。

## 可选：本机启动 API 和运行全部测试

~~~bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m uvicorn merchant_mvp.api:app --host 127.0.0.1 --port 8000
~~~

API 仅供本机演示。/docs 可查看请求；POST /onboarding/checks 输入 version（fixture-v1 或 fixture-v2）；POST /cases/diagnose 输入 chain_id=31337、tx_hash（0x 后 32 个 aa）、scenario=behind/unknown/mismatch 等。当前没有真实登录或租户隔离，不应公开部署。

## 文件与下一批

- docs/PROJECT_SPEC.md：范围、证据、端口和接口；docs/ADR-001-scope.md：为什么先 fixture。
- docs/acceptance-matrix.md：正常、失败和不确定场景。
- merchant_mvp/core.py：可单测规则；fixtures.py：离线数据与适配器；cli.py / api.py：真实入口。
- 下一批才做 P02（商户工作台、LangGraph 和只读工具）。Token/RBAC/审批留给 P03，不把模拟对账误写成已集成。


## P02 商户工作台（只读演示）

前端：Node.js 24、Next.js。后端：Python 3.12、FastAPI、LangGraph。
安装并构建：`python -m pip install -r requirements.lock`、`npm ci --prefix web`、`npm run build --prefix web`。
运行后端：`python -m uvicorn merchant_mvp.api:app --host 127.0.0.1 --port 8000`。
另开终端运行前端：`npm run start --prefix web -- --hostname 127.0.0.1`，打开 http://127.0.0.1:3000。

`bash scripts/run-smoke.sh` 会启动两个本地进程，验证 HTML、工作台代理、四种 Explorer 结果、SDK 证据与写入拒绝，结束即关闭进程。若端口占用，可设置 `API_PORT` 和 `WEB_PORT`。CI 打包源码、样例输出与冒烟结果，不是常驻部署。工作台仅用于合成数据；不含用户身份验证或真实模型，不应该公开绑定或接入生产数据。
