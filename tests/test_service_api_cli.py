import io, json, pathlib, tempfile, unittest
from contextlib import redirect_stdout
from agent_tool_sandbox.api import SandboxAPI
from agent_tool_sandbox.cli import main as cli_main
from agent_tool_sandbox.config import Config
from agent_tool_sandbox.errors import ValidationError
from agent_tool_sandbox.service import SandboxService

class ServiceApiCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(self.tmp.name)
        cfg = Config(root=root, db_path=root / "audit.sqlite3")
        self.service = SandboxService(cfg)
        self.api = SandboxAPI(self.service)
    def tearDown(self):
        self.service.close(); self.tmp.cleanup()
    def test_seed_then_read_seeded_file(self):
        out = self.service.seed()
        self.assertIn("notes.txt", out["seeded"])
        self.assertEqual(self.service.seed()["seeded"], [])  # idempotent
        r = self.service.call("read_file", {"path": "notes.txt"})
        self.assertEqual(r["status"], "ok"); self.assertIn("allowlist", r["output"])
    def test_service_validation(self):
        with self.assertRaises(ValidationError): self.service.call("")
        with self.assertRaises(ValidationError): self.service.call("echo", "nope")
    def test_api_health_tools_metrics(self):
        self.assertEqual(self.api.handle("GET", "/health")[1]["status"], "ok")
        names = [t["name"] for t in self.api.handle("GET", "/tools")[1]["tools"]]
        self.assertIn("calculate", names)
        self.api.handle("POST", "/call", body={"tool": "add", "args": {"a": 2, "b": 3}})
        metrics = self.api.handle("GET", "/metrics")[1]
        self.assertEqual(metrics["persisted_audit"]["total"], 1)
    def test_api_blocked_call_is_result_not_error(self):
        status, payload = self.api.handle("POST", "/call",
                                          body={"tool": "shell", "args": {"cmd": "ls"}})
        self.assertEqual(status, 200); self.assertEqual(payload["status"], "blocked")
    def test_api_audit_filter_and_bad_params(self):
        self.api.handle("POST", "/call", body={"tool": "echo", "args": {"text": "hi"}})
        self.api.handle("POST", "/call", body={"tool": "shell", "args": {}})
        _, payload = self.api.handle("GET", "/audit", {"status": ["blocked"]})
        self.assertEqual(payload["total"], 1)
        self.assertEqual(self.api.handle("GET", "/audit", {"limit": ["x"]})[0], 400)
        self.assertEqual(self.api.handle("GET", "/nope")[0], 404)
        self.assertEqual(self.api.handle("POST", "/call", body={})[0], 400)
    def test_cli_tools_call_audit_stats(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(cli_main(["tools"], service=self.service), 0)
        self.assertIn("calculate", buf.getvalue())
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main(["call", "add", "--args", '{"a": 2, "b": 3}'],
                          service=self.service)
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(buf.getvalue())["output"], "5")
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main(["call", "shell", "--args", "{}"], service=self.service)
        self.assertEqual(rc, 1)  # blocked
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(cli_main(["audit", "--status", "blocked"],
                                      service=self.service), 0)
        self.assertEqual(json.loads(buf.getvalue())["total"], 1)
    def test_cli_bad_json_args(self):
        self.assertEqual(cli_main(["call", "add", "--args", "not json"],
                                  service=self.service), 2)
    def test_audit_survives_service_restart(self):
        self.service.call("echo", {"text": "persist me"})
        cfg = self.service.config
        self.service.close()
        reopened = SandboxService(cfg)
        try:
            self.assertEqual(reopened.audit()["total"], 1)
        finally:
            reopened.close()
            self.service = SandboxService(cfg)  # for tearDown
