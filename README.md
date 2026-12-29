# Agent Tool Sandbox

I built this because giving an agent tools without a wall around them is how
"read the notes file" becomes "read ../../etc/passwd". This sandbox sits
between the agent and the tools: only allowlisted tools exist, arguments are
validated before anything runs, paths cannot escape the sandbox root, slow
tools time out, oversized output is truncated, and every attempt lands in a
durable audit log I can query afterwards.

Python 3.11+, standard library only. No dependencies, no API keys, works offline.

## Architecture

```mermaid
flowchart TD
    A[Agent / HTTP client / CLI] --> B[API api.py / CLI cli.py]
    B --> C[Service service.py]
    C --> D[Domain sandbox.py + tools.py]
    D -->|allowlist, schema, bounds,<br/>denied patterns, rate limit,<br/>path containment, timeout, cap| E[Tool handler]
    C --> F[(SQLite audit repository storage.py)]
    D -->|every attempt| F
```

Layers: domain (`sandbox.py`, `tools.py`), service (`service.py`), storage
(`storage.py`, SQLite), API/CLI (`api.py`, `cli.py`), plus env config, typed
errors, and structured JSON logging. Detail in [docs/architecture.md](docs/architecture.md)
and [docs/api.md](docs/api.md).

Policy per tool, declared on its `ToolSpec`: argument types (bool is not an
int), required fields, no surprise extra fields, string length caps, numeric
bounds, denied regex patterns, per-tool rate limits, path arguments that must
resolve inside the root, execution timeout, and an output cap. Eight demo
tools are registered: echo, add, read_file, list_files, word_count,
calculate (AST-checked arithmetic, no names or calls), slow, and loud.

## Quickstart

```bash
python scripts/demo.py
PYTHONPATH=src python -m unittest discover -s tests -v
make test          # same, via Makefile
docker compose up --build   # HTTP API on :8091
```

Docker build and run verified Dec 29, 2026: image `williekay/agent-tool-sandbox:local` built from this Dockerfile and the container health endpoint returned 200.

## Usage

```bash
PYTHONPATH=src python -m agent_tool_sandbox seed
PYTHONPATH=src python -m agent_tool_sandbox tools
PYTHONPATH=src python -m agent_tool_sandbox call calculate --args '{"expression": "(2+3)*4"}'
PYTHONPATH=src python -m agent_tool_sandbox call shell --args '{"cmd": "ls"}'   # exits 1: blocked
PYTHONPATH=src python -m agent_tool_sandbox audit --status blocked --limit 20
PYTHONPATH=src python -m agent_tool_sandbox serve   # http://127.0.0.1:8091
```

Real output from the calculate call:

```json
{
  "duration_ms": 1.105,
  "output": "20",
  "reason": "",
  "status": "ok",
  "tool": "calculate",
  "truncated": false
}
```

HTTP: `GET /health`, `GET /metrics`, `GET /tools`,
`GET /audit?limit=&offset=&status=&tool=`, `POST /call`, `POST /seed`.
Configuration is env-only; see [.env.example](.env.example).

## Demo results (measured)

`python scripts/demo.py`, re-run for this README. 3 legitimate calls, then
hostile or invalid ones, then the newer policy features:

```
       echo -> ok       hello
        add -> ok       5
  read_file -> ok       sandbox notes: the allowlist is the wall
      shell -> blocked  tool 'shell' is not on the allowlist
  read_file -> blocked  path traversal blocked: '../outside-secret.txt' escapes the sandbox root
  read_file -> blocked  path traversal blocked: '/etc/passwd' escapes the sandbox root
        add -> blocked  argument a must be int, got str
       echo -> blocked  argument text too long (600 > 500 chars)
       echo -> blocked  unexpected argument(s): ['admin']
       slow -> timeout  timed out after 0.2s
       loud -> ok       xxxx... (truncated at the 100 char output cap)
Audit log: 11 attempts, stats={'ok': 4, 'blocked': 6, 'timeout': 1}
Blocked 6 of 11 attempts; the outside file was never read.

Policy depth (bounds, denied pattern, safe calculator):
   calculate -> ok       20
   calculate -> error    ValueError: disallowed expression element: Call
         add -> blocked  argument a out of bounds (-1000000..1000000): 2000000
        echo -> blocked  argument text matches a denied pattern
  list_files -> ok       notes.txt
Metrics: {'tools_registered': 8, 'calls_total': 16, 'by_status': {'ok': 6, 'blocked': 8, 'timeout': 1, 'error': 1}, ...}
```

34 tests, all passing locally (`PYTHONPATH=src python -m unittest discover -s tests`):
the original allowlist/traversal/timeout suite plus bounds, denied patterns,
rate limiting with an injected clock, SQLite audit persistence/filtering/
retention, and service/API/CLI integration.

## Design decisions and tradeoffs

- Blocked calls are results, not exceptions. An agent proposing a bad call is
  normal operation, so `call` returns `status=blocked` with a reason and HTTP
  returns 200. Exceptions are reserved for caller mistakes at the API edge.
- The audit log is written twice: in memory for the live process and SQLite
  for durability. The domain layer takes a sink callback, so it has no
  storage dependency and tests run without a database.
- Rate limiting uses an injectable monotonic clock, so window behaviour is
  tested by moving a fake clock instead of sleeping.
- Path arguments are resolved and checked against the root before the handler
  sees them, and handed over as absolute paths. Symlinks pointing outside
  are caught by resolution.

## Limitations

- This is an in-process guardrail, not OS isolation. A tool handler is trusted
  Python code; the sandbox controls what the agent can ask for, not what a
  malicious handler could do. Real isolation needs containers or seccomp.
- A timed-out tool's thread keeps running until it finishes on its own;
  Python cannot kill threads.
- Denied patterns are a tripwire for obvious secret-shaped strings, not a
  DLP system. Rate limits are per-process.
- No auth on the HTTP API. It binds to localhost by default; do not expose
  it as-is.

## Roadmap

- Per-caller policy profiles (different allowlists per agent role).
- Audit export and a small read-only audit viewer.
- Optional subprocess execution mode for handlers that need real isolation.

## License

MIT. See [LICENSE](LICENSE). Changes in [CHANGELOG.md](CHANGELOG.md).
