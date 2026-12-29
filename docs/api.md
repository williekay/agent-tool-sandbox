# API and CLI reference

Base URL when serving locally: `http://127.0.0.1:8091`. All responses JSON.

| Method | Path | Description |
|---|---|---|
| GET | `/health` | status, registered tool count, sandbox root |
| GET | `/metrics` | call counts by status, average ok duration, persisted audit stats |
| GET | `/tools` | allowlisted tools with argument schemas and policy |
| GET | `/audit?limit=&offset=&status=&tool=` | persisted audit log, newest first, paginated |
| POST | `/call` | `{"tool": "add", "args": {"a": 2, "b": 3}}` |
| POST | `/seed` | write synthetic demo files into the root (idempotent) |

`POST /call` returns 200 for ok, blocked, error, and timeout outcomes; the
`status` field distinguishes them. Malformed requests (missing tool, args not
an object, bad pagination) return 400 with `{"error": ..., "code": ...}`.
Unknown routes return 404.

CLI equivalents: `python -m agent_tool_sandbox tools|call|audit|stats|seed|serve`.
`call` exits 0 only when the tool ran ok, 1 when blocked/error/timeout, 2 on
usage errors, so scripts can branch on it.
