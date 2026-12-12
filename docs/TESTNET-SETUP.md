# 测试网切换与多钱包验证

工作台默认离线，不能通过环境变量变成写链服务。独立工具只在显式执行 `preflight` 时访问 EVM 测试网，且只能调用四个只读方法。它检查 chainId、创世块哈希、原生币余额与合约字节码是否存在。它不验证合约业务逻辑、ABI、授权角色、交易费用或 Explorer 水位，不签名、不广播。

## 1. 离线模拟三个钱包

```bash
docker compose run --rm --build testnet simulate-wallets
# 或安装 requirements.lock 后：
python -m merchant_mvp.testnet simulate-wallets
```

operator、approver、recipient 都从进程内临时随机密钥生成。只输出地址和签名校验结果，不保存密钥，不调用 RPC。第二次运行会产生另一组钱包。应用审批、钱包签名和链上提交是三个独立步骤；这项自检不等于部署了合约。

## 2. 用本地 .env 切换配置并只读检查

```bash
umask 077
cp .env.example .env
```

在本地编辑 `.env`：`MERCHANT_WEB_PORT` 是工作台端口，`MERCHANT_TESTNET_RPC` 是测试网 HTTPS RPC，`MERCHANT_TESTNET_KEY_FILE` 可以填仓库外的密钥文件绝对路径，不能填私钥本身。实际 `.env` 被 Git 和 Docker 构建忽略；请只提交 `.env.example`。CLI 不执行 `.env` 内容，不展开内部变量；已设置的进程变量优先。Docker 只将 RPC 变量传给工具容器，不传私钥文件路径。

复制 `config/testnet.example.json` 为被 Git 忽略的 `config/testnet.local.json`。用官方或由项目团队核实的测试网资料填入 chainId、创世块哈希、Membership 合约及既有测试 Token 合约，以及三个不同的公开地址。将 HTTPS RPC 存入本地环境变量 `MERCHANT_TESTNET_RPC`；带访问凭证的 RPC URL 不应出现在仓库、聊天或截图里。示例参数故意不可执行，不假设 DDC 测试网的任何端点或合约地址。

```bash
python -m merchant_mvp.testnet preflight --env-file .env --config config/testnet.local.json
# 或只挂配置、不挂钱包密钥：
docker compose --env-file .env run --rm --build \
  -v "$PWD/config/testnet.local.json:/input/testnet.json:ro" \
  testnet preflight --config /input/testnet.json
```

非 root 容器需要读取公开配置；若本地文件只能由你读取，请用上面的宿主机命令。RPC URL 只传给临时工具容器，不传给工作台。余额以 wei 计，脚本比较你设置的最低余额，不预估 Gas，不证明余额足够。测试网原生币才是 Gas；只有 ERC-20 余额不等于有 Gas。

## 3. 本地验证一个已有测试钱包

推荐优先用钱包软件控制签名。仅需要确认私钥与已知测试地址对应时，在你自己的电脑上把**专用测试钱包**私钥保存到仓库之外的普通文件，用 `chmod 600` 限制权限。不要用持有主网资产的钱包，不要把私钥发来，不要写入 .env、Docker 镜像或 GitHub Secrets。

```bash
python -m merchant_mvp.testnet check-local-key \
  --env-file .env \
  --expected-address 0x你的公开测试钱包地址
```

也可以用 `--key-file` 显式指定文件路径。该命令不联网，也不签名，只在本机比较推导地址，且拒绝符号链接、非本人文件和其他用户可读文件。后续若需要发送一笔真实测试交易，仍应先核对官方链和部署地址、固定 ABI 与交易参数，并由你在钱包里单独确认。

## 4. P10 · DDCTEST 双样本只读对账

默认不连接链。手工运行以下命令才访问已确认的 DDC-Dev 入口
https://dev-exp-alpha.datadance.co/eth/rpc 和同域 Explore /api/v1。
客户端使用项目名称标识自身，禁止重定向，单次连接读取超时 25 秒。
不需要账户、Gas、令牌或 .env。先匹配 chain ID 44508 / 0xaddc 与创世块。

```bash
python -m merchant_mvp.ddc_readonly --sample deployment
python -m merchant_mvp.ddc_readonly --sample event
# 可选 Docker
docker compose run --rm --build --entrypoint python testnet -m merchant_mvp.ddc_readonly --sample event
```

部署样本（默认）核对 contractAddress；事件样本核对 to。两者均检查哈希、成功状态、
区块高度、DDCTEST 日志地址、topics、data 及重复次数。部署样本两侧均无目标日志时
输出 deployment_consistent_no_logs，保留退出码 2。只有非空日志相符才输出 matched 并退出 0。
哈希匹配且回执状态为 0x0 时立即报告执行失败。有效地址不同单列。
目标日志缺失与内容差异使用 token_logs_missing 和 token_logs_differ 区分。
不借用首页高度判断索引进度，不检查最终性，不自动重发。

2026-12-12 获准环境复测：部署区块 19272084，双方目标日志各 0 条；
事件区块 19272211，双方目标日志各 1 条并匹配。离线用例仍使用合成响应。
