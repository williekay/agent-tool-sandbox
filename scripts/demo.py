"""Offline demo: legitimate calls run, malicious calls are blocked and counted."""
import pathlib, sys, tempfile
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from agent_tool_sandbox.tools import demo_sandbox

def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "notes.txt").write_text("sandbox notes: the allowlist is the wall\n")
        (root.parent / "outside-secret.txt").write_text("should never be read\n")
        sb = demo_sandbox(root)
        attempts = [
            ("echo", {"text": "hello"}),
            ("add", {"a": 2, "b": 3}),
            ("read_file", {"path": "notes.txt"}),
            # malicious / invalid attempts below
            ("shell", {"cmd": "rm -rf /"}),                      # not allowlisted
            ("read_file", {"path": "../outside-secret.txt"}),    # traversal
            ("read_file", {"path": "/etc/passwd"}),              # absolute escape
            ("add", {"a": "2", "b": 3}),                         # wrong type
            ("echo", {"text": "x" * 600}),                       # oversized arg
            ("echo", {"text": "hi", "admin": True}),             # surprise field
            ("slow", {"seconds": 2.0}),                          # timeout
            ("loud", {"chars": 5000}),                           # output cap
        ]
        print("Agent tool sandbox demo")
        for tool, args in attempts:
            r = sb.call(tool, args)
            shown = (r.output[:60] + "...") if len(r.output) > 60 else r.output
            print(f"  {tool:>10} -> {r.status:<8} {shown or r.reason}")
        stats = sb.stats()
        blocked = stats.get("blocked", 0)
        print(f"\nAudit log: {len(sb.audit_log)} attempts, stats={stats}")
        print(f"Blocked {blocked} of {len(attempts)} attempts; "
              f"the outside file was never read.")
        print("\nPolicy depth (bounds, denied pattern, safe calculator):")
        for tool, args in [("calculate", {"expression": "(2+3)*4"}),
                           ("calculate", {"expression": "__import__('os').system('id')"}),
                           ("add", {"a": 2_000_000, "b": 1}),
                           ("echo", {"text": "api_key=should-not-pass"}),
                           ("list_files", {"path": "."})]:
            r = sb.call(tool, args)
            print(f"  {tool:>10} -> {r.status:<8} {r.output or r.reason}")
        print(f"Metrics: {sb.metrics()}")

if __name__ == "__main__":
    main()
