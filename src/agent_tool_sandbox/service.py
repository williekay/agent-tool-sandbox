"""Service layer: owns the sandbox + audit repository, validates caller
input, and is the only thing the API and CLI talk to."""
from __future__ import annotations

import json
from pathlib import Path

from .config import Config
from .errors import ValidationError
from .logging_conf import get_logger
from .storage import AuditRepository
from .tools import demo_sandbox

SEED_FILES = {  # synthetic demo data, labelled as such
    "notes.txt": "sandbox notes: the allowlist is the wall\n",
    "readme-demo.txt": "Synthetic demo file seeded by agent-tool-sandbox.\n",
}


class SandboxService:
    def __init__(self, config: Config | None = None, sandbox=None, repository=None):
        self.config = config or Config.from_env()
        self.log = get_logger(level=self.config.log_level)
        self.repository = repository
        if sandbox is None:
            if self.repository is None:
                self.repository = AuditRepository(
                    self.config.db_path, retention=self.config.audit_retention)
            sandbox = demo_sandbox(self.config.root,
                                   audit_sink=self.repository.record)
        self.sandbox = sandbox

    def seed(self):
        """Write synthetic demo files into the root (idempotent)."""
        written = []
        for name, text in SEED_FILES.items():
            path = Path(self.sandbox.root) / name
            if not path.exists():
                path.write_text(text, encoding="utf-8")
                written.append(name)
        return {"seeded": written, "root": str(self.sandbox.root),
                "note": "synthetic demo data"}

    def call(self, tool, args=None):
        if not isinstance(tool, str) or not tool:
            raise ValidationError("tool is required")
        if args is not None and not isinstance(args, dict):
            raise ValidationError("args must be an object")
        result = self.sandbox.call(tool, args or {})
        self.log.info("tool call", extra={"tool": tool, "status": result.status,
                                          "duration_ms": round(result.duration_ms, 3)})
        return {"tool": result.tool, "status": result.status,
                "output": result.output, "reason": result.reason,
                "truncated": result.truncated,
                "duration_ms": round(result.duration_ms, 3)}

    def tools(self):
        return {"tools": self.sandbox.list_tools()}

    def audit(self, limit=50, offset=0, status=None, tool=None):
        if self.repository is not None:
            return self.repository.list(limit, offset, status, tool)
        return self.sandbox.audit_query(limit, offset, status, tool)

    def health(self):
        return {"status": "ok", "tools": len(self.sandbox.tools),
                "root": str(self.sandbox.root)}

    def metrics(self):
        out = self.sandbox.metrics()
        if self.repository is not None:
            out["persisted_audit"] = self.repository.stats()
        return out

    def close(self):
        if self.repository is not None:
            self.repository.close()


def dumps(payload):
    return json.dumps(payload, indent=2, sort_keys=True)
