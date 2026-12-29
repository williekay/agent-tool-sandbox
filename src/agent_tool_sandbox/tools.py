"""Demo tools registered on the allowlist. Deliberately small and boring:
the sandbox is the point, not the tools. Each spec also demonstrates one
policy feature: numeric bounds, a denied pattern, a rate limit, path args."""
import ast
import operator
import time
from pathlib import Path

from .sandbox import Sandbox, ToolSpec

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Mod: operator.mod, ast.USub: operator.neg}


def _echo(text):
    return text


def _add(a, b):
    return str(a + b)


def _read_file(path):
    return Path(path).read_text(encoding="utf-8")


def _list_files(path):
    base = Path(path)
    if not base.is_dir():
        raise NotADirectoryError(f"not a directory: {base.name}")
    return "\n".join(sorted(p.name for p in base.iterdir())) or "(empty)"


def _word_count(text):
    return str(len(text.split()))


def _calculate(expression):
    """Safe arithmetic via AST walk: numbers and + - * / % only, no names,
    no calls, no attribute access. Anything else raises ValueError."""
    def evaluate(node):
        if isinstance(node, ast.Expression):
            return evaluate(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
                and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](evaluate(node.left), evaluate(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](evaluate(node.operand))
        raise ValueError(f"disallowed expression element: {type(node).__name__}")
    result = evaluate(ast.parse(expression, mode="eval"))
    return str(int(result) if float(result).is_integer() else result)


def _slow(seconds):
    time.sleep(seconds)
    return "done sleeping"


def _loud(chars):
    return "x" * chars


def demo_sandbox(root, audit_sink=None, clock=None):
    kwargs = {"audit_sink": audit_sink}
    if clock is not None:
        kwargs["clock"] = clock
    sb = Sandbox(root, **kwargs)
    sb.register(ToolSpec("echo", _echo, {"text": str}, required=("text",),
                         description="Echo text back (length-capped).",
                         denied_patterns=(r"(?i)\b(password|api[_-]?key|secret)\s*[:=]",)))
    sb.register(ToolSpec("add", _add, {"a": int, "b": int}, required=("a", "b"),
                         description="Add two bounded integers.",
                         arg_bounds={"a": (-1_000_000, 1_000_000),
                                     "b": (-1_000_000, 1_000_000)}))
    sb.register(ToolSpec("read_file", _read_file, {"path": str},
                         required=("path",), path_args=("path",),
                         description="Read a UTF-8 file inside the sandbox root."))
    sb.register(ToolSpec("list_files", _list_files, {"path": str},
                         required=("path",), path_args=("path",),
                         description="List names in a directory inside the root."))
    sb.register(ToolSpec("word_count", _word_count, {"text": str},
                         required=("text",), max_str_len=5000,
                         description="Count whitespace-separated words.",
                         rate_limit=(30, 60)))
    sb.register(ToolSpec("calculate", _calculate, {"expression": str},
                         required=("expression",), max_str_len=200,
                         description="Evaluate a safe arithmetic expression."))
    sb.register(ToolSpec("slow", _slow, {"seconds": float}, required=("seconds",),
                         timeout_seconds=0.2, arg_bounds={"seconds": (0, 5)},
                         description="Sleep; demonstrates the timeout."))
    sb.register(ToolSpec("loud", _loud, {"chars": int}, required=("chars",),
                         max_output_chars=100, arg_bounds={"chars": (0, 100_000)},
                         description="Emit many chars; demonstrates the output cap."))
    return sb
