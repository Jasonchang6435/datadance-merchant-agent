"""Deterministic, read-only Membership reconciliation."""
from collections.abc import Mapping
from dataclasses import asdict, dataclass
import re
from typing import Literal, Protocol

HEX64 = re.compile(r"0x[0-9a-fA-F]{64}\Z")
EVENT = "Transfer(bytes32,bytes32,uint256)"
ZERO = "0x" + "0" * 64


@dataclass(frozen=True)
class Query:
    chain_id: int
    tx_hash: str

    def __post_init__(self):
        if type(self.chain_id) is not int or self.chain_id <= 0:
            raise ValueError("chain_id must be a positive integer")
        if not isinstance(self.tx_hash, str) or HEX64.fullmatch(self.tx_hash) is None:
            raise ValueError("tx_hash must be 0x plus 64 hex characters")
        object.__setattr__(self, "tx_hash", self.tx_hash.lower())


@dataclass(frozen=True)
class Evidence:
    id: str
    source: str
    observed_at: str
    chain_id: int
    tx_hash: str
    detail: dict


@dataclass(frozen=True)
class Diagnosis:
    chain_status: str
    membership_status: str
    explorer_status: str
    reason: str
    evidence: tuple[Evidence, ...]
    mode: Literal["fixture"] = "fixture"
    recipient_status: Literal["not_checked", "unverified", "matched", "mismatch"] = "not_checked"

    def to_dict(self) -> dict:
        return asdict(self)


class ChainReadPort(Protocol):
    def read(self, query: Query) -> Evidence: ...


class ExplorerIndexPort(Protocol):
    def snapshot(self, query: Query) -> Evidence: ...


class OnboardingPort(Protocol):
    def documents(self, version: str) -> dict | None: ...


@dataclass(frozen=True)
class Network:
    chain_id: int
    membership_contract: str
    abi_ref: str
    min_confirmations: int


class MembershipService:
    def __init__(self, network: Network | None, chain: ChainReadPort, explorer: ExplorerIndexPort,
                 *, order_mints: Mapping[str, tuple[int, str]] | None = None):
        # Trusted order ledger keyed by transaction. Never infer the intended
        # customer from a receipt, an index row, or a model-provided argument.
        self.order_mints = order_mints if order_mints is not None else {}
        self.network = network
        self.chain = chain
        self.explorer = explorer

    @staticmethod
    def _matches(e: Evidence, q: Query) -> bool:
        return e.chain_id == q.chain_id and e.tx_hash == q.tx_hash

    def diagnose(self, q: Query) -> Diagnosis:
        evidence = []
        recipient = "not_checked"

        def finish(chain, member, index, reason):
            return Diagnosis(chain, member, index, reason, tuple(evidence), recipient_status=recipient)

        if self.network is None or q.chain_id != self.network.chain_id:
            return finish("wrong_chain", "not_checked", "not_checked", "unsupported_chain")
        c = self.chain.read(q)
        evidence.append(c)
        if not self._matches(c, q):
            return finish("unknown", "not_checked", "not_checked", "unmatched_chain_evidence")
        row = c.detail
        lookup = row.get("lookup")
        if lookup != "receipt":
            reasons = {"pending": "transaction_exists_no_receipt",
                       "not_found": "not_found_at_this_source",
                       "unavailable": "chain_source_unavailable"}
            if not isinstance(lookup, str) or lookup not in reasons:
                return finish("unknown", "not_checked", "not_checked", "invalid_chain_lookup")
            return finish(lookup, "not_checked", "not_checked", reasons[lookup])
        if type(row.get("receipt_status")) is not int or row["receipt_status"] not in (0, 1):
            return finish("unknown", "not_checked", "not_checked", "invalid_receipt_status")
        if row["receipt_status"] == 0:
            return finish("reverted", "not_checked", "not_checked", "receipt_execution_failed")
        block = row.get("block_number")
        block_hash = row.get("block_hash")
        confirmations = row.get("confirmations")
        if (type(block) is not int or block < 0 or not isinstance(block_hash, str)
                or HEX64.fullmatch(block_hash) is None or type(confirmations) is not int
                or confirmations < 0 or row.get("canonical") is not True):
            return finish("unknown", "not_checked", "not_checked", "unverified_receipt_block")
        if confirmations < self.network.min_confirmations:
            return finish("confirming", "not_checked", "not_checked", "confirmations_below_threshold")
        logs = row.get("logs")
        if row.get("abi_ref") != self.network.abi_ref or not isinstance(logs, list):
            return finish("confirmed", "unknown", "not_checked", "abi_or_logs_unavailable")
        matched = []
        undecoded = False
        for log in logs:
            if not isinstance(log, dict) or not isinstance(log.get("contract"), str):
                undecoded = True
                continue
            if log["contract"].lower() != self.network.membership_contract:
                continue
            if log.get("decode_status") != "decoded":
                undecoded = True
                continue
            if log.get("signature") != EVENT:
                continue
            origin, holder, token = log.get("from"), log.get("to"), log.get("token_id")
            if (not isinstance(origin, str) or not HEX64.fullmatch(origin)
                    or not isinstance(holder, str) or not HEX64.fullmatch(holder)
                    or type(token) is not int or not 0 < token < 2**256):
                undecoded = True
                continue
            if origin.lower() == ZERO and holder.lower() != ZERO:
                matched.append((token, holder.lower()))
        if not matched:
            if undecoded:
                return finish("confirmed", "unknown", "not_checked", "target_log_not_decodable")
            return finish("confirmed", "not_observed", "not_checked", "no_matching_membership_mint")
        tokens = sorted({token for token, _ in matched})
        expected = self.order_mints.get(q.tx_hash)
        recipient = "unverified"
        if expected is not None:
            # This order identifies one mint. An extra/undecodable event or a
            # different token does not establish a different recipient.
            if undecoded or len(matched) != 1 or expected[0] != matched[0][0]:
                return finish("confirmed", "unknown", "not_checked", "membership_order_ambiguous")
            recipient = "matched" if matched[0][1] == expected[1].lower() else "mismatch"
        evidence.append(Evidence(
            "rule.membership-mint", "membership_rule", c.observed_at, q.chain_id, q.tx_hash,
            {"abi_ref": self.network.abi_ref, "block_number": block, "block_hash": block_hash,
             "contract": self.network.membership_contract, "token_ids": tokens,
             "recipient_status": recipient, "basis": c.id}))
        if recipient == "mismatch":
            return finish("confirmed", "recipient_mismatch", "not_checked", "membership_recipient_mismatch")
        x = self.explorer.snapshot(q)
        evidence.append(x)
        if not self._matches(x, q) or x.detail.get("lookup") != "available":
            return finish("confirmed", "mint_observed", "unknown", "explorer_evidence_unavailable")
        xrow = x.detail
        record = xrow.get("record")
        if record is not None and xrow.get("stream") != "membership_mint":
            return finish("confirmed", "mint_observed", "unknown", "unverified_membership_stream")
        if isinstance(record, dict):
            if (record.get("block_number") == block and record.get("block_hash") == block_hash
                    and record.get("contract") == self.network.membership_contract
                    and isinstance(record.get("token_ids"), list)
                    and all(type(token) is int for token in record["token_ids"])
                    and sorted(record["token_ids"]) == tokens):
                return finish("confirmed", "mint_observed", "visible", "explorer_record_matches")
            return finish("confirmed", "mint_observed", "mismatch", "explorer_record_conflicts")
        if record is not None:
            return finish("confirmed", "mint_observed", "unknown", "invalid_explorer_record")
        watermark = xrow.get("watermark")
        if type(watermark) is not int or watermark < 0 or xrow.get("stream") != "membership_mint":
            return finish("confirmed", "mint_observed", "unknown", "comparable_watermark_missing")
        if watermark < block:
            return finish("confirmed", "mint_observed", "behind", "membership_watermark_below_event_block")
        if xrow.get("receipt_block_hash") != block_hash:
            return finish("confirmed", "mint_observed", "unknown", "canonical_block_match_unverified")
        return finish("confirmed", "mint_observed", "mismatch", "indexed_block_but_record_missing")


def onboarding(version: str, port: OnboardingPort) -> dict:
    doc = port.documents(version)
    if doc is None:
        return {"mode": "fixture", "status": "unknown_version", "checklist": [], "source": None}
    return {"mode": "fixture", "status": "checklist_available", "version": version,
            "source": doc["source"], "checklist": doc["checklist"]}

