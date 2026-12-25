"""Build evidence from reviewed, committed public source ranges only."""
import argparse
import json
from pathlib import Path
import subprocess

REV = "38cc6ac5ee841f02b1825021f93c8d4ea7ae8f53"
MEMBER = "src/membership/MembershipManager.ts"
BASE = "src/base/BaseManager.ts"
CONFIG = "src/service/api/ddc.ts"
SNIPPETS = [
    ("sdk-config", CONFIG, 7, 73, "网络 配置 工厂地址 商户合约地址 rpc_url /ddc/config getDDCConfig"),
    ("sdk-init", MEMBER, 338, 365, "初始化 MembershipManager.init JsonRpcProvider getDDCConfig"),
    ("sdk-deploy", MEMBER, 410, 425, "部署 会员合约 工厂 deployContract deployMembership 已弃用"),
    ("sdk-factory", BASE, 294, 326, "工厂 部署合约 deployContract 回执 解析地址"),
    ("sdk-mint", MEMBER, 503, 531, "会员 发放 铸造 mintMembership 参数 bytes32 addressHash 非零"),
    ("sdk-receipt", MEMBER, 535, 556, "mintMembership 交易回执 确认 Transfer 交易哈希 等待"),
    ("sdk-event", MEMBER, 146, 190, "Transfer 事件 校验 零地址 from tokenId 接收者"),
    ("sdk-destroy", MEMBER, 607, 632, "销毁 注销 destroyMembership 会员 回执"),
    ("sdk-supply", MEMBER, 695, 703, "查询 会员总量 供应量 getTotalSupply"),
    ("sdk-snapshot", MEMBER, 431, 456, "创建 快照 createSnapshot SnapshotCreated"),
    ("sdk-check", MEMBER, 788, 811, "查询 快照 成员 判断 isMemberInSnapshot"),
]


def extract(root):
    def read(path):
        return subprocess.check_output(["git", "-C", str(root), "show", f"{REV}:{path}"]).decode()
    version = json.loads(read("package.json"))["version"]
    if version != "0.4.0":
        raise ValueError("unexpected_sdk_version")
    rows = []
    for uid, path, start, end, tags in SNIPPETS:
        lines = read(path).splitlines()
        if end > len(lines):
            raise ValueError("range_out_of_bounds")
        rows.append(dict(id=uid, version=version, tags=tags,
                         source=f"https://github.com/DataDanceChain/DDC-Market-SDK/blob/{REV}/{path}#L{start}-L{end}",
                         text="\n".join(lines[start-1:end])))
    return json.dumps(rows, indent=2, ensure_ascii=False) + "\n", read("LICENSE")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("sdk", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for name, value in zip(("sdk_0.4.0.json", "DDC-Market-SDK.LICENSE"), extract(args.sdk)):
        path = Path("data") / name
        if args.check:
            if path.read_text() != value:
                raise SystemExit(f"source drift: {name}")
        else:
            path.write_text(value)
