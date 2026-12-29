"""SQLite persistence for the audit log (repository layer).

The in-memory audit list in Sandbox is the live view; this repository is the
durable one, so blocked attempts survive a restart and can be queried with
filtering and pagination instead of scanning a list.
"""
from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from .errors import ValidationError

_SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    tool TEXT NOT NULL,
    status TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    args_preview TEXT NOT NULL DEFAULT '',
    duration_ms REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_audit_status ON audit_entries(status);
CREATE INDEX IF NOT EXISTS idx_audit_tool ON audit_entries(tool);
"""


class AuditRepository:
    def __init__(self, db_path, retention=10_000):
        self.db_path = str(db_path)
        self.retention = retention
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    def record(self, entry, duration_ms=0.0):
        ts = getattr(entry, "ts", "") or datetime.now(timezone.utc).isoformat()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO audit_entries(ts, tool, status, reason, args_preview,"
                " duration_ms) VALUES (?,?,?,?,?,?)",
                (ts, entry.tool, entry.status, entry.reason,
                 entry.args_preview, float(duration_ms or getattr(entry, 'duration_ms', 0.0))))
            if self.retention:
                self._conn.execute(
                    "DELETE FROM audit_entries WHERE id NOT IN"
                    " (SELECT id FROM audit_entries ORDER BY id DESC LIMIT ?)",
                    (self.retention,))
            self._conn.commit()
            return cur.lastrowid

    def list(self, limit=50, offset=0, status=None, tool=None):
        if limit < 1 or limit > 500:
            raise ValidationError("limit must be between 1 and 500")
        if offset < 0:
            raise ValidationError("offset cannot be negative")
        where, params = [], []
        if status:
            where.append("status = ?"); params.append(status)
        if tool:
            where.append("tool = ?"); params.append(tool)
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        with self._lock:
            total = self._conn.execute(
                f"SELECT COUNT(*) FROM audit_entries{clause}", params).fetchone()[0]
            rows = self._conn.execute(
                f"SELECT * FROM audit_entries{clause} ORDER BY id DESC LIMIT ? OFFSET ?",
                [*params, limit, offset]).fetchall()
        return {"items": [dict(r) for r in rows], "total": total,
                "limit": limit, "offset": offset}

    def stats(self):
        with self._lock:
            rows = self._conn.execute(
                "SELECT status, COUNT(*) AS n FROM audit_entries GROUP BY status").fetchall()
            total = self._conn.execute("SELECT COUNT(*) FROM audit_entries").fetchone()[0]
            slowest = self._conn.execute(
                "SELECT tool, MAX(duration_ms) AS ms FROM audit_entries"
                " GROUP BY tool ORDER BY ms DESC LIMIT 5").fetchall()
        return {"total": total,
                "by_status": {r["status"]: r["n"] for r in rows},
                "slowest_tools": [dict(r) for r in slowest]}

    def close(self):
        with self._lock:
            self._conn.close()
