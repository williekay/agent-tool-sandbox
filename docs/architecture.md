# Architecture

Layers, outside in. Each layer only talks to the one below it.

| Layer | Module | Responsibility |
|---|---|---|
| API | `api.py` | HTTP routes (`http.server`), query/body parsing, error mapping |
| CLI | `cli.py` | argparse subcommands: tools, call, audit, stats, seed, serve |
| Service | `service.py` | owns sandbox + repository, input validation, JSON logging |
| Domain | `sandbox.py`, `tools.py` | allowlist, schema/bounds/pattern/rate-limit policy, path containment, timeout, output cap |
| Storage | `storage.py` | SQLite audit repository: record, filtered/paginated list, stats, retention pruning |
| Cross-cutting | `config.py`, `errors.py`, `logging_conf.py` | env config, typed errors, JSON-lines logs |

Key decisions:

- Blocked calls are results, not exceptions. An agent proposing a bad call is
  normal operation, so `call` returns `status=blocked` with a reason and the
  HTTP layer returns 200. Exceptions (`ValidationError` etc.) are for caller
  mistakes at the API boundary, like a missing tool name.
- Every attempt is audited twice: an in-memory list for the live process and
  SQLite for durability. The sink is a callback, so the domain layer has no
  storage dependency and tests can run without a database.
- Rate limiting uses an injectable monotonic clock, so window behaviour is
  tested by moving a fake clock, never by sleeping.
- Path arguments are resolved and checked against the root before the handler
  sees them, and handed over as absolute paths. Symlinks pointing outside are
  caught by resolution.

This is an in-process guardrail, not OS isolation. See Limitations in the README.
