"""Local dev server: wraps api.handler with Function-URL-style events on http://localhost:8787.

  DHOOP_LOCAL=1 python backend/local_server.py        (the script sets DHOOP_LOCAL itself)

CORS headers are added HERE ONLY, mimicking the Function URL CORS config in template.yaml.
Dev extras (not part of the API contract):
  PUT /local-upload/<key>   accepts and discards audio (stands in for the S3 presigned PUT)
  GET /_dev/outbox          alerts that would have been sent to SNS
"""
import base64
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

os.environ.setdefault("DHOOP_LOCAL", "1")
os.environ.setdefault("DHOOP_LOCAL_URL", "http://localhost:8787")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

import api  # noqa: E402
from lib import alerts, store  # noqa: E402

CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET,POST,PUT,OPTIONS",
    "Access-Control-Allow-Headers": "content-type,x-demo-token",
    "Access-Control-Max-Age": "86400",
}


class Handler(BaseHTTPRequestHandler):
    def _send(self, status, body=b"", ctype="application/json"):
        self.send_response(status)
        for k, v in CORS.items():
            self.send_header(k, v)
        if body:
            self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _handle(self, method):
        parts = urlsplit(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        if method == "OPTIONS":
            return self._send(204)
        if method == "PUT" and parts.path.startswith("/local-upload/"):
            return self._send(200)
        if method == "GET" and parts.path == "/_dev/outbox":
            return self._send(200, json.dumps(alerts.OUTBOX).encode())
        event = {
            "requestContext": {"http": {"method": method, "path": parts.path}},
            "rawPath": parts.path,
            "queryStringParameters": dict(parse_qsl(parts.query)),
            "headers": {k.lower(): v for k, v in self.headers.items()},
            "body": base64.b64encode(raw).decode() if raw else None,
            "isBase64Encoded": bool(raw),
        }
        res = api.handler(event, None)
        self._send(res["statusCode"], res["body"].encode("utf-8"),
                   res["headers"].get("Content-Type", "application/json"))

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def do_PUT(self):
        self._handle("PUT")

    def do_OPTIONS(self):
        self._handle("OPTIONS")

    def log_message(self, fmt, *args):
        sys.stderr.write("[local] " + fmt % args + "\n")


def main(port=8787):
    if not store.get_family("sharma"):
        import seed
        seed.run(use_geocode=False)
        print("[local] store was empty: seeded family 'sharma'")
    print("Dhoop local API on http://localhost:%d  (store: %s)" % (port, os.path.abspath(store._local_path())))
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main(int(os.environ.get("PORT", "8787")))
