import pathlib, tempfile, unittest
from agent_tool_sandbox.tools import demo_sandbox

class TestSandbox(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        (self.root / "notes.txt").write_text("hello sandbox\n")
        self.sb = demo_sandbox(self.root)
    def tearDown(self):
        self.tmp.cleanup()
    def test_allowlisted_tool_runs(self):
        r = self.sb.call("add", {"a": 2, "b": 3})
        self.assertEqual((r.status, r.output), ("ok", "5"))
    def test_unknown_tool_blocked(self):
        r = self.sb.call("shell", {"cmd": "ls"})
        self.assertEqual(r.status, "blocked")
        self.assertIn("allowlist", r.reason)
    def test_path_traversal_blocked(self):
        r = self.sb.call("read_file", {"path": "../secret.txt"})
        self.assertEqual(r.status, "blocked")
        self.assertIn("traversal", r.reason)
    def test_absolute_path_escape_blocked(self):
        self.assertEqual(self.sb.call("read_file", {"path": "/etc/passwd"}).status, "blocked")
    def test_read_inside_root_ok(self):
        r = self.sb.call("read_file", {"path": "notes.txt"})
        self.assertEqual(r.status, "ok")
        self.assertIn("hello sandbox", r.output)
    def test_wrong_type_and_bool_as_int_blocked(self):
        self.assertEqual(self.sb.call("add", {"a": "2", "b": 3}).status, "blocked")
        self.assertEqual(self.sb.call("add", {"a": True, "b": 3}).status, "blocked")
    def test_missing_and_extra_args_blocked(self):
        self.assertEqual(self.sb.call("add", {"a": 1}).status, "blocked")
        self.assertEqual(self.sb.call("echo", {"text": "hi", "admin": True}).status, "blocked")
    def test_oversized_argument_blocked(self):
        self.assertEqual(self.sb.call("echo", {"text": "x" * 600}).status, "blocked")
    def test_timeout(self):
        r = self.sb.call("slow", {"seconds": 2.0})
        self.assertEqual(r.status, "timeout")
    def test_output_cap_truncates(self):
        r = self.sb.call("loud", {"chars": 5000})
        self.assertEqual(r.status, "ok")
        self.assertTrue(r.truncated)
        self.assertLessEqual(len(r.output), 120)
    def test_audit_log_records_everything(self):
        self.sb.call("echo", {"text": "hi"})
        self.sb.call("shell", {"cmd": "ls"})
        self.assertEqual(len(self.sb.audit_log), 2)
        self.assertEqual(self.sb.stats(), {"ok": 1, "blocked": 1})

if __name__ == "__main__":
    unittest.main()
