"""Internal single-tenant fixture worker, not an arbitrary queue consumer."""
import hashlib
import json
from contextlib import closing

import pika
from psycopg import connect
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

WORK="merchant.fixture.ingestion"
RETRY=WORK+".retry"
DEAD=WORK+".dead"
MAX_BYTES=128*1024

def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()

def submit(db, s3, bucket, chunks):
    raw=canonical(chunks)
    if len(raw)>MAX_BYTES:
        raise ValueError("fixture_too_large")
    digest=hashlib.sha256(raw).hexdigest()
    key="fixtures/sdk/"+digest+".json"
    s3.put_object(Bucket=bucket,Key=key,Body=raw,ContentType="application/json")
    payload={"schema":1,"id":digest,"object_key":key}
    with connect(db) as c:
        c.execute("INSERT INTO ingestion.outbox(id,body) VALUES(%s,%s) ON CONFLICT DO NOTHING",
                  (digest,Jsonb(payload)))
    return payload

def open_queue(url):
    params=pika.URLParameters(url)
    params.socket_timeout=4
    params.blocked_connection_timeout=5
    params.connection_attempts=1
    conn=pika.BlockingConnection(params)
    ch=conn.channel()
    for name in (WORK,DEAD):
        ch.queue_declare(queue=name,durable=True)
    ch.queue_declare(queue=RETRY,durable=True,arguments={"x-message-ttl":1000,
                       "x-dead-letter-exchange":"","x-dead-letter-routing-key":WORK})
    ch.basic_qos(prefetch_count=1)
    ch.confirm_delivery()
    return conn,ch

def publish(ch, body, queue=WORK, count=0):
    ch.basic_publish(exchange="",routing_key=queue,body=canonical(body),mandatory=True,
                     properties=pika.BasicProperties(content_type="application/json",
                                   delivery_mode=2,message_id=body.get("id"),headers={"retry":count}))

def relay(db,ch):
    with connect(db,row_factory=dict_row) as c:
        msg=c.execute("SELECT id,body FROM ingestion.outbox WHERE published_at IS NULL ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED").fetchone()
        if not msg: return False
        publish(ch,msg["body"])
        c.execute("UPDATE ingestion.outbox SET published_at=now() WHERE id=%s",(msg["id"],))
        return True

def consume(db,s3,bucket,ch):
    method,properties,raw=ch.basic_get(queue=WORK,auto_ack=False)
    if method is None: return "empty"
    count=(properties.headers or {}).get("retry",0)
    body={}
    try:
        body=json.loads(raw) if len(raw)<4096 else {}
        identity=body["id"]
        if not isinstance(identity,str) or len(identity)!=64 or any(c not in "0123456789abcdef" for c in identity):
            raise ValueError("invalid_digest")
        key="fixtures/sdk/"+identity+".json"
        if body!={"schema":1,"id":identity,"object_key":key}:
            raise ValueError("invalid_message")
        with connect(db,row_factory=dict_row) as conn:
            row=conn.execute("SELECT body FROM ingestion.outbox WHERE id=%s FOR UPDATE",(identity,)).fetchone()
            if not row or row["body"]!=body: raise ValueError("unknown_outbox")
            prior=conn.execute("SELECT id FROM ingestion.applied WHERE id=%s",(identity,)).fetchone()
            if prior: result="duplicate"
            else:
                with closing(s3.get_object(Bucket=bucket,Key=key)["Body"]) as stream:
                    data=stream.read(MAX_BYTES+1)
                if len(data)>MAX_BYTES or hashlib.sha256(data).hexdigest()!=identity:
                    raise ValueError("content_digest_mismatch")
                chunks=json.loads(data)
                if not isinstance(chunks,list) or not all(
                    isinstance(d,dict) and isinstance(d.get("id"),str) and isinstance(d.get("text"),str)
                    for d in chunks
                ):raise ValueError("invalid_corpus")
                conn.execute("INSERT INTO ingestion.applied(id,body) VALUES(%s,%s)",
                             (identity,Jsonb({"chunk_ids":[d["id"] for d in chunks]})))
                result="applied"
    except (KeyError,TypeError,ValueError):
        publish(ch,{"id":str(body.get("id","invalid"))[:64] if isinstance(body,dict) else "invalid",
                    "error":"invalid_fixture_event"},DEAD)
        result="dead"
    except Exception:
        if not isinstance(count,int): count=2
        publish(ch,body,DEAD if count>=2 else RETRY,count+1)
        result="dead" if count>=2 else "retry"
    # ACK only after DB commit or confirmed forwarding (duplicates remain possible).
    ch.basic_ack(method.delivery_tag)
    return result
