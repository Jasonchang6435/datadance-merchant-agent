"""Public fields of DDC Market SDK queryMerchantInfo. No token or signing."""
from datetime import datetime, timezone
import re
import httpx

from . import telemetry

URL = "https://dev-mkt-engine.datadance.co/api/v1/merchant/info"
FAILURES = {
    "not_found": "开发网没有查到这家商户的资料，请核对绑定。",
    "denied": "开发网拒绝了资料查询，请检查商户授权。",
    "unavailable": "商户资料服务暂时不可用，无法判断商户是否存在。",
    "mismatch": "返回资料与本店绑定不一致，已停止展示，请管理员核对。",
    "invalid": "商户服务返回的资料不完整，暂时无法核验。",
}


def lookup(binding):
    try:
        r = httpx.get(URL, params={"appId": binding.app}, timeout=8, follow_redirects=False, trust_env=False)
        if r.status_code != 200:
            code = r.status_code
        else:
            data = r.json()
            if not isinstance(data, dict) or type(data.get("code")) is not int:
                return "invalid", None
            code = data["code"]
            if code == 0:
                row = data.get("data")
                if not isinstance(row, dict):
                    return "invalid", None
                if row.get("appId") != binding.app or row.get("siteId") != binding.site:
                    return "mismatch", None
                name = row.get("name")
                if not isinstance(name, str) or not re.fullmatch(r"[\w .·()（）-]{1,80}", name) or not name.strip():
                    return "invalid", None
                return "matched", name.strip()
        return {404:"not_found", 401:"denied", 403:"denied"}.get(code, "unavailable"), None
    except httpx.HTTPError:
        return "unavailable", None
    except (ValueError, RecursionError):
        return "invalid", None


def report(binding, follow):
    with telemetry.observation("merchant.profile", "tool") as span:
        status, name = lookup(binding)
        span["output"] = {"status": status}
    result = {"source":"DDC-Dev GET /merchant/info", "status":status,
              "observed_at": datetime.now(timezone.utc).isoformat()}
    answer = FAILURES.get(status)
    if status == "matched":
        result.update(name=name, app_suffix=binding.app[-5:], site_suffix=binding.site[-6:])
        answer = f"开发网登记的商户是「{name}」。应用和站点都与当前门店的绑定一致。"
        if follow == "basis":
            answer += f"我重新查了商户资料，核对了应用尾号 {binding.app[-5:]} 和站点尾号 {binding.site[-6:]}。"
        if follow in ("brief", "customer_brief"):
            answer = f"开发网登记为「{name}」，不含付款信息。"
        elif follow == "customer":
            answer = f"可以这样说：“这里查到的开发网商户名称是「{name}」。付款结果还需要单独核对原订单。”"
        else:
            answer += "这份资料不包含订单或付款记录。"
    return {"mode":"ddc_profile", "decision":"profile", "planner":"server_binding", "tool_calls":1,
            "trace":[{"tool":"profile", "status":"ok" if name else status}], "result":result,
            "answer":answer, "error":None if name else status}
