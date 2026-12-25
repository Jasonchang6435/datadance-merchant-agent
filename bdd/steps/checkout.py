from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from behave import then, when

from bdd.client import ask


def lookup(ctx, scene):
    return ask(ctx, "checkout", chain_id=31337, order_id="local-checkout-1", scenario=scene)


@when("商户核对订单快照 {scene}")
def check_scene(ctx, scene):
    ctx.checkout = lookup(ctx, scene)


@then("订单状态为 {status} 且依据为 {reason}")
def check_result(ctx, status, reason):
    assert ctx.checkout["status"] == status, ctx.checkout
    assert ctx.checkout["reason"] == reason, ctx.checkout
    assert ctx.checkout["order_id"] == "local-checkout-1"


@then("不允许重新提交交易")
def no_resend(ctx):
    assert ctx.checkout["resend_allowed"] is False


@when("{count:d} 个请求同时核对已付款的订单")
def concurrent_checks(ctx, count):
    barrier = Barrier(count, timeout=10)

    def check(_):
        barrier.wait()
        return lookup(ctx, "paid")

    with ThreadPoolExecutor(max_workers=count) as pool:
        ctx.concurrent_checks = list(pool.map(check, range(count)))


@then("所有请求只返回同一笔成功支付且不重发")
def consistent(ctx):
    first = ctx.concurrent_checks[0]
    assert all(answer == first for answer in ctx.concurrent_checks)
    assert first["status"] == "paid_pending_redeem" and first["resend_allowed"] is False
    assert len(first["attempts"]) == 1
    payment = first["attempts"][0]
    assert payment["step"] == "pay" and payment["status"] == 1


@then("取回核销回执后首次查单和重复乱序查单的结果完全相同")
def replayed(ctx):
    done = lookup(ctx, "completed")
    assert done == lookup(ctx, "replayed")
    assert done["status"] == "completed" and len(done["attempts"]) == 2
    assert ctx.concurrent_checks[0]["attempts"][0] in done["attempts"]
