"""Single-node production boundary. No request payload, token or query string in telemetry."""
import asyncio
from collections import Counter
from contextlib import asynccontextmanager, suppress
import json
import logging
import secrets
import sqlite3
import time
from threading import Lock

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from . import runtime, staff

log = logging.getLogger("merchant.audit")
_lock = Lock()
_counts = Counter()
_routes = {"/agent/session":"session", "/agent/dialog":"dialog", "/agent/fixtures":"fixtures"}


def count(name, outcome):
    with _lock:
        _counts[name, outcome] += 1


def record(action, outcome, shop=None, user=None):
    user = user or runtime.principal.get()
    if not user:
        return
    log.info(json.dumps({"event":"merchant.audit", "at":int(time.time()), "action":action,
                         "result":outcome, "shop":shop, "actor":runtime.actor_id(user)}))


def limit(db, user, bucket, maximum):
    # Call in its own short transaction. Rejected downstream work still counts.
    now = int(time.time()) // 60
    db.execute("CREATE TABLE IF NOT EXISTS quota(actor TEXT, bucket TEXT, minute INTEGER, n INTEGER, PRIMARY KEY(actor,bucket))")
    db.execute("DELETE FROM quota WHERE minute != ?", (now,))
    key = runtime.actor_id(user), bucket
    db.execute("INSERT INTO quota VALUES(?,?,?,1) ON CONFLICT(actor,bucket) DO UPDATE SET n=n+1", (*key,now))
    return db.execute("SELECT n FROM quota WHERE actor=? AND bucket=?", key).fetchone()[0] <= maximum


def admit(user, bucket, maximum):
    with staff.database() as db:
        ok = limit(db, user, bucket, maximum)
    if not ok:
        count("limit",bucket)
        raise HTTPException(429, "rate_limited",headers={"Retry-After":str(60-int(time.time())%60)})


def preflight():
    cfg = runtime.settings()
    _, version = staff.load()
    with staff.database() as db:
        staff.sessions(db)
        staff.invalidate(db, version)
        # Refuse startup if an in-use key was removed or replaced.
        rows = db.execute("""SELECT owner,shop,id,revision,title,document FROM dialogs
                           GROUP BY substr(document,1,instr(document,'.')-1)""")
        for owner, shop, thread, rev, title, document in rows:
            scope = owner,shop,thread,rev
            runtime.decode(title, (*scope,"title"))
            runtime.decode(document, (*scope,"document"))


async def housekeeping():
    while True:
        await asyncio.sleep(60)
        try:
            await asyncio.to_thread(preflight)
            count("maintenance","ok")
        except Exception:
            count("maintenance","failed")
            log.error("merchant.maintenance.failed")


@asynccontextmanager
async def lifespan(app):
    if not runtime.production():
        yield
        return
    try:
        await asyncio.to_thread(preflight)
    except Exception:
        raise RuntimeError("Production configuration or storage unavailable") from None
    job = asyncio.create_task(housekeeping())
    try:
        yield
    finally:
        job.cancel()
        with suppress(asyncio.CancelledError):
            await job


def stats():
    with _lock:
        data = list(_counts.items())
    rows = ["# TYPE merchant_events_total counter"]
    for (name,outcome),n in sorted(data):
        rows.append(f'merchant_events_total{{event="{name}",outcome="{outcome}"}} {n}')
    return PlainTextResponse("\n".join(rows)+"\n",headers=staff.HEADERS)


async def guard(request: Request, call_next):
    if not runtime.production():
        return await call_next(request)
    path = request.url.path
    route = _routes.get(path, "other")
    if path == "/health" and request.method == "GET":
        return JSONResponse({"status":"ok","mode":"production","orders":"replay"},headers=staff.HEADERS)
    if path == "/ready" and request.method == "GET":
        try:
            await asyncio.to_thread(preflight)
        except Exception:
            return JSONResponse({"ready":False}, status_code=503)
        return JSONResponse({"ready":True,"orders":"replay"},headers=staff.HEADERS)
    user = None
    token = None
    started = time.monotonic()
    try:
        cfg = runtime.settings()
        auth = request.headers.get("authorization","")
        if path == "/metrics" and request.method == "GET":
            if not secrets.compare_digest(auth.encode(), ("Bearer "+cfg.metrics_token).encode()):
                raise HTTPException(401)
            return stats()
        if route == "other":
            raise HTTPException(404)
        if request.headers.get("origin", cfg.origin) != cfg.origin:
            raise HTTPException(403)
        user = runtime.authenticate(auth,cfg)
        token = runtime.principal.set(user)
        await asyncio.to_thread(admit, user, "request", cfg.requests_per_minute)
        await asyncio.to_thread(staff.validate_principal, user)
        response = await call_next(request)
    except HTTPException as error:
        response = JSONResponse({"detail":"request_denied"},status_code=error.status_code,headers=error.headers)
    except (OSError, sqlite3.Error):
        response = JSONResponse({"detail":"storage_unavailable"},status_code=503)
    except Exception as error:
        log.error("merchant.request.failed route=%s category=%s", route,type(error).__name__)
        # No framework traceback containing request values or secret configuration.
        response = JSONResponse({"detail":"request_failed"}, status_code=500)
    finally:
        if token is not None:
            runtime.principal.reset(token)
    status = str(response.status_code)
    count(route,status)
    if time.monotonic()-started > 1:
        count("slow_headers",route)
    if response.status_code >= 400:
        if user:
            record(route,status,user=user)
        else:
            log.warning("merchant.access.denied route=%s status=%s", route,status)
    response.headers.update(staff.HEADERS)
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
