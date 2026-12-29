"""Configuration from environment variables, with safe local defaults.

No secrets are needed by this project; see .env.example for every variable.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .errors import ConfigError


def _int(env, name, default):
    raw = env.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc


@dataclass(frozen=True)
class Config:
    root: Path = Path("sandbox-data")
    db_path: Path = Path("sandbox-data/audit.sqlite3")
    host: str = "127.0.0.1"
    port: int = 8091
    log_level: str = "WARNING"
    audit_retention: int = 10_000  # max persisted audit rows; 0 = unbounded

    @classmethod
    def from_env(cls, env=None) -> "Config":
        env = os.environ if env is None else env
        root = Path(env.get("SANDBOX_ROOT", "sandbox-data"))
        cfg = cls(
            root=root,
            db_path=Path(env.get("SANDBOX_DB", str(root / "audit.sqlite3"))),
            host=env.get("SANDBOX_HOST", "127.0.0.1"),
            port=_int(env, "SANDBOX_PORT", 8091),
            log_level=env.get("SANDBOX_LOG_LEVEL", "WARNING").upper(),
            audit_retention=_int(env, "SANDBOX_AUDIT_RETENTION", 10_000),
        )
        if not (0 < cfg.port < 65536):
            raise ConfigError(f"SANDBOX_PORT out of range: {cfg.port}")
        if cfg.audit_retention < 0:
            raise ConfigError("SANDBOX_AUDIT_RETENTION cannot be negative")
        return cfg
