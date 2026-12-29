import pathlib, tempfile, unittest
from agent_tool_sandbox.config import Config
from agent_tool_sandbox.errors import ConfigError, ValidationError
from agent_tool_sandbox.sandbox import AuditEntry
from agent_tool_sandbox.storage import AuditRepository
from agent_tool_sandbox.tools import demo_sandbox

class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        (self.root / "notes.txt").write_text("one two three\n")
        (self.root / "sub").mkdir()
        self.sb = demo_sandbox(self.root)
    def tearDown(self): self.tmp.cleanup()
    def test_numeric_bounds_blocked(self):
        r = self.sb.call("add", {"a": 2_000_000, "b": 1})
        self.assertEqual(r.status, "blocked"); self.assertIn("out of bounds", r.reason)
    def test_bounds_edge_allowed(self):
        self.assertEqual(self.sb.call("add", {"a": 1_000_000, "b": 0}).output, "1000000")
    def test_denied_pattern_blocked(self):
        r = self.sb.call("echo", {"text": "password=hunter2"})
        self.assertEqual(r.status, "blocked"); self.assertIn("denied pattern", r.reason)
    def test_list_files_inside_and_traversal(self):
        r = self.sb.call("list_files", {"path": "."})
        self.assertEqual(r.status, "ok"); self.assertIn("notes.txt", r.output)
        self.assertEqual(self.sb.call("list_files", {"path": ".."}).status, "blocked")
    def test_word_count(self):
        self.assertEqual(self.sb.call("word_count", {"text": "a b  c"}).output, "3")
    def test_calculate_arithmetic(self):
        self.assertEqual(self.sb.call("calculate", {"expression": "(2+3)*4"}).output, "20")
        self.assertEqual(self.sb.call("calculate", {"expression": "7/2"}).output, "3.5")
    def test_calculate_rejects_names_and_calls(self):
        for expr in ("__import__('os')", "x+1", "open('f')"):
            self.assertEqual(self.sb.call("calculate", {"expression": expr}).status, "error", expr)
    def test_rate_limit_with_injected_clock(self):
        now = [1000.0]
        sb = demo_sandbox(self.root, clock=lambda: now[0])
        for _ in range(30):
            self.assertEqual(sb.call("word_count", {"text": "hi"}).status, "ok")
        r = sb.call("word_count", {"text": "hi"})
        self.assertEqual(r.status, "blocked"); self.assertIn("rate limit", r.reason)
        now[0] += 61
        self.assertEqual(sb.call("word_count", {"text": "hi"}).status, "ok")
    def test_list_tools_describes_schemas(self):
        tools = {t["name"]: t for t in self.sb.list_tools()}
        self.assertIn("calculate", tools)
        self.assertEqual(tools["read_file"]["path_args"], ["path"])
    def test_audit_query_pagination_and_filter(self):
        for i in range(5): self.sb.call("echo", {"text": str(i)})
        self.sb.call("shell", {})
        page = self.sb.audit_query(limit=2, offset=0)
        self.assertEqual((page["total"], len(page["items"])), (6, 2))
        blocked = self.sb.audit_query(status="blocked")
        self.assertEqual(blocked["total"], 1)
        self.assertEqual(blocked["items"][0]["tool"], "shell")
    def test_metrics(self):
        self.sb.call("add", {"a": 1, "b": 2}); self.sb.call("nope", {})
        m = self.sb.metrics()
        self.assertEqual(m["calls_total"], 2)
        self.assertEqual(m["by_status"], {"ok": 1, "blocked": 1})
        self.assertIsNotNone(m["avg_ok_duration_ms"])

class StorageConfigTests(unittest.TestCase):
    def test_repository_persists_filters_paginates(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = AuditRepository(pathlib.Path(tmp) / "a.sqlite3")
            for i in range(4):
                repo.record(AuditEntry("echo", "ok", "", f"{{'text': '{i}'}}"), 1.5)
            repo.record(AuditEntry("shell", "blocked", "allowlist", "{}"))
            self.assertEqual(repo.list()["total"], 5)
            self.assertEqual(repo.list(status="blocked")["total"], 1)
            self.assertEqual(len(repo.list(limit=2, offset=2)["items"]), 2)
            stats = repo.stats()
            self.assertEqual(stats["by_status"], {"ok": 4, "blocked": 1})
            repo.close()
    def test_repository_retention_prunes(self):
        repo = AuditRepository(":memory:", retention=3)
        for i in range(6): repo.record(AuditEntry("echo", "ok", "", str(i)))
        self.assertEqual(repo.list()["total"], 3)
        repo.close()
    def test_repository_rejects_bad_pagination(self):
        repo = AuditRepository(":memory:")
        with self.assertRaises(ValidationError): repo.list(limit=0)
        with self.assertRaises(ValidationError): repo.list(offset=-1)
        repo.close()
    def test_config_from_env_and_validation(self):
        cfg = Config.from_env({"SANDBOX_PORT": "9000", "SANDBOX_ROOT": "/tmp/x"})
        self.assertEqual(cfg.port, 9000)
        self.assertEqual(str(cfg.db_path), "/tmp/x/audit.sqlite3")
        with self.assertRaises(ConfigError): Config.from_env({"SANDBOX_PORT": "nope"})
        with self.assertRaises(ConfigError): Config.from_env({"SANDBOX_PORT": "70000"})
