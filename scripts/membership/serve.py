"""Serve a fixed, public transaction plan. No RPC proxy or secrets."""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from verify import plan

ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = 18731


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get("Host") != f"{HOST}:{PORT}" or self.path not in self.server.assets:
            self.send_error(404)
            return
        content_type, data = self.server.assets[self.path]
        self.send_response(200)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; "
                         "style-src 'self'; connect-src 'self'; base-uri 'none'; "
                         "frame-ancestors 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("sdk", type=Path)
    spec = plan(parser.parse_args().sdk)
    with ThreadingHTTPServer((HOST, PORT), Handler) as server:
        server.assets = {
            "/": ("text/html", (ROOT / "index.html").read_bytes()),
            "/wallet.js": ("text/javascript", (ROOT / "wallet.js").read_bytes()),
            "/style.css": ("text/css", (ROOT / "style.css").read_bytes()),
            "/plan.json": ("application/json", json.dumps(spec).encode()),
        }
        print(f"http://{HOST}:{PORT}/", flush=True)
        server.serve_forever()
