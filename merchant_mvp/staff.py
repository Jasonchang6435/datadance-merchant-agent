"""Local staff access. Only the server file grants a replay and optional public profile."""
import hashlib
import os
from pathlib import Path
import re
import secrets
import time

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .dialog_store import database
from .checkout import SCENES

COOKIE = "ddc_staff"
TTL = 8 * 3600
HEADERS = {"Cache-Control": "private, no-store"}


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Profile(Strict):
    app: str = Field(pattern=r"^app_[a-zA-Z0-9_-]{4,64}$")
    site: str = Field(pattern=r"^0x[0-9a-fA-F]{64}$")


class Shop(Strict):
    name: str = Field(min_length=1, max_length=32)
    replay: str
    profile: Profile | None = None


class Employee(Strict):
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    shops: list[str] = Field(min_length=1)


class Grants(Strict):
    shops: dict[str, Shop]
    staff: dict[str, Employee]

    @model_validator(mode="after")
    def valid(self):
        if not self.shops or not self.staff or self.shops.keys() - {"north", "south"}:
            raise ValueError("unknown shop")
        if any(s.replay not in SCENES for s in self.shops.values()):
            raise ValueError("unknown replay")
        if len({e.digest for e in self.staff.values()}) != len(self.staff):
            raise ValueError("duplicate credentials")
        for name, e in self.staff.items():
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", name) or set(e.shops) - self.shops.keys():
                raise ValueError("invalid grant")
        return self


def enabled():
    return "MERCHANT_STAFF_FILE" in os.environ


def load():
    try:
        raw = Path(os.environ["MERCHANT_STAFF_FILE"]).read_text()
        return Grants.model_validate_json(raw), digest(raw)
    except (KeyError, OSError, ValueError):
        raise HTTPException(503, "staff_configuration_unavailable") from None


def demo_only():
    if enabled():
        raise HTTPException(403, "use_scoped_dialog")


def sessions(db):
    db.execute("""CREATE TABLE IF NOT EXISTS staff_sessions(
        owner TEXT PRIMARY KEY, employee TEXT, config TEXT, expires INTEGER)""")
    now = int(time.time())
    db.execute("DELETE FROM dialogs WHERE owner IN (SELECT owner FROM staff_sessions WHERE expires<=?)", (now,))
    db.execute("DELETE FROM staff_sessions WHERE expires<=?", (now,))


def identity(db, owner):
    cfg, version = load()
    sessions(db)
    row = db.execute("SELECT employee, expires FROM staff_sessions WHERE owner=? AND config=?",
                     (owner, version)).fetchone()
    if not row:
        raise HTTPException(401, "login_required")
    name, expires = row
    allowed = {key: cfg.shops[key] for key in cfg.staff[name].shops}
    return name, allowed, expires


def token(request):
    value = request.cookies.get(COOKIE, "")
    return value if re.fullmatch("[a-f0-9]{64}", value) else ""


def view(value):
    return digest("tab:" + value)[:32]


def scope(request, shop):
    value = token(request)
    owner = digest("staff:" + value)
    with database() as db:
        _, allowed, _ = identity(db, owner)
    if request.headers.get("x-ddc-view") != view(value):
        raise HTTPException(401, "session_changed")
    if shop not in allowed:
        raise HTTPException(403, "shop_forbidden")
    return "staff:" + value, allowed[shop]


def revoke(db, owner):
    db.execute("DELETE FROM staff_sessions WHERE owner=?", (owner,))
    db.execute("DELETE FROM dialogs WHERE owner=?", (owner,))


async def endpoint(request: Request):
    # Direct requests must also reject cross-origin browser login.
    origin = request.headers.get("origin")
    if origin and origin != f"{request.url.scheme}://{request.headers.get('host')}":
        raise HTTPException(403)
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415)
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(400, "invalid_request") from None
    if not isinstance(body, dict) or body.get("op") not in ("status", "login", "logout"):
        raise HTTPException(400, "invalid_request")
    op = body["op"]
    if not enabled():
        if op != "status":
            raise HTTPException(403)
        return JSONResponse({"mode": "demo"}, headers=HEADERS)
    value = token(request)
    owner = digest("staff:" + value)
    with database() as db:
        sessions(db)
        if op == "logout":
            if value and request.headers.get("x-ddc-view") != view(value):
                raise HTTPException(401, "session_changed")
            revoke(db, owner)
            response = JSONResponse({"mode": "staff"}, headers=HEADERS)
            response.delete_cookie(COOKIE, httponly=True, samesite="strict")
            return response
        if op == "login":
            cfg, version = load()
            code = body.get("code")
            if not isinstance(code, str) or not re.fullmatch(r"ddc_[A-Za-z0-9_-]{43}", code):
                raise HTTPException(401, "invalid_code")
            employee = next((n for n, e in cfg.staff.items() if secrets.compare_digest(e.digest, digest(code))), None)
            if not employee:
                raise HTTPException(401, "invalid_code")
            revoke(db, owner)
            value = secrets.token_hex(32)
            owner = digest("staff:" + value)
            db.execute("INSERT INTO staff_sessions VALUES(?,?,?,?)", (owner, employee, version, int(time.time())+TTL))
        try:
            name, allowed, expires = identity(db, owner)
        except HTTPException as error:
            if error.status_code == 401 and op == "status":
                return JSONResponse({"mode": "staff"}, headers=HEADERS)
            raise
    response = JSONResponse({"mode":"staff", "employee":name, "expires":expires, "view":view(value),
                             "shops":{k:{"name":s.name, "profile":bool(s.profile), "replay":s.replay}
                                      for k,s in allowed.items()}}, headers=HEADERS)
    if op == "login":
        response.set_cookie(COOKIE, value, max_age=TTL, httponly=True, samesite="strict",
                            secure=os.environ.get("MERCHANT_SECURE_COOKIE") == "1")
    return response
