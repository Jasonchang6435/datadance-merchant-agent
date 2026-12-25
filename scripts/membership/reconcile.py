"""Read-only DDC-Dev and Explore verification of a fixed Membership operation pair."""
from collections import Counter
from http.client import HTTPException
import hashlib
import json
import re
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPRedirectHandler, Request

if __package__:
    from .log_identity import LogConflict, LogIdentity
else:  # The standalone wallet verifier is launched from scripts/membership.
    from log_identity import LogConflict, LogIdentity


RPC = "https://dev-exp-alpha.datadance.co/eth/rpc"
EXPLORE = "https://dev-exp-alpha.datadance.co/api/v1"
GENESIS = "0x957f16f5e222ab4696ffc9b97b8bcfae9cb59a3f8caa53eef194435e931c391f"
LIMIT = 1024 * 1024


class VerificationError(ValueError):
    pass


def require(ok, reason):
    if not ok:
        raise VerificationError(reason)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def post(url, body, *, timeout=25):
    request = Request(url, data=json.dumps(body).encode(), headers={
        "User-Agent": "DataDance-Merchant-Agent/0.2.0 (Membership read-only; Python-urllib)",
        "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with build_opener(NoRedirect()).open(request, timeout=timeout) as response:
            raw = response.read(LIMIT + 1)
        data = json.loads(raw) if len(raw) <= LIMIT else None
    except HTTPError as exc:
        raise VerificationError(f"http_{exc.code}") from None
    except (HTTPException, OSError, ValueError, RecursionError):
        raise VerificationError("unreadable_response") from None
    require(isinstance(data, dict), "invalid_envelope")
    return data


def field(value, width=None):
    require(isinstance(value, str) and re.fullmatch("0x(?:[a-fA-F0-9]{2})*", value)
            and (width is None or len(value) == width*2+2), "invalid_hex")
    return value.lower()


def matches(value, spec, key):
    value = field(value)
    if key in spec:
        return value == spec[key]
    return hashlib.sha256(bytes.fromhex(value[2:])).hexdigest() == spec[key + "_sha256"]


def hashes(pair):
    require(isinstance(pair, dict) and pair.keys() == {"deploy", "mint"}, "invalid_pair")
    deploy, mint = (field(pair[key], 32) for key in ("deploy", "mint"))
    require(deploy != mint, "same_transaction")
    return deploy, mint


def quantity(s):
    require(isinstance(s, str) and re.fullmatch("0x(0|[1-9a-f][a-f0-9]{0,15})", s), "invalid_quantity")
    return int(s, 16)


def logs(items, address, identity, indexed=False):
    require(isinstance(items, list), "invalid_logs")
    result = Counter()
    for item in items:
        require(isinstance(item, dict), "invalid_row")
        log = item.get("c_logs") if indexed else item
        require(isinstance(log, dict), "invalid_log")
        if field(log.get("address"), 20) != address:
            continue
        identity.check(item, log)
        topics = log.get("topics")
        require(log.get("removed", False) is False and isinstance(topics, list)
                and len(topics) <= 4, "invalid_topics")
        result[(tuple(field(t, 32) for t in topics), field(log.get("data")))] += 1
    return result


def reconcile(pair, spec, send=post):
    stage = "network"
    report = {"broadcast": False, "finality": "not_checked"}

    def rpc(method, *params):
        require(method in {"eth_chainId", "eth_getBlockByNumber", "eth_getTransactionReceipt",
                            "eth_getTransactionByHash", "eth_getCode", "eth_call"}, "method_denied")
        reply = send(RPC, {"jsonrpc": "2.0", "method": method, "params": list(params), "id": 1})
        require(reply.get("jsonrpc") == "2.0" and type(reply.get("id")) is int and reply["id"] == 1
                and "error" not in reply and "result" in reply, "rpc_unavailable")
        return reply["result"]

    def explore(path, payload):
        reply = send(EXPLORE + path, payload)
        require(type(reply.get("code")) is int and reply["code"] == 0 and "data" in reply,
                "explore_unavailable")
        return reply["data"]

    try:
        deployment, mint = hashes(pair)
        require(rpc("eth_chainId") == "0xaddc", "wrong_chain")
        genesis = rpc("eth_getBlockByNumber", "0x0", False)
        require(isinstance(genesis, dict) and genesis.get("number") == "0x0"
                and field(genesis.get("hash"), 32) == GENESIS, "wrong_genesis")
        records = []
        for name, digest, data in (("deploy", deployment, "creation"), ("mint", mint, "mint")):
            stage = name + "_receipt"
            r = rpc("eth_getTransactionReceipt", digest)
            require(r is not None, "receipt_not_found")
            require(isinstance(r, dict) and field(r.get("transactionHash"), 32) == digest, "wrong_receipt")
            require(r.get("status") in ("0x0", "0x1"), "invalid_status")
            require(r["status"] == "0x1", "execution_failed")
            height = quantity(r.get("blockNumber"))
            block_hash = field(r.get("blockHash"), 32)
            block = rpc("eth_getBlockByNumber", r["blockNumber"], False)
            require(isinstance(block, dict) and block.get("number") == r["blockNumber"]
                    and field(block.get("hash"), 32) == block_hash, "block_unverified")
            tx = rpc("eth_getTransactionByHash", digest)
            require(isinstance(tx, dict) and field(tx.get("hash"), 32) == digest
                    and field(tx.get("blockHash"), 32) == block_hash and matches(tx.get("input"), spec, data)
                    and tx.get("value") == "0x0", "unexpected_transaction")
            if name == "deploy":
                address = field(r.get("contractAddress"), 20)
                owner = field(tx.get("from"), 20)
                require("to" in tx and tx["to"] is None, "not_deployment")
            else:
                require(field(tx.get("to"), 20) == address and field(tx.get("from"), 20) == owner
                        and height >= records[0][1].height, "wrong_target_or_caller")
            identity = LogIdentity(digest, block_hash, height)
            events = logs(r.get("logs"), address, identity)
            if name == "mint":
                require(events == Counter({(tuple(spec["topics"]), "0x"): 1}), "unexpected_transfer")
            records.append((name, identity, events))
            report[name + "_block"] = height
        stage = "contract"
        require(matches(rpc("eth_getCode", address, "latest"), spec, "runtime"), "wrong_runtime")
        for selector, expected in (("owner", "0x"+"00"*12+owner[2:]), ("supply", spec["topics"][3]),
                                   ("holder", spec["topics"][2])):
            result = rpc("eth_call", {"to": address, "data": spec[selector]}, "latest")
            require(field(result, 32) == expected, "wrong_" + selector)
        report["rpc_verified"] = True
        for name, identity, events in records:
            digest, height = identity.tx, identity.height
            stage = name + "_explore"
            detail = explore("/transaction/of/hash/" + digest, {})
            require(detail is not None, "index_state_unknown")
            require(isinstance(detail, dict) and field(detail.get("c_tx_hash"), 32) == digest
                    and str(detail.get("c_status")) == "1" and str(detail.get("c_block")) == str(height),
                    "detail_mismatch")
            page = explore("/logs/in/transaction/" + digest, {"page": 0})
            require(isinstance(page, dict) and isinstance(page.get("Rows"), list)
                    and all(type(page.get(k)) is int for k in ("Total", "Page", "PageSize"))
                    and page["Page"] == 0 and 0 < page["PageSize"] <= 200
                    and len(page["Rows"]) == page["Total"] <= page["PageSize"], "incomplete_page")
            actual = logs(page["Rows"], address, identity, indexed=True)
            require(actual == events, "logs_differ" if actual else "target_logs_missing")
            report[name + "_logs"] = sum(actual.values())
        return dict(report, outcome="matched")
    except LogConflict as exc:
        return dict(report, outcome="log_identity_conflict", stage=stage, reason=str(exc),
                    source="explore" if stage.endswith("_explore") else "rpc")
    except VerificationError as exc:
        return dict(report, outcome="not_verified", stage=stage, reason=str(exc))
