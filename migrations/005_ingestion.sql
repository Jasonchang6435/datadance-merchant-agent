CREATE SCHEMA ingestion;
REVOKE ALL ON SCHEMA ingestion FROM PUBLIC;
GRANT USAGE ON SCHEMA ingestion TO merchant_worker;
CREATE TABLE ingestion.outbox (
  id text PRIMARY KEY,
  body jsonb NOT NULL,
  published_at timestamptz
);
CREATE TABLE ingestion.applied (
  id text PRIMARY KEY REFERENCES ingestion.outbox(id),
  body jsonb NOT NULL,
  completed_at timestamptz NOT NULL DEFAULT now()
);
GRANT SELECT, INSERT ON ingestion.outbox TO merchant_worker;
GRANT UPDATE (published_at) ON ingestion.outbox TO merchant_worker;
GRANT SELECT, INSERT ON ingestion.applied TO merchant_worker;
