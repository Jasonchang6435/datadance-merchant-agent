"""Disposable HTTPS provider for the isolated compose test. No employee or upstream data."""
import base64
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import secrets
import ssl
from urllib.parse import parse_qs, urlencode, urlsplit

import jwt
from cryptography.hazmat.primitives import serialization

from support import ISSUER, CLIENT, ORIGIN, issue

root = Path("/fixture")
key = serialization.load_pem_private_key((root/"issuer.key").read_bytes(), password=None)
public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
public.update(kid="fixture",alg="RS256",use="sig")
pending = {}
callback = ORIGIN+"/oauth2/callback"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self,body):
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/.well-known/openid-configuration":
            return self.reply(dict(issuer=ISSUER,jwks_uri=ISSUER+"/keys",token_endpoint=ISSUER+"/token",
                                   authorization_endpoint="https://localhost:19751/authorize",
                                   userinfo_endpoint=ISSUER+"/info",response_types_supported=["code"],
                                   subject_types_supported=["public"],id_token_signing_alg_values_supported=["RS256"],
                                   code_challenge_methods_supported=["S256"]))
        if url.path == "/keys":
            return self.reply({"keys":[public]})
        if url.path == "/authorize":
            q = parse_qs(url.query)
            if (q.get("redirect_uri") != [callback] or q.get("client_id") != [CLIENT]
                    or q.get("code_challenge_method") != ["S256"] or not q.get("nonce")):
                return self.send_error(400)
            code = secrets.token_urlsafe()
            pending[code] = q
            self.send_response(302)
            self.send_header("Location", callback+"?"+urlencode({"state":q["state"][0],"code":code}))
            self.end_headers()
            return
        self.send_error(404)

    def do_POST(self):
        if self.path != "/token":
            return self.send_error(404)
        params = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        client = (root/"client").read_text()
        basic = "Basic " + base64.b64encode((CLIENT+":"+client).encode()).decode()
        if not (secrets.compare_digest(self.headers.get("Authorization",""),basic)
                or (params.get("client_id")==[CLIENT] and params.get("client_secret")==[client])):
            return self.send_error(401)
        q = pending.pop(params["code"][0],None)
        verifier = params["code_verifier"][0]
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        if not q or q["code_challenge"] != [challenge]:
            return self.send_error(400)
        token = issue(key, groups=["admin"], preferred_username="fixture", email="fixture@example.test", email_verified=True, nonce=q["nonce"][0])
        self.reply(dict(access_token=secrets.token_urlsafe(),id_token=token,token_type="Bearer",expires_in=600))


server = HTTPServer(("",8443), Handler)
context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain(root/"tls.crt", root/"tls.key")
server.socket = context.wrap_socket(server.socket,server_side=True)
server.serve_forever()
