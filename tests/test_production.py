import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from evaluations.production.support import generate, issue, setup, ORIGIN
from merchant_mvp import dialog_store, operations, runtime, staff
from merchant_mvp.api import app


class Production(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = generate()

    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(tmp)
        self.security = self.root/"security.json"
        self.directory = self.root/"staff.json"
        self.cfg,self.directory_data = setup(self.root,self.key)
        self.enterContext(patch.dict(os.environ, MERCHANT_RUNTIME="production", MERCHANT_DIALOG_DIR=tmp,
                                     MERCHANT_SECURITY_FILE=str(self.security),MERCHANT_STAFF_FILE=str(self.directory),
                                     MERCHANT_LANGFUSE_ENABLED="0",MERCHANT_DIALOG_WRITER="0"))
        self.bearer = "Bearer " + issue(self.key)

    def login(self):
        client = self.enterContext(TestClient(app,base_url=ORIGIN))
        client.headers["authorization"] = self.bearer
        result = client.post("/agent/session",json={"op":"oidc"}).raise_for_status()
        client.headers["x-ddc-view"] = result.json()["view"]
        return client

    def test_production_entry_rejects_incomplete_config(self):
        del os.environ["MERCHANT_RUNTIME"]
        with self.assertRaises(RuntimeError):
            runtime.validate_runtime()
        os.environ["MERCHANT_RUNTIME"]="prodution"
        with self.assertRaises(HTTPException):
            runtime.validate_runtime()
        os.environ["MERCHANT_RUNTIME"]="production"
        self.directory.write_text("{}")
        with self.assertRaisesRegex(RuntimeError,"Production configuration"):
            with TestClient(app):
                self.fail("must not serve traffic")

    def test_local_grants_do_not_enable_production(self):
        self.directory_data["staff"]["clerk"] = dict(shops=["north"],digest="e"*64)
        self.directory.write_text(json.dumps(self.directory_data))
        with self.assertRaises(HTTPException):
            operations.preflight()

    def test_grant_rollback_does_not_resurrect_sessions(self):
        client = self.login()
        raw = self.directory.read_text()
        del self.directory_data["staff"]["clerk"]
        self.directory.write_text(json.dumps(self.directory_data))
        self.assertEqual(client.get("/agent/fixtures").status_code,403)
        self.directory.write_text(raw)
        self.assertEqual(client.get("/agent/fixtures").status_code,401)

    def test_identity_expired_during_inference_cannot_commit(self):
        client = self.login()
        token = client.cookies.get(staff.cookie_name())
        archive = dialog_store.Archive("staff:"+token,"north",guarded=True)
        user = runtime.authenticate(self.bearer,runtime.settings())
        scope = runtime.principal.set(user)
        try:
            with patch("merchant_mvp.staff.time.time",return_value=user.expires):
                with self.assertRaises(HTTPException):
                    archive.save(dialog_store.fresh({}),{"question":"late"})
        finally:
            runtime.principal.reset(scope)
        self.assertEqual(client.post("/agent/dialog",json={"op":"list"}).json(),[])

    def test_request_quota_survives_multiple_sessions(self):
        self.cfg["requests_per_minute"]=5
        self.security.write_text(json.dumps(self.cfg))
        with patch("merchant_mvp.operations.time.time",return_value=1900000000):
            for _ in range(5):
                operations.admit(runtime.authenticate(self.bearer,runtime.settings()),"request",5)
            with self.assertRaises(HTTPException) as denied:
                operations.admit(runtime.authenticate(self.bearer,runtime.settings()),"request",5)
        self.assertEqual(denied.exception.status_code,429)

    def test_encryption_binds_revision_owner_shop_and_thread(self):
        row=("owner","north","thread",3,"document")
        value=runtime.encode("a private conversation",row)
        self.assertEqual(runtime.decode(value,row),"a private conversation")
        for i in range(len(row)):
            binding=(*row[:i],"changed",*row[i+1:])
            with self.assertRaises(HTTPException):
                runtime.decode(value,binding)

    def test_audit_and_metrics_do_not_include_user_input(self):
        with self.assertLogs("merchant.audit",level="INFO") as captured:
            client = self.login()
            r=client.post("/agent/dialog",json={"op":"send","question":"订单"})
            self.assertIn('"type": "done"',r.text)
            metrics=client.get("/metrics",headers={"authorization":"Bearer "+self.cfg["metrics_token"]}).text
        for raw in ("person-1","订单",self.bearer,client.cookies.get(staff.cookie_name())):
            self.assertNotIn(raw,metrics+"".join(captured.output))
        self.assertIn('event="turn",outcome="done"',metrics)
        self.assertIn('"action": "login"',"".join(captured.output))

    def test_key_changed_during_inference_stops_commit(self):
        client = self.login()
        query = dict(op="send", question="订单")
        first = client.post("/agent/dialog", json=query)
        self.assertIn('"type": "done"', first.text)
        original = self.security.read_bytes()

        from merchant_mvp.api import respond

        def change_key(*args):
            result = respond(*args)
            self.cfg["keys"]["k1"] = os.urandom(32).hex()
            self.security.write_text(json.dumps(self.cfg))
            return result

        with patch("merchant_mvp.api.respond", side_effect=change_key):
            late = client.post("/agent/dialog", json=query)
        self.security.write_bytes(original)
        self.assertEqual(json.loads(late.text.splitlines()[-1])["type"], "error")
        self.assertNotIn('"type": "delta"', late.text)
        self.assertEqual(len(client.post("/agent/dialog", json={"op":"list"}).json()), 1)
