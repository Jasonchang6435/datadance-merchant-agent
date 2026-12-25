"""Replay chain receipts and simulate only the index and source availability."""
import json
from pathlib import Path

from eth_hash.auto import keccak
from merchant_mvp.core import Evidence, EVENT, MembershipService, Network

TOPIC = "0x" + keccak(EVENT.encode()).hex()
ABI = "Membership.json:sha256:71664fc14d0c34a6317e2c7b51bea4964c5f9f14d52b8e023c2f5bf6c549c305"
DEFAULT = Path(__file__).parent / "data/spring.json"


def decode(log):
    topics = log["topics"]
    row = {"contract": log["address"]}
    if len(topics) == 4 and topics[0] == TOPIC and log["data"] == "0x":
        row.update({"decode_status": "decoded", "signature": EVENT, "from": topics[1],
                    "to": topics[2], "token_id": int(topics[3], 16)})
    return row


class Campaign:
    def __init__(self, path=DEFAULT):
        self.data = json.loads(Path(path).read_text())
        if self.data["schema"] != 1 or self.data["chain"] != 31337:
            raise ValueError("Expected local campaign v1")
        self.txs = {t["hash"]: t for t in self.data["transactions"]}
        # Index expectation comes from the SDK order ledger, independently of the topics.
        self.members = {o["membershipHash"]: int(o["memberTokenId"])
                        for o in self.data["orders"] if "membershipHash" in o}
        self.order_mints = {
            o["membershipHash"]: (int(o["memberTokenId"]),
                                  "0x" + keccak(self.data["users"][o["buyer"]].encode()).hex())
            for o in self.data["orders"] if "membershipHash" in o
        }
        self.network = Network(31337, self.data["targets"]["membership"].lower(), ABI, 1)

    def service(self, scenario):
        ports = ReplayPorts(self, scenario)
        network = None if scenario == "wrong_chain" else self.network
        return MembershipService(network, ports, ports, order_mints=self.order_mints)


class ReplayPorts:
    def __init__(self, campaign, scenario):
        self.campaign = campaign
        self.scenario = scenario

    def evidence(self, q, source, row):
        return Evidence(f"{source}.{q.tx_hash}", source, self.campaign.data["observed"],
                        q.chain_id, q.tx_hash, row)

    def read(self, q):
        tx = self.campaign.txs.get(q.tx_hash)
        if self.scenario == "rpc_unavailable":
            row = {"lookup": "unavailable"}
        elif not tx:
            row = {"lookup": "not_found"}
        else:
            row = {"lookup": "receipt", "receipt_status": tx["status"], "abi_ref": ABI,
                   "block_number": tx["block"], "block_hash": tx["blockHash"],
                   "canonical": True, "confirmations": 1, "logs": list(map(decode, tx["logs"]))}
        return self.evidence(q, "anvil_replay", row)

    def snapshot(self, q):
        tx = self.campaign.txs[q.tx_hash]
        block = tx["block"]
        row = {"lookup": "available", "stream": "membership_mint", "watermark": block,
               "receipt_block_hash": tx["blockHash"], "record": None}
        if self.scenario == "explorer_unavailable":
            row = {"lookup": "unavailable"}
        elif self.scenario == "behind":
            row["watermark"] = block - 1
        elif self.scenario == "unknown":
            row["watermark"] = None
        elif self.scenario in ("visible", "conflict"):
            token = self.campaign.members[q.tx_hash]
            row["record"] = {"block_number": block, "block_hash": tx["blockHash"],
                             "contract": self.campaign.network.membership_contract,
                             "token_ids": [token + 1 if self.scenario == "conflict" else token]}
        elif self.scenario != "missing":
            raise ValueError(self.scenario)
        return self.evidence(q, "synthetic_index", row)
