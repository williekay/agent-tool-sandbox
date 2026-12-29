"""The sandbox.

An agent proposes a tool call (name + arguments). The sandbox decides whether
it runs at all:
- only allowlisted tools exist; unknown names are blocked, never executed
- arguments are validated against a declared schema (types, required fields,
  string length caps, no surprise extra fields)
- any argument declared as a path must resolve inside the sandbox root;
  ../ traversal and absolute paths outside the root are blocked
- execution has a timeout; a hung tool is abandoned and reported
- output is capped; oversized output is truncated and marked
- every attempt, allowed or blocked, lands in the audit log
"""
import re
import time
from collections import deque
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from pathlib import Path

@dataclass(frozen=True)
class ToolSpec:
    name: str
    handler: object                 # callable(**kwargs) -> str
    arg_types: dict                 # arg name -> type
    required: tuple = ()
    path_args: tuple = ()           # args that must stay inside the root
    max_str_len: int = 500
    timeout_seconds: float = 1.0
    max_output_chars: int = 2000
    description: str = ""
    arg_bounds: dict = field(default_factory=dict)  # name -> (min, max), numeric
    denied_patterns: tuple = ()     # regexes string args must not match
    rate_limit: tuple = ()          # (max_calls, window_seconds); () = unlimited

    def describe(self):
        return {"name": self.name, "description": self.description,
                "args": {k: v.__name__ for k, v in self.arg_types.items()},
                "required": list(self.required), "path_args": list(self.path_args),
                "max_str_len": self.max_str_len,
                "timeout_seconds": self.timeout_seconds,
                "max_output_chars": self.max_output_chars,
                "arg_bounds": {k: list(v) for k, v in self.arg_bounds.items()},
                "rate_limit": list(self.rate_limit) or None}

@dataclass
class ToolResult:
    tool: str
    status: str        # ok | blocked | error | timeout
    output: str = ""
    reason: str = ""
    truncated: bool = False
    duration_ms: float = 0.0

@dataclass
class AuditEntry:
    tool: str
    status: str
    reason: str
    args_preview: str
    ts: str = ""
    duration_ms: float = 0.0

class Sandbox:
    def __init__(self, root, audit_sink=None, clock=time.monotonic):
        """audit_sink: optional callable(AuditEntry) for durable storage.
        clock is injectable so rate-limit windows are testable without sleeping."""
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.tools = {}
        self.audit_log = []
        self._audit_sink = audit_sink
        self._clock = clock
        self._call_times = {}  # tool -> deque of monotonic timestamps

    def register(self, spec):
        self.tools[spec.name] = spec
        return spec

    def _record(self, tool, status, reason, args, duration_ms=0.0):
        entry = AuditEntry(tool, status, reason, repr(args)[:120],
                           ts=datetime.now(timezone.utc).isoformat(),
                           duration_ms=duration_ms)
        self.audit_log.append(entry)
        if self._audit_sink is not None:
            self._audit_sink(entry)
        return entry

    def _block(self, tool, args, reason):
        self._record(tool, "blocked", reason, args)
        return ToolResult(tool, "blocked", "", reason)

    def _validate(self, spec, args):
        if not isinstance(args, dict):
            return "arguments must be an object"
        extra = set(args) - set(spec.arg_types)
        if extra:
            return f"unexpected argument(s): {sorted(extra)}"
        for name in spec.required:
            if name not in args:
                return f"missing required argument: {name}"
        for name, value in args.items():
            want = spec.arg_types[name]
            if want is int and isinstance(value, bool):
                return f"argument {name} must be int, got bool"
            if not isinstance(value, want):
                return f"argument {name} must be {want.__name__}, got {type(value).__name__}"
            if isinstance(value, str) and len(value) > spec.max_str_len:
                return f"argument {name} too long ({len(value)} > {spec.max_str_len} chars)"
            if name in spec.arg_bounds and isinstance(value, (int, float)):
                lo, hi = spec.arg_bounds[name]
                if value < lo or value > hi:
                    return f"argument {name} out of bounds ({lo}..{hi}): {value}"
            if isinstance(value, str):
                for pattern in spec.denied_patterns:
                    if re.search(pattern, value):
                        return f"argument {name} matches a denied pattern"
        for name in spec.path_args:
            if name in args:
                resolved = (self.root / args[name]).resolve()
                if resolved != self.root and self.root not in resolved.parents:
                    return f"path traversal blocked: {args[name]!r} escapes the sandbox root"
        return None

    def call(self, tool, args=None):
        args = args or {}
        spec = self.tools.get(tool)
        if spec is None:
            return self._block(tool, args, f"tool {tool!r} is not on the allowlist")
        problem = self._validate(spec, args)
        if problem:
            return self._block(tool, args, problem)
        if spec.rate_limit:
            max_calls, window = spec.rate_limit
            now = self._clock()
            times = self._call_times.setdefault(tool, deque())
            while times and now - times[0] >= window:
                times.popleft()
            if len(times) >= max_calls:
                return self._block(tool, args,
                                   f"rate limit exceeded for {tool!r}: "
                                   f"{max_calls} calls per {window}s")
            times.append(now)
        # Path args are handed to the handler as resolved absolute paths.
        call_args = dict(args)
        for name in spec.path_args:
            if name in call_args:
                call_args[name] = str((self.root / call_args[name]).resolve())
        start = time.perf_counter()
        try:
            pool = ThreadPoolExecutor(max_workers=1)
            try:
                output = pool.submit(spec.handler, **call_args).result(
                    timeout=spec.timeout_seconds)
            finally:
                # wait=False: a timed-out tool is abandoned, not waited on.
                pool.shutdown(wait=False)
        except FutureTimeout:
            reason = f"timed out after {spec.timeout_seconds}s"
            self._record(tool, "timeout", reason, args, (time.perf_counter() - start) * 1000)
            return ToolResult(tool, "timeout", "", reason,
                              duration_ms=(time.perf_counter() - start) * 1000)
        except Exception as exc:  # tool bug, not a sandbox escape
            reason = f"{type(exc).__name__}: {exc}"
            self._record(tool, "error", reason, args, (time.perf_counter() - start) * 1000)
            return ToolResult(tool, "error", "", reason,
                              duration_ms=(time.perf_counter() - start) * 1000)
        text = str(output)
        truncated = len(text) > spec.max_output_chars
        if truncated:
            text = text[:spec.max_output_chars] + "...[truncated]"
        self._record(tool, "ok", "truncated" if truncated else "", args,
                     (time.perf_counter() - start) * 1000)
        return ToolResult(tool, "ok", text, "", truncated,
                          (time.perf_counter() - start) * 1000)

    def list_tools(self):
        return [self.tools[name].describe() for name in sorted(self.tools)]

    def audit_query(self, limit=50, offset=0, status=None, tool=None):
        rows = [e for e in reversed(self.audit_log)
                if (status is None or e.status == status)
                and (tool is None or e.tool == tool)]
        page = rows[offset:offset + limit]
        return {"items": [{"tool": e.tool, "status": e.status, "reason": e.reason,
                           "args_preview": e.args_preview, "ts": e.ts,
                           "duration_ms": round(e.duration_ms, 3)} for e in page],
                "total": len(rows), "limit": limit, "offset": offset}

    def metrics(self):
        durations = [e.duration_ms for e in self.audit_log if e.status == "ok"]
        return {"tools_registered": len(self.tools),
                "calls_total": len(self.audit_log),
                "by_status": self.stats(),
                "avg_ok_duration_ms": round(sum(durations) / len(durations), 3)
                if durations else None}

    def stats(self):
        counts = {}
        for e in self.audit_log:
            counts[e.status] = counts.get(e.status, 0) + 1
        return counts
