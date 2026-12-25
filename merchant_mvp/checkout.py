"""Read-only reconstruction of one synthetic checkout from a trusted order and journal."""
import json
from pathlib import Path
import re

from .core import HEX64, ZERO

FIXTURE = Path(__file__).resolve().parents[1] / "data/checkout.json"
ERC20_TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
DESTROYED = "0xa5c22335f168b718fdcc08b3849a0a68bdd936ac5af8e61aad32d285bdecfd72"
NFT_TRANSFER = "0xbc7a322f72742a0c810e1f76615f57ed3a5bbfcbd956d3d451b3158968faace9"
SCENES = {
    "payment_timeout": "支付后中断，回执未取回",
    "payment_failed": "支付交易失败",
    "paid": "付款成功，核销前中断",
    "redeem_timeout": "已提交核销，回执未取回",
    "redeem_failed": "核销交易失败",
    "completed": "两笔回执已确认",
    "duplicate": "核销成功后再次核销失败",
    "replayed": "重复且乱序的回执通知",
    "conflict": "核销事件与订单不一致",
}


def word(number):
    return f"0x{number:064x}"


def expected_logs(order):
    """Bind both legs to the exact order. The simulator emits no unrelated logs."""
    amount, token = int(order["amount"]), int(order["token"])
    for key in ("buyer", "merchant", "currency", "coupon"):
        if not re.fullmatch(r"0x[0-9a-f]{40}", order[key]) or not int(order[key], 16):
            raise ValueError("invalid_address")
    holder = order["holder"]
    if (not 0 < amount < 2**256 or not 0 < token < 2**256
            or not HEX64.fullmatch(holder) or holder == ZERO or order["buyer"] == order["merchant"]):
        raise ValueError("invalid_checkout")
    return {
        "pay": [{"address": order["currency"], "data": word(amount),
                 "topics": [ERC20_TRANSFER, word(int(order["buyer"], 16)), word(int(order["merchant"], 16))]}],
        "redeem": [{"address": order["coupon"], "data": "0x", "topics": [DESTROYED, word(token), holder]},
                   {"address": order["coupon"], "data": "0x", "topics": [NFT_TRANSFER, holder, ZERO, word(token)]}],
    }


def verified_attempts(order, journal):
    expected = expected_logs(order)
    by_hash = {}
    for attempt in journal:
        step, tx = attempt["step"], attempt["hash"]
        if (attempt["orderId"] != order["id"] or step not in expected
                or not HEX64.fullmatch(tx) or tx == ZERO or tx != tx.lower()):
            raise ValueError("unbound_attempt")
        previous = by_hash.get(tx)
        if previous and previous["step"] != step:
            raise ValueError("shared_transaction")
        receipt = attempt["receipt"]
        if receipt is None:  # a late pending notification must not replace a mined receipt
            by_hash.setdefault(tx, attempt)
            continue
        if previous and previous["receipt"] is not None and previous["receipt"] != receipt:
            raise ValueError("conflicting_receipts")
        sender, target = (("buyer", "currency") if step == "pay" else ("merchant", "coupon"))
        if (type(receipt["chain"]) is not int or receipt["chain"] != 31337 or receipt["hash"] != tx
                or receipt["sender"] != order[sender] or receipt["target"] != order[target]
                or type(receipt["block"]) is not int or receipt["block"] <= 0
                or not HEX64.fullmatch(receipt["blockHash"]) or receipt["blockHash"] == ZERO
                or type(receipt["status"]) is not int or receipt["status"] not in (0, 1)
                or receipt["logs"] != (expected[step] if receipt["status"] else [])):
            raise ValueError("receipt_mismatch")
        by_hash[tx] = attempt

    # Display the canonical sequence, independent of notification order. Pending comes last.
    def sequence(attempt):
        receipt = attempt["receipt"]
        return (receipt is None, receipt["block"] if receipt else 0, attempt["hash"])

    return sorted(by_hash.values(), key=sequence)


def reconcile(order, journal):
    """No wallet access. Only a new receipt can advance a pending order."""
    evidence = []

    def report(status, reason, action):
        return {"status": status, "reason": reason, "next_step": action, "order_id": order["id"],
                "chain_id": order["chain"], "resend_allowed": False, "attempts": evidence}

    def conflict():
        return report("review_required", "inconsistent_evidence", "暂停处理，人工核对订单与链上原始回执。")

    if type(order["chain"]) is not int or order["chain"] != 31337:
        return conflict()
    try:
        attempts = verified_attempts(order, journal)
    except (KeyError, TypeError, ValueError):
        return conflict()
    paid, redeemed = [], []
    pending = set()
    for a in attempts:
        r = a["receipt"]
        step = a["step"]
        evidence.append({"step": step, "tx_hash": a["hash"], "block": r["block"] if r else None,
                         "status": r["status"] if r else None})
        if r is None:
            pending.add(step)
        elif r["status"] == 1:
            (paid if step == "pay" else redeemed).append(r["block"])
    burns = [a for a in attempts if a["step"] == "redeem"]
    if len(paid) > 1 or len(redeemed) > 1 or (burns and not paid):
        return conflict()
    if not attempts:
        return report("review_required", "journal_missing", "先找回原始交易记录，不能断定未付款。")
    if "pay" in pending:
        if paid:
            return conflict()
        return report("payment_pending", "payment_unverified", "查询原支付哈希，等待回执。")
    if not paid:
        return report("payment_failed", "payment_reverted", "付款交易失败，人工核对原订单。")
    if any(a["receipt"] and a["receipt"]["block"] <= paid[0] for a in burns):
        return conflict()
    if redeemed:
        if pending:
            return conflict()
        duplicate = any(a["receipt"]["block"] > redeemed[0] for a in burns)
        return report("completed", "duplicate_reverted" if duplicate else "redemption_verified",
                      "已付款并核销，保留首次成功记录。")
    if "redeem" in pending:
        return report("redeem_pending", "redemption_unverified", "付款已确认，只查询原核销哈希。")
    if burns:
        return report("paid_pending_redeem", "redemption_reverted", "已付款，核销失败。人工核对券状态及失败原因。")
    return report("paid_pending_redeem", "redemption_missing", "已付款，先查核销记录和券状态。")


def inspect_checkout(chain_id, order_id, scenario):
    """Only server-controlled, local fixture snapshots can be selected via the API."""
    data = json.loads(FIXTURE.read_text())
    order, attempts = data["order"], data["attempts"]
    if chain_id != order["chain"] or order_id != order["id"] or scenario not in SCENES:
        raise ValueError("unknown_checkout")
    pay, burn = attempts["pay"], attempts["redeem"]
    if scenario == "conflict":
        burn["receipt"]["logs"][0]["topics"][1] = ZERO
    journal = {
        "payment_timeout": [dict(pay, receipt=None)],
        "payment_failed": [attempts["payFailed"]],
        "paid": [pay],
        "redeem_timeout": [pay, dict(burn, receipt=None)],
        "redeem_failed": [pay, attempts["redeemFailed"]],
        "completed": [pay, burn],
        "duplicate": [pay, burn, attempts["duplicate"]],
        "replayed": [burn, pay, burn, dict(pay, receipt=None), pay],
        "conflict": [pay, burn],
    }
    return reconcile(order, journal[scenario])
