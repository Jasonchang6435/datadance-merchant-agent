"""Pinned SDK artifact, disposable local EVM test and read-only receipt checks."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import time
from http.client import HTTPConnection

from eth_abi import encode
from eth_utils import keccak

SDK = "38cc6ac5ee841f02b1825021f93c8d4ea7ae8f53"
ARTIFACT = "71664fc14d0c34a6317e2c7b51bea4964c5f9f14d52b8e023c2f5bf6c549c305"
NAME, SYMBOL = "DataDance Agent Test Membership", "DATM"
HOLDER = keccak(text="datadance-merchant-agent:synthetic:member:1")
TRANSFER = "0x" + keccak(text="Transfer(bytes32,bytes32,uint256)").hex()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def calldata(signature, types=(), args=()):
    return "0x" + (keccak(text=signature)[:4] + encode(types, args)).hex()


def plan(root):
    raw = subprocess.check_output(["git", "-C", str(root), "show", SDK + ":src/abi/Membership.json"])
    require(hashlib.sha256(raw).hexdigest() == ARTIFACT, "artifact_changed")
    artifact = json.loads(raw)
    return {
        "creation": artifact["bytecode"]["object"] + encode(["string", "string"], [NAME, SYMBOL]).hex(),
        "runtime": artifact["deployedBytecode"]["object"],
        "mint": calldata("mint(uint256,bytes32)", ["uint256", "bytes32"], [1, HOLDER]),
        "owner": calldata("getOwner()"), "supply": calldata("totalSupply()"),
        "holder": calldata("ownerOf(uint256)", ["uint256"], [1]),
        "topics": [TRANSFER, "0x" + "00"*32, "0x" + HOLDER.hex(), "0x" + format(1, "064x")],
        "name": NAME, "symbol": SYMBOL,
    }


def local_test(spec):
    # No external RPC argument. The subprocess has no inherited signing or RPC configuration.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    node = subprocess.Popen(["anvil", "--host", "127.0.0.1", "--port", str(port),
                             "--chain-id", "31337", "--silent"], env={"PATH": os.environ["PATH"]},
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def rpc(method, params):
        require(node.poll() is None, "anvil_stopped")
        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("POST", "/", json.dumps(dict(id=1, jsonrpc="2.0", method=method, params=params)),
                         {"Content-Type": "application/json"})
            body = json.load(conn.getresponse())
        finally:
            conn.close()
        if "error" in body:
            raise RuntimeError(body["error"]["message"])
        return body["result"]

    def send(tx):
        tx["gas"] = rpc("eth_estimateGas", [tx])
        digest = rpc("eth_sendTransaction", [tx])
        for _ in range(100):
            receipt = rpc("eth_getTransactionReceipt", [digest])
            if receipt is not None:
                break
            time.sleep(.05)
        else:
            raise TimeoutError("receipt_pending")
        require(receipt["status"] == "0x1" and receipt["transactionHash"] == digest, "bad_receipt")
        return receipt

    try:
        for _ in range(100):
            try:
                require(rpc("eth_chainId", []) == "0x7a69", "wrong_local_chain")
                break
            except ConnectionRefusedError:
                time.sleep(.05)
        else:
            raise TimeoutError("anvil_startup")
        owner, other = rpc("eth_accounts", [])[:2]
        deploy = send({"from": owner, "data": spec["creation"]})
        address = deploy["contractAddress"]
        require(rpc("eth_getCode", [address, "latest"]) == spec["runtime"], "runtime_mismatch")

        def read(key):
            return rpc("eth_call", [{"to": address, "data": spec[key]}, "latest"])

        def expect_denied(actor, reason):
            try:
                rpc("eth_call", [{"from": actor, "to": address, "data": spec["mint"]}, "latest"])
            except RuntimeError as exc:
                require(reason in str(exc), "unexpected_revert")
                return
            raise ValueError("expected_revert")

        require(read("owner") == "0x" + "00"*12 + owner[2:], "owner_mismatch")
        require(int(read("supply"), 16) == 0, "initial_supply")
        expect_denied(other, "not the owner")
        mint = send({"from": owner, "to": address, "data": spec["mint"]})
        logs = [e for e in mint["logs"] if e["address"] == address and e["topics"] == spec["topics"]
                and e["data"] == "0x" and not e.get("removed")]
        require(len(logs) == 1 and read("holder") == spec["topics"][2], "missing_mint_evidence")
        require(int(read("supply"), 16) == 1, "final_supply")
        expect_denied(owner, "already exists")
        return dict(chain_id=31337, runtime_matches=True, owner_matches=True, supply=1,
                    holder_matches=True, transfer_events=len(logs), duplicate_reverted=True,
                    non_owner_reverted=True, deploy_gas=int(deploy["gasUsed"], 16),
                    mint_gas=int(mint["gasUsed"], 16), external_broadcast=False)
    finally:
        node.terminate()
        node.wait(timeout=5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("sdk", type=Path)
    print(json.dumps(local_test(plan(parser.parse_args().sdk)), indent=2))
