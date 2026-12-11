"""P03 application boundary; input principals must come from a verified session.

No HTTP routes accept arbitrary tenant/actor identifiers. This phase uses CI-provisioned
principals and FakeWallet only. Runtime DB users cannot modify the payload or digest.
"""
import hashlib
import json
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from psycopg import connect
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

ADDRESS = r"^0x[0-9a-f]{40}$"

class OperationBase(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    chain_id: Literal[31337]
    recipient: str = Field(pattern=ADDRESS)
    contract: str = Field(pattern=ADDRESS)

class MembershipGrant(OperationBase):
    kind: Literal["membership"]
    benefit: str = Field(min_length=1,max_length=64,pattern=r"^[a-z][a-z0-9_-]*$")

class TokenDistribution(OperationBase):
    kind: Literal["token"]
    units: int = Field(gt=0, le=10**15)

Operation = Annotated[MembershipGrant | TokenDistribution, Field(discriminator="kind")]
OPERATION = TypeAdapter(Operation)
APPROVED_CONTRACTS = {"membership": "0x" + "cc"*20, "token": "0x" + "dd"*20}

@dataclass(frozen=True)
class Principal:
    tenant: UUID
    actor: UUID

def digest_of(tenant: UUID, payload: dict) -> str:
    canonical = json.dumps({"v":1,"tenant":str(tenant),"operation":payload},
                           sort_keys=True, separators=(",",":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode()).hexdigest()

class Ledger:
    def __init__(self, dsn: str):
        self._dsn = dsn

    @contextmanager
    def _scope(self, principal: Principal, allowed: set[str]):
        with connect(self._dsn, row_factory=dict_row, connect_timeout=4) as conn:
            conn.execute("SELECT set_config('merchant.tenant',%s,true), set_config('merchant.actor',%s,true)",
                         (str(principal.tenant),str(principal.actor)))
            conn.execute("SET LOCAL statement_timeout = '4s'")
            row = conn.execute("SELECT role FROM merchant.memberships WHERE tenant=%s AND actor=%s",
                               (principal.tenant,principal.actor)).fetchone()
            if not row or row["role"] not in allowed:
                raise PermissionError("role_not_allowed")
            yield conn

    @staticmethod
    def _read(conn, principal: Principal, intent_id: UUID, lock=False):
        sql = "SELECT * FROM merchant.intents WHERE tenant=%s AND id=%s" + (" FOR UPDATE" if lock else "")
        row = conn.execute(sql,(principal.tenant,intent_id)).fetchone()
        if row is None:
            raise LookupError("not_found")
        return row

    @staticmethod
    def _audit(conn, principal: Principal, row: dict, action: str):
        conn.execute("INSERT INTO merchant.audit(tenant,intent,actor,action,digest) VALUES(%s,%s,%s,%s,%s)",
                     (principal.tenant,row["id"],principal.actor,action,row["digest"]))

    def get(self, principal: Principal, intent_id: UUID):
        with self._scope(principal, {"operator","approver","viewer","auditor"}) as conn:
            return self._read(conn,principal,intent_id)

    def create(self, principal: Principal, request_key: UUID, operation: dict):
        payload = OPERATION.validate_python(operation).model_dump()
        if payload["contract"] != APPROVED_CONTRACTS[payload["kind"]]:
            raise ValueError("contract_not_allowed")
        digest = digest_of(principal.tenant,payload)
        with self._scope(principal, {"operator"}) as conn:
            row = conn.execute(
                """INSERT INTO merchant.intents(tenant,id,operator,request_key,payload,digest)
                   VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(tenant,operator,request_key)
                   DO NOTHING RETURNING *""",
                (principal.tenant,uuid4(),principal.actor,request_key,Jsonb(payload),digest)).fetchone()
            if row is not None:
                self._audit(conn,principal,row,"created")
                return row
            row = conn.execute(
                "SELECT * FROM merchant.intents WHERE tenant=%s AND operator=%s AND request_key=%s",
                (principal.tenant,principal.actor,request_key)).fetchone()
            if row is None or row["digest"] != digest:
                raise ValueError("idempotency_conflict")
            return row

    def decide(self, principal: Principal, intent_id: UUID, expected_digest: str, *, approve: bool):
        if type(approve) is not bool:
            raise ValueError("expected_boolean_decision")
        with self._scope(principal, {"approver"}) as conn:
            row = self._read(conn,principal,intent_id,lock=True)
            if row["operator"] == principal.actor:
                raise PermissionError("self_approval")
            self._assert_digest(principal,row,expected_digest)
            if row["state"] != "pending":
                raise ValueError("not_pending")
            state = "approved" if approve else "rejected"
            updated = conn.execute(
                "UPDATE merchant.intents SET state=%s,decided_by=%s WHERE tenant=%s AND id=%s RETURNING *",
                (state,principal.actor,principal.tenant,intent_id)).fetchone()
            self._audit(conn,principal,updated,state)
            return updated

    def simulate(self, principal: Principal, intent_id: UUID, expected_digest: str):
        with self._scope(principal, {"operator"}) as conn:
            row = self._read(conn,principal,intent_id,lock=True)
            if row["operator"] != principal.actor:
                raise PermissionError("not_intent_operator")
            self._assert_digest(principal,row,expected_digest)
            if row["state"] == "simulated":
                return row
            if row["state"] != "approved":
                raise ValueError("not_approved")
            receipt = {"mode":"fixture","wallet":"FakeWallet","status":"simulated",
                       "simulation_id":str(intent_id),"intent_digest":row["digest"],
                       "chain_id":31337,"broadcast":False}
            updated = conn.execute(
                "UPDATE merchant.intents SET state='simulated',receipt=%s WHERE tenant=%s AND id=%s RETURNING *",
                (Jsonb(receipt),principal.tenant,intent_id)).fetchone()
            self._audit(conn,principal,updated,"simulated")
            return updated

    @staticmethod
    def _assert_digest(principal: Principal, row: dict, expected: str):
        if expected != row["digest"] or digest_of(principal.tenant,row["payload"]) != row["digest"]:
            raise ValueError("digest_mismatch")

    def audit(self, principal: Principal, intent_id: UUID):
        with self._scope(principal, {"auditor"}) as conn:
            self._read(conn,principal,intent_id)
            return conn.execute(
                "SELECT seq,actor,action,digest FROM merchant.audit WHERE tenant=%s AND intent=%s ORDER BY seq",
                (principal.tenant,intent_id)).fetchall()
