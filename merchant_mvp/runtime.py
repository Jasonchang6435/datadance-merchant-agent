"""Production-only configuration. All trust material comes from mounted files."""
from contextvars import ContextVar
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import logging

from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag, UnsupportedAlgorithm
from fastapi import HTTPException
import jwt
from pydantic import BaseModel, ConfigDict, Field, model_validator


def validate_runtime():
    if not production():
        raise RuntimeError("MERCHANT_RUNTIME=production required")
    settings()
    audit = logging.getLogger("merchant.audit")
    if not audit.handlers:
        audit.addHandler(logging.StreamHandler())
    audit.setLevel(logging.INFO)


def production():
    # Unknown values cannot downgrade the service to unauthenticated demo mode.
    return "MERCHANT_RUNTIME" in os.environ


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    issuer: str = Field(pattern=r"^https://[a-zA-Z0-9.-]+(:\d+)?(/[^\s?#]*)?$")
    audience: str = Field(min_length=1, max_length=200)
    origin: str = Field(pattern=r"^https://[a-zA-Z0-9.-]+(:\d+)?$")
    # Key IDs are dictionary lookups, never URLs or filenames from the token.
    public_keys: dict[str, str]
    active: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,40}$")
    keys: dict[str, str]
    metrics_token: str = Field(pattern=r"^[a-zA-Z0-9_-]{40,128}$")
    session_minutes: int = Field(default=30, ge=1, le=120)
    requests_per_minute: int = Field(default=90, ge=5, le=600)
    logins_per_minute: int = Field(default=5, ge=1, le=20)

    @model_validator(mode="after")
    def check_keys(self):
        if not self.public_keys or self.active not in self.keys:
            raise ValueError("missing keys")
        for pem in self.public_keys.values():
            key = load_pem_public_key(pem.encode())
            if not isinstance(key, RSAPublicKey) or key.key_size < 2048:
                raise ValueError("invalid signing key")
        for value in self.keys.values():
            if not re.fullmatch("[0-9a-f]{64}", value) or len(set(value)) < 8:
                raise ValueError("invalid data key")
        if len(set(self.metrics_token)) < 8 or self.metrics_token in self.keys.values():
            raise ValueError("invalid monitoring secret")
        return self


def settings():
    try:
        if os.environ["MERCHANT_RUNTIME"] != "production" or not Path(os.environ["MERCHANT_DIALOG_DIR"]).is_absolute():
            raise ValueError()
        return Settings.model_validate_json(Path(os.environ["MERCHANT_SECURITY_FILE"]).read_bytes())
    except (ValueError, OSError, KeyError, TypeError, UnsupportedAlgorithm):
        raise HTTPException(503, "invalid_security_configuration") from None


@dataclass(frozen=True)
class Principal:
    subject: str
    expires: int
    issuer: str
    audience: str


principal = ContextVar("principal", default=None)


def authenticate(header, cfg):
    try:
        if not header.startswith("Bearer ") or len(header) > 16384:
            raise ValueError()
        encoded = header[7:]
        kid = jwt.get_unverified_header(encoded)["kid"]
        claims = jwt.decode(encoded, cfg.public_keys[kid], algorithms=["RS256"],
                            audience=cfg.audience, issuer=cfg.issuer,
                            options={"require":["exp","iat","iss","sub","aud"], "strict_aud":True})
        if (not claims["sub"] or len(claims["sub"]) > 255 or type(claims["exp"]) is not int
                or type(claims["iat"]) is not int or claims.get("azp",cfg.audience) != cfg.audience):
            raise ValueError()
        return Principal(claims["sub"], claims["exp"], cfg.issuer, cfg.audience)
    except (jwt.PyJWTError, TypeError, KeyError, ValueError, OverflowError, RecursionError):
        raise HTTPException(401, "identity_required") from None


def encode(raw, binding, cfg=None):
    if not production():
        return raw
    cfg = cfg or settings()
    nonce = os.urandom(12)
    cipher = AESGCM(bytes.fromhex(cfg.keys[cfg.active]))
    sealed = cipher.encrypt(nonce, raw.encode(), json.dumps(binding).encode())
    return cfg.active + "." + (nonce + sealed).hex()


def decode(stored, binding, cfg=None):
    if not production():
        return stored
    try:
        kid, data = stored.split(".", 1)
        buf = bytes.fromhex(data)
        cipher = AESGCM(bytes.fromhex((cfg or settings()).keys[kid]))
        return cipher.decrypt(buf[:12], buf[12:], json.dumps(binding).encode()).decode()
    except (InvalidTag, ValueError, KeyError, TypeError):
        raise HTTPException(503, "history_unavailable") from None


def actor_id(user):
    return hashlib.sha256((user.issuer + "\0" + user.subject).encode()).hexdigest()[:24]


def check_history_keys(db, cfg):
    # One sample per key ID, using a single configuration snapshot. Writes must
    # check inside the same SQLite transaction that persists both fields.
    rows = db.execute("""SELECT owner,shop,id,revision,title,document FROM dialogs
                       GROUP BY substr(document,1,instr(document,'.')-1)""")
    for owner, shop, thread, rev, title, document in rows:
        scope = owner, shop, thread, rev
        decode(title, (*scope, "title"), cfg)
        decode(document, (*scope, "document"), cfg)
