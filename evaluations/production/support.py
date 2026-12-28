"""Ephemeral issuer and deployment inputs. Never provision a real service from these."""
import json
import secrets
import time

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

ISSUER = "https://identity:8443"
CLIENT = "merchant-workbench"
ORIGIN = "https://localhost:19750"


def setup(folder, key):
    pem = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    cfg = dict(origin=ORIGIN, issuer=ISSUER, audience=CLIENT, public_keys={"fixture":pem.decode()},
               active="k1", keys={"k1":secrets.token_hex(32)}, metrics_token=secrets.token_urlsafe(32))
    grants = dict(shops={"north":{"name":"North","replay":"paid"}, "south":{"name":"South","replay":"completed"}},
                  staff={"clerk":{"subject":"person-1","shops":["north"]},
                         "manager":{"subject":"person-2","shops":["north","south"]}})
    (folder/"security.json").write_text(json.dumps(cfg))
    (folder/"staff.json").write_text(json.dumps(grants))
    return cfg,grants


def generate():
    return rsa.generate_private_key(public_exponent=65537,key_size=2048)


def issue(key, kid="fixture", **kwargs):
    now = int(time.time())
    data = dict(iss=ISSUER,aud=CLIENT,sub="person-1",iat=now,exp=now+600)
    data.update(kwargs)
    return jwt.encode(data, key, algorithm="RS256", headers={"kid":kid})
