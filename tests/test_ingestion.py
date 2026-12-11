import json
import os
import time
import unittest
from pathlib import Path

import boto3
from botocore.config import Config
from psycopg import connect

from merchant_mvp import ingestion
from merchant_mvp.retrieval import corpus

@unittest.skipUnless(os.getenv("MERCHANT_TEST_RABBIT") and os.getenv("MERCHANT_TEST_S3"),
                     "requires fixture RabbitMQ/S3 and the disposable PostgreSQL server")
class IngestionIntegrationTests(unittest.TestCase):
    def test_source_outbox_duplicate_and_dead_letter(self):
        owner=os.environ["MERCHANT_TEST_OWNER_DSN"]
        with connect(owner) as conn:
            conn.execute("CREATE ROLE merchant_worker LOGIN PASSWORD 'fixture-worker' NOSUPERUSER NOBYPASSRLS")
            conn.execute(Path("migrations/005_ingestion.sql").read_text())
        dsn=owner.replace("postgres:fixture-owner@","merchant_worker:fixture-worker@")
        s3=boto3.client("s3",endpoint_url=os.environ["MERCHANT_TEST_S3"],
                       aws_access_key_id="fixture-s3",aws_secret_access_key="fixture-s3-password",
                       region_name="us-east-1",config=Config(connect_timeout=3,read_timeout=3,
                            retries={"max_attempts":0},s3={"addressing_style":"path"}))
        bucket="sdk-demo-fixtures"
        s3.create_bucket(Bucket=bucket)
        conn,ch=ingestion.open_queue(os.environ["MERCHANT_TEST_RABBIT"])
        self.addCleanup(conn.close)
        chunks=[{"id":d.id,"text":d.text} for d in corpus() if d.tenant=="demo"]
        item=ingestion.submit(dsn,s3,bucket,chunks)
        self.assertEqual(item,ingestion.submit(dsn,s3,bucket,chunks))
        self.assertTrue(ingestion.relay(dsn,ch))
        self.assertFalse(ingestion.relay(dsn,ch))
        self.assertEqual(ingestion.consume(dsn,s3,bucket,ch),"applied")
        ingestion.publish(ch,item)
        self.assertEqual(ingestion.consume(dsn,s3,bucket,ch),"duplicate")
        ingestion.publish(ch,{"id":"invalid"})
        self.assertEqual(ingestion.consume(dsn,s3,bucket,ch),"dead")

        missing=ingestion.submit(dsn,s3,bucket,[{"id":"unavailable","text":"missing object"}])
        s3.delete_object(Bucket=bucket,Key=missing["object_key"])
        self.assertTrue(ingestion.relay(dsn,ch))
        for expected in ("retry","retry","dead"):
            for _ in range(40):
                actual=ingestion.consume(dsn,s3,bucket,ch)
                if actual!="empty":break
                time.sleep(.1)
            self.assertEqual(actual,expected)

        with connect(dsn) as db:
            applied=db.execute("SELECT body FROM ingestion.applied").fetchall()
        self.assertEqual(applied,[({"chunk_ids":[d["id"] for d in chunks]},)])
        self.assertEqual(ch.queue_declare(queue=ingestion.DEAD,passive=True).method.message_count,2)

        out=os.getenv("MERCHANT_TEST_INGESTION_ARTIFACT")
        if out:
            Path(out).write_text(json.dumps({"mode":"fixture","applied":applied[0][0],
                                             "duplicate_applied_twice":False,"dead_letters":2},indent=2))
