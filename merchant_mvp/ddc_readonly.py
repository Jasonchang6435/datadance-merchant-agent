"""Opt-in, read-only reconciliation of fixed DDCTEST deployment and event samples."""
import argparse
from http.client import HTTPException
import json
import re
from collections import Counter
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from scripts.membership.log_identity import LogConflict, LogIdentity

RPC = "https://dev-exp-alpha.datadance.co/eth/rpc"
EXPLORE = "https://dev-exp-alpha.datadance.co/api/v1"
CHAIN_ID = "0xaddc"
GENESIS = "0x957f16f5e222ab4696ffc9b97b8bcfae9cb59a3f8caa53eef194435e931c391f"
TX = "0x02afea99cc010a7904738cd2b01b614da4ce9343f627093d6345f7db6dd63f76"
EVENT_TX = "0x788bcde72c65a3a1bad1108d06bc6e2969f44346d6ab0996dea252bfe97921fe"
TOKEN = "0x3add3895c8929579e16445e6037e73bf22c4268f"
MAX_BODY = 1024 * 1024
MAX_PAGES = 8


class Unavailable(ValueError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def post(url, payload, *, timeout=25):
    req = Request(url, data=json.dumps(payload).encode(), method="POST",
                  headers={"User-Agent": "DataDance-Merchant-Agent/0.2.0 (P10 read-only reconciliation; Python-urllib)",
                           "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with build_opener(NoRedirect()).open(req, timeout=timeout) as resp:
            body = resp.read(MAX_BODY + 1)
        data = json.loads(body) if len(body) <= MAX_BODY else None
        if not isinstance(data, dict):
            raise Unavailable("invalid_response")
        return data
    except HTTPError as exc:
        raise Unavailable(f"http_{exc.code}") from None
    except (OSError, HTTPException, ValueError, RecursionError):
        raise Unavailable("invalid_or_unreachable_response") from None


def rpc_call(method, params, send):
    if method not in ("eth_chainId", "eth_getBlockByNumber", "eth_getTransactionReceipt"):
        raise Unavailable("rpc_method_not_allowed")
    body = send(RPC, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    if body.get("jsonrpc") != "2.0" or type(body.get("id")) is not int or body["id"] != 1 or "error" in body or "result" not in body:
        raise Unavailable("invalid_rpc_envelope")
    return body["result"]


def explore_call(path, payload, send):
    body = send(EXPLORE + path, payload)
    code = body.get("code")
    if code in (401, "401", 403, "403"):
        raise Unavailable("explore_auth_required")
    if type(code) is not int or code != 0 or "data" not in body:
        raise Unavailable("unrecognized_explore_envelope")
    return body["data"]


def normal_hex(value, size=None):
    if not isinstance(value, str) or re.fullmatch(r"0x(?:[0-9a-fA-F]{2})*", value) is None:
        raise Unavailable("invalid_hex_field")
    if size is not None and len(value) != 2 + size * 2:
        raise Unavailable("invalid_hex_field_width")
    return value.lower()


def number(value, rpc=False):
    if rpc:
        if not isinstance(value, str) or not re.fullmatch(r"0x(?:0|[1-9a-f][0-9a-f]{0,15})", value):
            raise Unavailable("invalid_rpc_quantity")
        return int(value, 16)
    if type(value) is int and 0 <= value < 2**64:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,20}", value) and int(value) < 2**64:
        return int(value)
    raise Unavailable("invalid_explore_number")


def token_logs(rows, indexed, identity):
    if not isinstance(rows, list):
        raise Unavailable("invalid_log_list")
    selected = Counter()
    for row in rows:
        if not isinstance(row, dict):
            raise Unavailable("invalid_log_row")
        log = row.get("c_logs") if indexed else row
        if not isinstance(log, dict):
            raise Unavailable("invalid_log_entry")
        if normal_hex(log.get("address"), 20) != TOKEN:
            continue
        identity.check(row, log)
        topics = log.get("topics")
        if not isinstance(topics, list) or len(topics) > 4 or log.get("removed", False) is not False:
            raise Unavailable("invalid_log_topics_or_removed")
        selected[(tuple(normal_hex(t, 32) for t in topics), normal_hex(log.get("data")))] += 1
    return selected


def explore_logs(send, identity):
    tx = identity.tx
    all_rows = []
    total = None
    for page in range(MAX_PAGES):
        body = explore_call("/logs/in/transaction/" + tx, {"page": page}, send)
        if not isinstance(body, dict) or not isinstance(body.get("Rows"), list):
            raise Unavailable("invalid_explore_log_page")
        rows = body["Rows"]
        count = number(body.get("Total"))
        size = number(body.get("PageSize"))
        if number(body.get("Page")) != page or not 0 < size <= 200 or len(rows) > size:
            raise Unavailable("invalid_explore_pagination")
        if total is not None and total != count:
            raise Unavailable("unstable_explore_pagination")
        total = count
        if len(rows) != min(size, max(0, total - len(all_rows))):
            raise Unavailable("incomplete_explore_pagination")
        all_rows.extend(rows)
        if len(all_rows) == total:
            return token_logs(all_rows, True, identity)
    raise Unavailable("explore_log_page_limit")


def reconcile(send=post, *, sample="deployment"):
    tx = {"deployment": TX, "event": EVENT_TX}[sample]
    result = {"mode": "ddc_testnet_readonly", "transaction_hash": tx, "broadcast": False,
              "sample": sample, "finality": "not_checked"}
    stage = "rpc"
    try:
        block0 = None
        if rpc_call("eth_chainId", [], send) == CHAIN_ID:
            block0 = rpc_call("eth_getBlockByNumber", ["0x0", False], send)
        if (not isinstance(block0, dict) or block0.get("number") != "0x0"
                or normal_hex(block0.get("hash"), 32) != GENESIS):
            return dict(result, outcome="network_identity_unverified")
        receipt = rpc_call("eth_getTransactionReceipt", [tx], send)
        if receipt is None:
            return dict(result, outcome="rpc_receipt_not_found")
        if not isinstance(receipt, dict) or normal_hex(receipt.get("transactionHash"), 32) != tx:
            raise Unavailable("unexpected_rpc_receipt")
        status = number(receipt.get("status"), rpc=True)
        if status == 0:
            return dict(result, outcome="receipt_execution_failed")
        if status != 1:
            raise Unavailable("invalid_receipt_status")
        target = "contractAddress" if sample == "deployment" else "to"
        if normal_hex(receipt.get(target), 20) != TOKEN:
            return dict(result, outcome="deployment_address_mismatch" if sample == "deployment"
                        else "event_target_mismatch")
        block = number(receipt.get("blockNumber"), rpc=True)
        result.update(block_height=block, rpc_block_hash=normal_hex(receipt.get("blockHash"), 32))
        identity = LogIdentity(tx, result["rpc_block_hash"], block)
        expected = token_logs(receipt.get("logs"), False, identity)
        stage = "explore"
        detail = explore_call("/transaction/of/hash/" + tx, {}, send)
        if detail is None:
            return dict(result, outcome="explore_not_found_index_state_unknown")
        if not isinstance(detail, dict):
            raise Unavailable("unexpected_explore_detail")
        if (normal_hex(detail.get("c_tx_hash"), 32) != tx
                or number(detail.get("c_block")) != block or number(detail.get("c_status")) != 1):
            return dict(result, outcome="observations_differ_cause_unknown")
        actual = explore_logs(send, identity)
        result.update(rpc_token_logs=sum(expected.values()), explore_token_logs=sum(actual.values()))
        if sample == "deployment" and not expected and not actual:
            return dict(result, outcome="deployment_consistent_no_logs")
        if not expected or expected != actual:
            missing = not expected or not actual
            return dict(result, outcome="log_evidence_incomplete_or_different_index_state_unknown",
                        reason="token_logs_missing" if missing else "token_logs_differ")
        return dict(result, outcome="matched", token_log_count=sum(expected.values()))
    except LogConflict as exc:
        return dict(result, outcome="log_identity_conflict", reason=str(exc), source=stage, stage=stage)
    except Unavailable as exc:
        return dict(result, outcome=f"{stage}_unavailable", reason=str(exc))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", choices=["deployment", "event"], default="deployment")
    result = reconcile(sample=parser.parse_args().sample)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["outcome"] == "matched" else 2)
