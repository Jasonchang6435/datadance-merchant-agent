import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from merchant_mvp import dialog_store, planner, staff
from merchant_mvp.api import app
from scripts.init_staff import provision


class StaffTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "staff" / "staff.local.json"
        provision(self.path.parent)
        self.code = (self.path.parent / "login.txt").read_text().split()[1]
        self.enterContext(patch.dict(os.environ, MERCHANT_STAFF_FILE=str(self.path), MERCHANT_DIALOG_DIR=str(self.root),
                                     MERCHANT_LANGFUSE_ENABLED="0", MERCHANT_DIALOG_WRITER="0"))
        self.client = self.enterContext(TestClient(app))
        self.login(self.client)

    def login(self, client):
        r = client.post("/agent/session", json={"op":"login", "code":self.code})
        self.assertNotIn(self.code, r.text)
        client.headers["x-ddc-view"] = r.raise_for_status().json()["view"]

    def test_same_employee_different_browser(self):
        thread = json.loads(self.client.post("/agent/dialog", json={"op":"send","question":"订单"}).text.splitlines()[-1])
        with TestClient(app) as other:
            self.login(other)
            self.assertEqual(other.post("/agent/dialog", json={"op":"open","thread":thread["thread"]}).status_code,404)

    def test_late_result_after_logout_cannot_be_saved(self):
        token = self.client.cookies.get(staff.COOKIE)
        archive = dialog_store.Archive("staff:" + token, "north", guarded=True)
        doc = dialog_store.fresh({})
        archive.save(doc, {"question":"first"})
        self.client.post("/agent/session", json={"op":"logout"}).raise_for_status()
        with self.assertRaises(HTTPException) as caught:
            archive.save(doc, {"question":"late"})
        self.assertEqual(caught.exception.status_code, 401)
        with dialog_store.database() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM dialogs").fetchone()[0],0)

    def test_configuration_missing_or_invalid_never_becomes_demo(self):
        self.path.write_text("{}")
        for op in ("status","login"):
            self.assertEqual(self.client.post("/agent/session",json={"op":op}).status_code,503)
        self.path.unlink()
        self.assertEqual(self.client.post("/agent/dialog",json={"op":"list"}).status_code,503)

    def test_access_code_not_sent_to_model_or_archived(self):
        with patch.object(planner,"select_tool") as model:
            r = self.client.post("/agent/dialog",json={"op":"send","question":self.code})
            model.assert_not_called()
        self.assertIn("refuse",r.text)
        self.assertNotIn(self.code,r.text)
        self.assertNotIn(self.code,self.path.read_text())
        self.assertNotIn(self.code.encode(),(self.root/"dialogs.sqlite").read_bytes())

    def test_followup_goal_strict_and_no_model_supplied_identifiers(self):
        cfg = {"model":"test"}
        with patch.object(planner,"settings",return_value=cfg), patch.object(planner,"_generate") as infer:
            result = {"tool":"订单支付或券核销查询", "goal":"向顾客解释"}
            infer.return_value = {"message":{"content":json.dumps(result)}}
            self.assertEqual(planner.decide("写给客人看","checkout")["goal"],"customer")
            for invalid in [dict(result,shop="south"),dict(result,goal="支付")]:
                infer.return_value = {"message":{"content":json.dumps(invalid)}}
                self.assertEqual(planner.decide("解释","checkout")["decision"],"invalid_plan")

    def test_public_read_routes_disabled_in_staff_mode(self):
        for path in ("/cases/diagnose","/onboarding/checks","/agent/query"):
            self.assertEqual(self.client.post(path,json={}).status_code,403)
        for body in ({"op":"login","code":["bad"]},{"op":"unknown","code":self.code}):
            r = self.client.post("/agent/session",json=body)
            self.assertIn(r.status_code,(400,401))
            self.assertNotIn(self.code,r.text)
