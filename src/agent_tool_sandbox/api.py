"""HTTP API (stdlib http.server) over SandboxService.

The handle(method, path, query, body) core is offline-testable; serve() is a
thin adapter. Blocked tool calls return 200 with status=blocked: the call
was processed and refused by policy, which is a result, not a server error.
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from .errors import SandboxError, ValidationError
from .service import SandboxService


def _int_param(query, name, default):
    raw = query.get(name, [None])[0]
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValidationError(f"{name} must be an integer") from exc


class SandboxAPI:
    def __init__(self, service: SandboxService):
        self.service = service

    def handle(self, method, path, query=None, body=None):
        query = query or {}
        body = body or {}
        try:
            if method == "GET" and path == "/health":
                return 200, self.service.health()
            if method == "GET" and path == "/metrics":
                return 200, self.service.metrics()
            if method == "GET" and path == "/tools":
                return 200, self.service.tools()
            if method == "GET" and path == "/audit":
                return 200, self.service.audit(
                    limit=_int_param(query, "limit", 50),
                    offset=_int_param(query, "offset", 0),
                    status=query.get("status", [None])[0],
                    tool=query.get("tool", [None])[0])
            if method == "POST" and path == "/call":
                return 200, self.service.call(body.get("tool"), body.get("args"))
            if method == "POST" and path == "/seed":
                return 200, self.service.seed()
            return 404, {"error": f"no route for {method} {path}", "code": "not_found"}
        except SandboxError as exc:
            return exc.status, {"error": str(exc), "code": exc.code}


def serve(host="127.0.0.1", port=8091, service=None):  # pragma: no cover
    api = SandboxAPI(service or SandboxService())

    class Handler(BaseHTTPRequestHandler):
        def _reply(self, method):
            split = urlsplit(self.path)
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                body = json.loads(raw or b"{}")
            except json.JSONDecodeError:
                body = {}
            status, payload = api.handle(method, split.path,
                                         parse_qs(split.query), body)
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self._reply("GET")

        def do_POST(self):
            self._reply("POST")

        def log_message(self, *args):
            pass

    print(f"listening on http://{host}:{port}")
    ThreadingHTTPServer((host, port), Handler).serve_forever()
