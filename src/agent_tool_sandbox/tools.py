"""Demo tools registered on the allowlist. Deliberately small and boring:
the sandbox is the point, not the tools."""
import time
from pathlib import Path
from .sandbox import Sandbox, ToolSpec

def _echo(text): return text
def _add(a, b): return str(a + b)
def _read_file(path): return Path(path).read_text(encoding="utf-8")
def _slow(seconds): time.sleep(seconds); return "done sleeping"
def _loud(chars): return "x" * chars

def demo_sandbox(root):
    sb = Sandbox(root)
    sb.register(ToolSpec("echo", _echo, {"text": str}, required=("text",)))
    sb.register(ToolSpec("add", _add, {"a": int, "b": int}, required=("a", "b")))
    sb.register(ToolSpec("read_file", _read_file, {"path": str},
                         required=("path",), path_args=("path",)))
    sb.register(ToolSpec("slow", _slow, {"seconds": float}, required=("seconds",),
                         timeout_seconds=0.2))
    sb.register(ToolSpec("loud", _loud, {"chars": int}, required=("chars",),
                         max_output_chars=100))
    return sb
