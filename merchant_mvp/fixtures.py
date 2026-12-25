"""Offline ports; all values are labeled synthetic, no network I/O."""
from copy import deepcopy
from .core import EVENT, ZERO, Evidence, MembershipService, Network, Query

TX = "0x" + "aa" * 32
BLOCK_HASH = "0x" + "bb" * 32
CONTRACT = "0x" + "cc" * 20
OTHER_CONTRACT = "0x" + "dd" * 20
HOLDER_HASH = "0x" + "ee" * 32
TIME = "2026-12-11T08:00:00Z"
ABI_REF = "b12bf19d91cfbac5dc93c1a9801f1a9c468587d5:src/Membership.sol"
NETWORK = Network(31337, CONTRACT, ABI_REF, 3)
QUERY = Query(NETWORK.chain_id, TX)
SCENARIOS = (
    "behind", "unknown", "mismatch", "visible", "reverted", "pending", "not_found",
    "wrong_chain", "undecodable", "other_contract", "abi_unknown", "confirming",
    "explorer_unavailable", "index_fork", "rpc_unavailable", "unmatched_receipt",
    "burn", "not_canonical", "wrong_stream",
)


class FixturePorts:
    def __init__(self, scenario: str):
        if scenario not in SCENARIOS:
            raise ValueError("unknown fixture scenario")
        self.scenario = scenario

    def read(self, query: Query) -> Evidence:
        key = self.scenario
        row = {"lookup": "receipt", "receipt_status": 1, "canonical": True,
               "confirmations": 3, "block_number": 120, "block_hash": BLOCK_HASH,
               "abi_ref": ABI_REF,
               "logs": [{"contract": CONTRACT, "decode_status": "decoded",
                         "signature": EVENT, "from": ZERO, "to": HOLDER_HASH, "token_id": 7}]}
        if query.tx_hash != TX:
            row = {"lookup": "not_found"}
        elif key in ("pending", "not_found", "rpc_unavailable"):
            row = {"lookup": "unavailable" if key == "rpc_unavailable" else key}
        elif key == "reverted":
            row["receipt_status"] = 0
        elif key == "undecodable":
            row["logs"][0]["decode_status"] = "error"
        elif key == "other_contract":
            row["logs"][0]["contract"] = OTHER_CONTRACT
        elif key == "abi_unknown":
            row["abi_ref"] = "unsupported-version"
        elif key == "confirming":
            row["confirmations"] = 1
        elif key == "burn":
            row["logs"][0].update({"from": HOLDER_HASH, "to": ZERO})
        elif key == "not_canonical":
            row["canonical"] = False
        return Evidence("fixture.chain", "fixture://chain", TIME, query.chain_id,
                        "0x" + "ab" * 32 if key == "unmatched_receipt" else query.tx_hash, row)

    def snapshot(self, query: Query) -> Evidence:
        key = self.scenario
        row = {"lookup": "available", "stream": "membership_mint", "watermark": 118,
               "record": None}
        if key == "unknown":
            row["watermark"] = None
        elif key in ("mismatch", "visible", "index_fork"):
            row.update(watermark=125, receipt_block_hash=BLOCK_HASH)
            if key == "visible":
                row["record"] = {"block_number": 120, "block_hash": BLOCK_HASH,
                                 "contract": CONTRACT, "token_ids": [7]}
            elif key == "index_fork":
                row["receipt_block_hash"] = "0x" + "12" * 32
        elif key == "explorer_unavailable":
            row["lookup"] = "unavailable"
        elif key == "wrong_stream":
            row["stream"] = "token_transfers"
        return Evidence("fixture.explorer", "fixture://explorer", TIME,
                        query.chain_id, query.tx_hash, row)

    def documents(self, version: str) -> dict | None:
        by_version = {
            "fixture-v1": ["验证测试环境 chainId", "选择 Membership 合约", "以回执与索引水位核对"],
            "fixture-v2": ["核对 Membership ABI 版本", "验证合约地址", "授权后由商户提交"],
        }
        if version not in by_version:
            return None
        return {"source": f"fixture://sdk/{version}", "checklist": deepcopy(by_version[version])}


def service(scenario: str) -> MembershipService:
    ports = FixturePorts(scenario)
    # Simulate no supported network for this scenario. Preserve the caller's
    # chain ID, and stop before either port even when given the UI default.
    network = None if scenario == "wrong_chain" else NETWORK
    return MembershipService(network, ports, ports)


def fixture_query(scenario: str) -> Query:
    if scenario not in SCENARIOS:
        raise ValueError("unknown fixture scenario")
    return QUERY

