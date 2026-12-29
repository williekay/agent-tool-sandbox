# Changelog

## 0.2.0
- Layered architecture: domain (`sandbox`, `tools`), service, SQLite audit
  repository, HTTP API, and CLI subcommands.
- Policy depth: numeric argument bounds, denied regex patterns, per-tool
  rate limiting with an injectable clock.
- New tools: `list_files`, `word_count`, `calculate` (AST-checked arithmetic).
- Durable audit log in SQLite with filtering, pagination, stats, retention.
- Env-based config, typed errors, structured JSON logging.
- Dockerfile, docker-compose, Makefile, `.env.example`, docs.
- Tests expanded from 11 to 34.

## 0.1.0
- Initial allowlist sandbox: schema validation, path containment, timeout,
  output cap, in-memory audit log, demo script.
