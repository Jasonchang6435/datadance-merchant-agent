import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

from psycopg import connect
from psycopg.errors import InsufficientPrivilege

from merchant_mvp.ledger import Ledger, Principal, digest_of

BASE = {"chain_id":31337,"recipient":"0x"+"11"*20}
MEMBERSHIP = dict(BASE, contract="0x"+"cc"*20, kind="membership", benefit="tier_gold")
TOKEN = dict(BASE, contract="0x"+"dd"*20, kind="token", units=120)

class LedgerUnitTests(unittest.TestCase):
    def test_digest_is_stable_and_tenant_bound(self):
        a,b=uuid4(),uuid4()
        self.assertEqual(digest_of(a,TOKEN),digest_of(a,dict(reversed(list(TOKEN.items())))))
        self.assertNotEqual(digest_of(a,TOKEN),digest_of(b,TOKEN))
        self.assertNotEqual(digest_of(a,TOKEN),digest_of(a,dict(TOKEN,units=121)))

    def test_contract_network_and_domain_inputs_are_checked_before_db(self):
        ledger=Ledger("not-a-dsn")
        p=Principal(uuid4(),uuid4())
        with patch("merchant_mvp.ledger.connect") as mock:
            for body in (dict(TOKEN,units=True),dict(TOKEN,units=0),dict(TOKEN,chain_id=1),
                         dict(TOKEN,contract=MEMBERSHIP["contract"]),dict(TOKEN,recipient="<no>"),
                         dict(TOKEN,private_key="x"),dict(MEMBERSHIP,kind="issue_token")):
                with self.subTest(body=body),self.assertRaises(ValueError):
                    ledger.create(p,uuid4(),body)
            mock.assert_not_called()

@unittest.skipUnless(os.environ.get("MERCHANT_TEST_OWNER_DSN") and os.environ.get("MERCHANT_TEST_APP_DSN"),
                     "Requires a fresh disposable PostgreSQL instance")
class LedgerDatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with connect(os.environ["MERCHANT_TEST_OWNER_DSN"]) as db:
            db.execute("CREATE ROLE merchant_runtime LOGIN PASSWORD 'fixture-runtime' NOSUPERUSER NOBYPASSRLS NOINHERIT")
            db.execute(Path("migrations/003_approval_ledger.sql").read_text())
            cls.a,cls.b=uuid4(),uuid4()
            cls.op,cls.ap,cls.au,cls.viewer,cls.bop = (
                Principal(t,uuid4()) for t in [cls.a,cls.a,cls.a,cls.a,cls.b])
            for p,role in ((cls.op,"operator"),(cls.ap,"approver"),(cls.au,"auditor"),
                           (cls.viewer,"viewer"),(cls.bop,"operator")):
                db.execute("INSERT INTO merchant.memberships VALUES (%s,%s,%s)", (p.tenant,p.actor,role))
        cls.ledger=Ledger(os.environ["MERCHANT_TEST_APP_DSN"])

    def test_membership_approval_and_simulation(self):
        row=self.ledger.create(self.op,uuid4(),MEMBERSHIP)
        eid,d=row["id"],row["digest"]
        with self.assertRaisesRegex(ValueError,"not_approved"):
            self.ledger.simulate(self.op,eid,d)
        with self.assertRaises(PermissionError):
            self.ledger.decide(self.op,eid,d,approve=True)
        with self.assertRaisesRegex(ValueError,"digest_mismatch"):
            self.ledger.decide(self.ap,eid,"0"*64,approve=True)
        approved=self.ledger.decide(self.ap,eid,d,approve=True)
        self.assertEqual(approved["decided_by"],self.ap.actor)
        receipt=self.ledger.simulate(self.op,eid,d)["receipt"]
        self.assertFalse(receipt["broadcast"])
        self.assertEqual(self.ledger.simulate(self.op,eid,d)["receipt"],receipt)
        audit=self.ledger.audit(self.au,eid)
        self.assertEqual([x["action"] for x in audit],["created","approved","simulated"])
        out = os.getenv("MERCHANT_TEST_LIFECYCLE_ARTIFACT")
        if out:
            Path(out).write_text(json.dumps({"mode":"fixture","receipt":receipt,"audit":[x["action"] for x in audit]},indent=2))

    def test_token_idempotency_and_rejection(self):
        key=uuid4()
        a=self.ledger.create(self.op,key,TOKEN)
        b=self.ledger.create(self.op,key,TOKEN)
        self.assertEqual(a["id"],b["id"])
        with self.assertRaisesRegex(ValueError,"idempotency_conflict"):
            self.ledger.create(self.op,key,dict(TOKEN,units=130))
        self.ledger.decide(self.ap,a["id"],a["digest"],approve=False)
        with self.assertRaisesRegex(ValueError,"not_pending"):
            self.ledger.decide(self.ap,a["id"],a["digest"],approve=True)
        with self.assertRaisesRegex(ValueError,"not_approved"):
            self.ledger.simulate(self.op,a["id"],a["digest"])

    def test_cross_tenant_denied_in_app_and_database(self):
        row=self.ledger.create(self.op,uuid4(),MEMBERSHIP)
        with self.assertRaises(LookupError):
            self.ledger.get(self.bop,row["id"])
        with self.assertRaises(PermissionError):
            self.ledger.create(self.viewer,uuid4(),MEMBERSHIP)
        with connect(os.environ["MERCHANT_TEST_APP_DSN"]) as db:
            db.execute("SELECT set_config('merchant.tenant',%s,true)",(str(self.b),))
            self.assertIsNone(db.execute("SELECT id FROM merchant.intents WHERE id=%s",(row["id"],)).fetchone())
        with connect(os.environ["MERCHANT_TEST_APP_DSN"]) as db:
            self.assertIsNone(db.execute("SELECT id FROM merchant.intents WHERE id=%s",(row["id"],)).fetchone())

    def test_even_new_approver_role_cannot_approve_own_draft(self):
        same=Principal(self.a,uuid4())
        with connect(os.environ["MERCHANT_TEST_OWNER_DSN"]) as db:
            db.execute("INSERT INTO merchant.memberships VALUES (%s,%s,'operator')",(same.tenant,same.actor))
        row=self.ledger.create(same,uuid4(),MEMBERSHIP)
        with connect(os.environ["MERCHANT_TEST_OWNER_DSN"]) as db:
            db.execute("UPDATE merchant.memberships SET role='approver' WHERE tenant=%s AND actor=%s",(same.tenant,same.actor))
        with self.assertRaisesRegex(PermissionError,"self_approval"):
            self.ledger.decide(same,row["id"],row["digest"],approve=True)

    def test_runtime_cannot_edit_payload_or_audit(self):
        row=self.ledger.create(self.op,uuid4(),TOKEN)
        for statement in ("UPDATE merchant.intents SET payload='{}' WHERE id=%s",
                          "DELETE FROM merchant.audit WHERE intent=%s"):
            with self.assertRaises(InsufficientPrivilege):
                with connect(os.environ["MERCHANT_TEST_APP_DSN"]) as db:
                    db.execute("SELECT set_config('merchant.tenant',%s,true)",(str(self.a),))
                    db.execute(statement,(row["id"],))

    def test_token_simulation_and_concurrent_approvals(self):
        from concurrent.futures import ThreadPoolExecutor
        intent=self.ledger.create(self.op,uuid4(),TOKEN)
        def decide():
            try:
                return self.ledger.decide(self.ap,intent["id"],intent["digest"],approve=True)["state"]
            except ValueError as exc:
                return str(exc)
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(lambda _: decide(), range(2)))
        self.assertCountEqual(outcomes,["approved","not_pending"])
        simulated=self.ledger.simulate(self.op,intent["id"],intent["digest"])
        self.assertEqual(simulated["payload"]["units"],120)
        self.assertFalse(simulated["receipt"]["broadcast"])
