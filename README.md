# Agent Tool Sandbox

I built this because giving an agent tools without a wall around them is how
"read the notes file" becomes "read ../../etc/passwd". This sandbox sits
between the agent and the tools: only allowlisted tools exist, arguments are
validated before anything runs, paths cannot escape the sandbox root, slow
tools time out, oversized output is truncated, and every attempt lands in an
audit log.

## Architecture

- `src/agent_tool_sandbox/sandbox.py`: `Sandbox.call(tool, args)` returns a
  `ToolResult` with status ok, blocked, error, or timeout. Validation covers
  unknown tools, missing/extra/wrong-typed arguments (including bool passed
  as int), string length caps, and path traversal via resolved-path checks.
  Execution runs in a thread with a timeout; a timed-out tool is abandoned,
  not waited on.
- `src/agent_tool_sandbox/tools.py`: five small demo tools (echo, add,
  read_file, slow, loud) registered on the allowlist.
- `scripts/demo.py`: 3 legitimate calls, then 8 hostile or invalid ones.

## Quickstart

```bash
python scripts/demo.py
PYTHONPATH=src python -m unittest discover -s tests -v
```

Python 3.11+, standard library only. No dependencies, no API keys, works offline.

## Demo results (measured)

`python scripts/demo.py`:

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
```

6 of 11 attempts blocked, 1 timed out, 1 truncated, and the file outside the
sandbox root was never read.

11 unit tests, all passing.

## Limitations

- This is an in-process guardrail, not OS isolation. A tool handler is trusted
  Python code; the sandbox controls what the agent can ask for, not what a
  malicious handler could do. Real isolation needs containers or seccomp.
- A timed-out tool's thread keeps running in the background until it finishes
  on its own; Python cannot kill threads.
- Symlinks inside the root pointing outside are caught by path resolution, but
  there is no defence against a handler that opens files itself.
- The audit log is in memory and unbounded.

## License

MIT. See [LICENSE](LICENSE).
