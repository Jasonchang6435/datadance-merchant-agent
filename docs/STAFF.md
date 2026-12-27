# M1.3 本机员工工作台

员工模式只对已登录员工开放对话。门店名称是本地别名。北岸店可绑定 SDK Demo 的 DDC-Dev 商户资料，南山店默认不绑定。订单来自同一笔 Anvil 31337 交易的不同回放阶段。资料匹配无法证明订单归属、真实付款或顾客权益。没有生产订单源、企业统一登录、钱包操作或主网写入。

## 开始试用

从仓库根目录使用工作台原有 Python 环境和 Web 依赖。只在本机回环地址运行。以下初始化命令只在新目录使用一次。省略 `--sdk-demo` 就不会联网，也不会绑定资料。

```bash
python scripts/init_staff.py --sdk-demo
MERCHANT_STAFF_FILE="$PWD/secrets/staff/staff.local.json" python -m uvicorn merchant_mvp.api:app --host 127.0.0.1 --port 19681
```

另开终端启动前端。

```bash
npm run build --prefix web
MERCHANT_API_ORIGIN=http://127.0.0.1:19681 npm run start --prefix web -- --hostname 127.0.0.1 --port 19682
```

打开 [工作台](http://127.0.0.1:19682)，使用本机 secrets/staff/login.txt 中对应员工的访问码。管理员保管此文件，只向本人分发对应一行。不要复制到问题、截图、工单或 Git。

| 员工 | 门店 | 如何验收 |
| --- | --- | --- |
| north-clerk | 北岸店 | 选择查询商户资料，追问“查看依据”。问“订单”，应看到已付款、缺核销回执 |
| south-clerk | 南山店 | 问“商户资料”，应明确未绑定。问“订单”，应看到付款和核销已完成 |
| manager | 两店 | 切换门店，历史和回放分别展示，退出后原登录失效 |

从“订单”继续问“怎么回复顾客？”、“再简短一点”、“会不会重复扣款？”。本机模型可从自由表达中识别解释对象和答复用途。交易状态、门店和数据源始终由服务端决定。顾客话术为演练用途。

## 信任边界

- 仅配置 API 进程。未设置 MERCHANT_STAFF_FILE 时为原有独立演示模式，无法读取员工会话或查询开发网商户资料。已设置但文件缺失或损坏时拒绝服务。员工模式关闭旧单轮业务接口。原三组链上样本仍受 MERCHANT_DDC_READONLY 单独控制。
- 按本机 SDK 0.4.0 的 MerchantDemo 默认公开应用和 src/service/api/merchant.ts 的 queryMerchantInfo 调用固定开发网 GET /merchant/info。初始化首次读取并固定站点，仅适用于开发网演示。每次取数重查应用与站点，忽略 logo 等额外字段。没有获取商户 token。门店配置不接受用户指定 URL 或应用。
- 服务端文件只存随机高熵访问码的摘要、员工授权与演示绑定。删除对应员工配置可撤权。文件变化使原会话失效，请用新目录重新签发访问码并切换配置。访问码可重复使用，请保管好本机文件。登录生成 8 小时 HttpOnly、SameSite=Strict 会话，退出删除该会话记录。当前仅适合本机，HTTPS 环境需设置 MERCHANT_SECURE_COOKIE=1。不要把该服务直接暴露到公网。
- 浏览器在同一配置文件中共享登录。换人前退出。后端为每次登录分配独立范围，校验页面标识、员工、门店、对话和版本，写回前重查登录状态。历史为本机明文 SQLite，过期清理由后续访问触发，不保证物理擦除。只允许演示数据与公开资料。
- 生产部署还需独立身份系统、凭证轮换和登录限速、可信门店归属、审计和数据保留策略。高风险操作继续禁用。

## 回归

`python -m behave evaluations/dialog` 包含离线故障和隔离测试。构建后运行 `python scripts/check-staff.py`，临时占用 19651 与 19652，验证真实 Web 代理、两个临时员工和退出。CI 不调用外网商户接口，开发网资料匹配单独实测。
