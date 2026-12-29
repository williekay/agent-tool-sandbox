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
import time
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

class Sandbox:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.tools = {}
        self.audit_log = []

    def register(self, spec):
        self.tools[spec.name] = spec
        return spec

    def _block(self, tool, args, reason):
        self.audit_log.append(AuditEntry(tool, "blocked", reason, repr(args)[:120]))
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
            self.audit_log.append(AuditEntry(tool, "timeout", reason, repr(args)[:120]))
            return ToolResult(tool, "timeout", "", reason,
                              duration_ms=(time.perf_counter() - start) * 1000)
        except Exception as exc:  # tool bug, not a sandbox escape
            reason = f"{type(exc).__name__}: {exc}"
            self.audit_log.append(AuditEntry(tool, "error", reason, repr(args)[:120]))
            return ToolResult(tool, "error", "", reason,
                              duration_ms=(time.perf_counter() - start) * 1000)
        text = str(output)
        truncated = len(text) > spec.max_output_chars
        if truncated:
            text = text[:spec.max_output_chars] + "...[truncated]"
        self.audit_log.append(AuditEntry(tool, "ok", "truncated" if truncated else "",
                                         repr(args)[:120]))
        return ToolResult(tool, "ok", text, "", truncated,
                          (time.perf_counter() - start) * 1000)

    def stats(self):
        counts = {}
        for e in self.audit_log:
            counts[e.status] = counts.get(e.status, 0) + 1
        return counts
