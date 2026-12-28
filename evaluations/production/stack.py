"""Exercise the actual gateway and application images. Use an isolated project and temporary TLS keys."""
import datetime as dt
import json
import os
from pathlib import Path
import secrets
import ssl
import subprocess
import tempfile
import time

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization as enc
from cryptography.x509.oid import NameOID

from support import generate, setup, ORIGIN, ISSUER, CLIENT


def private(key):
    return key.private_bytes(enc.Encoding.PEM, enc.PrivateFormat.PKCS8, enc.NoEncryption())


def material(folder):
    identity, gateway, api = [folder/x for x in ("identity","gateway","api")]
    for path in [identity,gateway,api]:
        path.mkdir()
    key = generate()
    cfg,_ = setup(api,key)
    (identity/"issuer.key").write_bytes(private(key))
    (gateway/"client").write_text(secrets.token_hex(24))
    (identity/"client").write_text((gateway/"client").read_text())
    (gateway/"cookie").write_text(secrets.token_hex(16))
    ca = generate()
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,"Test only")])
    now = dt.datetime.now(dt.timezone.utc)

    def cert(name, key, root=False):
        return (x509.CertificateBuilder().subject_name(name).issuer_name(subject)
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now-dt.timedelta(minutes=1)).not_valid_after(now+dt.timedelta(hours=1))
                .add_extension(x509.BasicConstraints(ca=root,path_length=None),critical=True)
                .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"),x509.DNSName("identity")]),False)
                .sign(ca,hashes.SHA256()).public_bytes(enc.Encoding.PEM))
    (gateway/"ca.pem").write_bytes(cert(subject,ca,True))
    for path in (identity,gateway):
        leaf = generate()
        (path/"tls.key").write_bytes(private(leaf))
        (path/"tls.crt").write_bytes(cert(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,"localhost")]),leaf))
    for name in ["issuer.py","support.py"]:
        (identity/name).write_bytes(Path(__file__).with_name(name).read_bytes())
    # Only synthetic material, inside a private 0700 temp root. Containers use non-root UIDs.
    for subdir in (identity, gateway, api):
        subdir.chmod(0o755)
    for path in folder.glob("*/*"):
        path.chmod(0o444)
    return cfg


def run(folder):
    material(folder)
    extra = folder/"test.yaml"
    extra.write_text("""services:
  gateway:
    environment:
      SSL_CERT_FILE: /run/gateway/ca.pem
    depends_on:
      identity: {condition: service_healthy}
  identity:
    image: ${MERCHANT_API_IMAGE}
    command: ["python","/fixture/issuer.py"]
    networks: [edge]
    volumes: ["${TEST_PROVIDER}:/fixture:ro"]
    ports: ["127.0.0.1:19751:8443"]
    healthcheck:
      test: ["CMD","python","-c","import socket; socket.create_connection(('localhost',8443),1).close()"]
      interval: 3s
      timeout: 3s
      retries: 10
""")
    env = dict(os.environ, MERCHANT_CONFIG_DIR=str(folder/"api"), MERCHANT_GATEWAY_DIR=str(folder/"gateway"),
               MERCHANT_DOMAIN="example.test", MERCHANT_ORIGIN=ORIGIN, MERCHANT_ISSUER=ISSUER,
               MERCHANT_CLIENT=CLIENT, MERCHANT_HTTPS_PORT="19750", TEST_PROVIDER=str(folder/"identity"))
    project = "m14-proof-"+secrets.token_hex(5)

    def compose(*cmd, check=True, capture=False):
        return subprocess.run(["docker","compose","-p",project,"-f","compose.production.yaml","-f",str(extra),*cmd],
                              env=env,check=check,capture_output=capture,text=True)

    try:
        compose("up","-d","--wait","--wait-timeout","120")
        tls = ssl.create_default_context(cafile=str(folder/"gateway/ca.pem"))
        with httpx.Client(base_url=ORIGIN,verify=tls,trust_env=False,timeout=12) as c:
            for _ in range(45):
                try:
                    if c.get("/ping").is_success:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(1)
            else:
                raise RuntimeError("gateway not ready")
            assert c.post("/api/agent/session",json={"op":"status"}).status_code==401
            print("anonymous denied",flush=True)
            r = c.get("/oauth2/start?rd=/",follow_redirects=True)
            assert r.status_code==200 and r.url.path=="/", (r.status_code,r.url.path)
            c.headers["origin"]=ORIGIN

            def send(action,**kw):
                path = "session" if action in ("status","oidc","logout") else "dialog"
                return c.post("/api/agent/"+path,json=dict(op=action,**kw))
            assert send("status").json()=={"mode":"oidc"}
            s = send("oidc").json()
            assert list(s["shops"])==["north"]
            c.headers["x-ddc-view"] = s["view"]
            assert c.get("/api/agent/fixtures").is_success
            assert send("list",shop="south").status_code==403
            final = json.loads(send("send",question="订单").text.splitlines()[-1])
            assert final["turn"]["reports"][0]["result"]["status"]=="paid_pending_redeem"
            print("TLS, OIDC code + PKCE, Next.js, API, scoped replay PASS",flush=True)
            compose("restart","api")
            for _ in range(45):
                if c.get("/api/ready").is_success:
                    break
                time.sleep(1)
            assert send("open",thread=final["thread"]).json()["revision"]==1
            assert send("logout").is_success and send("list").status_code==401
            logs=compose("logs","--no-color","api",capture=True).stdout
            assert "merchant.audit" in logs and not any(x in logs for x in ("person-1","订单","Bearer ","fixture@example.test"))
            print("restart recovery, logout, audit redaction PASS")
    except Exception:
        # Never publish authorization URLs or provider responses in CI.
        compose("ps",check=False)
        raise
    finally:
        compose("down","-v",check=False)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    with tempfile.TemporaryDirectory() as directory:
        run(Path(directory))
