"""Owner + selected demo workspace + thread are always queried together."""
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import secrets
import sqlite3
import time

from fastapi import HTTPException
from . import runtime

LIFETIME = 7 * 86400
COOKIE = "ddc_dialog"


@contextmanager
def database():
    folder = Path(os.getenv("MERCHANT_DIALOG_DIR", ".merchant-state"))
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = folder / ("protected.sqlite" if runtime.production() else "dialogs.sqlite")
    file.touch(mode=0o600, exist_ok=True)
    with closing(sqlite3.connect(file, timeout=5)) as db, db:
        db.execute("PRAGMA secure_delete=ON")
        db.execute("""CREATE TABLE IF NOT EXISTS dialogs(
            owner TEXT, shop TEXT, id TEXT, revision INTEGER, updated INTEGER, title TEXT,
            document TEXT, PRIMARY KEY(owner,shop,id))""")
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM dialogs WHERE updated < ?", (int(time.time()) - LIFETIME,))
        yield db


class Archive:
    def __init__(self, cookie, shop, guarded=False):
        self.guarded = guarded
        self.scope = (hashlib.sha256(cookie.encode()).hexdigest(), shop)

    @contextmanager
    def transaction(self):
        with database() as db:
            if self.guarded:
                from .staff import identity
                _, allowed, _ = identity(db, self.scope[0])
                if self.scope[1] not in allowed:
                    raise HTTPException(403, "shop_forbidden")
            yield db

    def check_writable(self):
        if runtime.production():
            with self.transaction() as db:
                runtime.check_history_keys(db, runtime.settings())

    def index(self):
        with self.transaction() as db:
            rows = db.execute("""SELECT id,title,revision,updated FROM dialogs
                WHERE owner=? AND shop=? ORDER BY updated DESC,rowid DESC""", self.scope)
            return [dict(thread=t, title=runtime.decode(s, (*self.scope,t,v,"title")), revision=v, updated=u)
                    for t, s, v, u in rows]

    def read(self, thread, revision=None, delete=False):
        key = (*self.scope, thread)
        with self.transaction() as db:
            row = db.execute("SELECT revision,document FROM dialogs WHERE owner=? AND shop=? AND id=?", key).fetchone()
            if not row:
                raise HTTPException(404, "unknown_dialog")
            if revision is not None and revision != row[0]:
                raise HTTPException(409, "stale_dialog")
            if delete:
                db.execute("DELETE FROM dialogs WHERE owner=? AND shop=? AND id=?", key)
                return {"deleted": True}
            return json.loads(runtime.decode(row[1], (*key,row[0],"document")))

    def save(self, doc, turn):
        # No database lock is held during inference. A concurrently deleted or
        # advanced thread must never be recreated by a late result.
        old = doc["revision"]
        doc["revision"] += 1
        doc["turns"].append(turn)
        key = (*self.scope, doc["thread"])
        document = json.dumps(doc, ensure_ascii=False)
        with self.transaction() as db:
            cfg = None
            if runtime.production():
                cfg = runtime.settings()
                runtime.check_history_keys(db, cfg)
            values = (old + 1, int(time.time()),
                      runtime.encode(doc["turns"][0]["question"][:32], (*key,old+1,"title"), cfg),
                      runtime.encode(document, (*key,old+1,"document"), cfg))
            if old:
                changed = db.execute("""UPDATE dialogs SET revision=?,updated=?,title=?,document=?
                    WHERE owner=? AND shop=? AND id=? AND revision=?""", (*values, *key, old))
                return changed.rowcount == 1
            count, = db.execute("SELECT count(*) FROM dialogs WHERE owner=? AND shop=?", self.scope).fetchone()
            if count >= 50:
                return False
            db.execute("INSERT INTO dialogs VALUES(?,?,?,?,?,?,?)", (*key, *values))
            return True


def fresh(options):
    return dict(thread=secrets.token_hex(16), session=secrets.token_hex(16),
                revision=0, options=options, turns=[], memory={})
