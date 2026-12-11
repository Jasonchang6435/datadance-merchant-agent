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
