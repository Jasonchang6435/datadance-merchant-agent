-- Run as migration owner on a fresh demo database.
-- Provision merchant_runtime LOGIN separately, without table ownership or BYPASSRLS.
CREATE SCHEMA merchant;
REVOKE ALL ON SCHEMA merchant FROM PUBLIC;
GRANT USAGE ON SCHEMA merchant TO merchant_runtime;

CREATE TABLE merchant.memberships (
  tenant uuid NOT NULL,
  actor uuid NOT NULL,
  role text NOT NULL CHECK (role IN ('viewer','operator','approver','auditor')),
  PRIMARY KEY (tenant, actor)
);

CREATE TABLE merchant.intents (
  tenant uuid NOT NULL,
  id uuid NOT NULL,
  operator uuid NOT NULL,
  request_key uuid NOT NULL,
  payload jsonb NOT NULL,
  digest text NOT NULL CHECK (digest ~ '^[0-9a-f]{64}$'),
  state text NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','approved','rejected','simulated')),
  decided_by uuid,
  receipt jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant, id),
  UNIQUE (tenant, operator, request_key),
  CHECK (decided_by IS NULL OR decided_by <> operator),
  CHECK ((state = 'pending') = (decided_by IS NULL)),
  CHECK ((state = 'simulated') = (receipt IS NOT NULL)),
  FOREIGN KEY (tenant,operator) REFERENCES merchant.memberships(tenant,actor),
  FOREIGN KEY (tenant,decided_by) REFERENCES merchant.memberships(tenant,actor)
);

CREATE TABLE merchant.audit (
  seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant uuid NOT NULL,
  intent uuid NOT NULL,
  actor uuid NOT NULL,
  action text NOT NULL CHECK (action IN ('created','approved','rejected','simulated')),
  digest text NOT NULL,
  occurred_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant,intent) REFERENCES merchant.intents(tenant,id),
  FOREIGN KEY (tenant,actor) REFERENCES merchant.memberships(tenant,actor)
);

ALTER TABLE merchant.memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE merchant.memberships FORCE ROW LEVEL SECURITY;
ALTER TABLE merchant.intents ENABLE ROW LEVEL SECURITY;
ALTER TABLE merchant.intents FORCE ROW LEVEL SECURITY;
ALTER TABLE merchant.audit ENABLE ROW LEVEL SECURITY;
ALTER TABLE merchant.audit FORCE ROW LEVEL SECURITY;

CREATE POLICY own_membership ON merchant.memberships FOR SELECT TO merchant_runtime
  USING (tenant = NULLIF(current_setting('merchant.tenant',true),'')::uuid
     AND actor = NULLIF(current_setting('merchant.actor',true),'')::uuid);
CREATE POLICY scoped_intents ON merchant.intents TO merchant_runtime
  USING (tenant = NULLIF(current_setting('merchant.tenant',true),'')::uuid)
  WITH CHECK (tenant = NULLIF(current_setting('merchant.tenant',true),'')::uuid);
CREATE POLICY scoped_audit ON merchant.audit TO merchant_runtime
  USING (tenant = NULLIF(current_setting('merchant.tenant',true),'')::uuid)
  WITH CHECK (tenant = NULLIF(current_setting('merchant.tenant',true),'')::uuid);

GRANT SELECT ON merchant.memberships TO merchant_runtime;
GRANT SELECT, INSERT ON merchant.intents TO merchant_runtime;
GRANT UPDATE (state, decided_by, receipt) ON merchant.intents TO merchant_runtime;
GRANT SELECT, INSERT ON merchant.audit TO merchant_runtime;
