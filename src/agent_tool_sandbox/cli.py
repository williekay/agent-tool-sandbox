"""CLI: tools | call | audit | stats | seed | serve."""
from __future__ import annotations

import argparse
import json
import sys

from .api import serve
from .config import Config
from .errors import SandboxError
from .service import SandboxService, dumps


def build_parser():
    parser = argparse.ArgumentParser(prog="agent-tool-sandbox",
                                     description="Allowlisted agent tool sandbox")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("tools", help="list allowlisted tools and their schemas")
    call = sub.add_parser("call", help="call a tool with JSON arguments")
    call.add_argument("tool")
    call.add_argument("--args", default="{}", help='JSON object, e.g. \'{"a":2,"b":3}\'')
    audit = sub.add_parser("audit", help="query the persisted audit log")
    audit.add_argument("--limit", type=int, default=20)
    audit.add_argument("--offset", type=int, default=0)
    audit.add_argument("--status")
    audit.add_argument("--tool")
    sub.add_parser("stats", help="call metrics")
    sub.add_parser("seed", help="write synthetic demo files into the root")
    serve_cmd = sub.add_parser("serve", help="run the HTTP API")
    serve_cmd.add_argument("--host")
    serve_cmd.add_argument("--port", type=int)
    return parser


def main(argv=None, service=None):
    args = build_parser().parse_args(argv)
    config = Config.from_env()
    if args.command == "serve":  # pragma: no cover - manual run
        serve(args.host or config.host, args.port or config.port,
              service=service or SandboxService(config))
        return 0
    owned = service is None
    service = service or SandboxService(config)
    try:
        if args.command == "tools":
            print(dumps(service.tools()))
        elif args.command == "call":
            try:
                parsed = json.loads(args.args)
            except json.JSONDecodeError as exc:
                print(f"error: --args is not valid JSON: {exc}", file=sys.stderr)
                return 2
            result = service.call(args.tool, parsed)
            print(dumps(result))
            return 0 if result["status"] == "ok" else 1
        elif args.command == "audit":
            print(dumps(service.audit(args.limit, args.offset, args.status, args.tool)))
        elif args.command == "stats":
            print(dumps(service.metrics()))
        elif args.command == "seed":
            print(dumps(service.seed()))
    except SandboxError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    finally:
        if owned:
            service.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
