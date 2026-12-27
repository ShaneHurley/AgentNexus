"""The door IDEs use, driven the way an IDE drives it: JSON lines in and out. Stand-in models only."""
import json, os, subprocess, sys, time, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_engine as base

M = "io.modelcontextprotocol/"


class Tool(base.Engine):
    def setUp(self):
        super().setUp(); self.env["NEXUS_WAIT"] = "30"; self.server = None

    def tearDown(self):
        if self.server: self.server.stdin.close(); self.server.wait(40); self.server.stdout.close()

    def open(self, **env):
        self.server = subprocess.Popen([sys.executable, str(base.ROOT / "core/tool.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env={**self.env, **env}, cwd="/"); self.n = 0

    def rpc(self, method, new=False, **params):
        if not self.server: self.open()
        self.n += 1
        if new: params["_meta"] = {M + "protocolVersion": new if isinstance(new, str) else "2026-07-28", M + "clientCapabilities": {}, M + "clientInfo": {"name": "cursor", "version": "1"}}
        self.server.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}) + "\n"); self.server.stdin.flush()
        m = json.loads(self.server.stdout.readline()); self.assertEqual(m["id"], self.n); return m

    def call(self, name, new=False, **args):
        r = self.rpc("tools/call", new, name=name, arguments=args)["result"]; self.bad = r["isError"]; return r["content"][0]["text"]

    def ask(self, who, q="Is this right?", **k): return self.call("ask", project=str(self.repo), who=who, question=q, **k)

    def test_older_ides_start_with_a_handshake(self):
        r = self.rpc("initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo={"name": "codex", "version": "1"})["result"]
        self.assertEqual(r["protocolVersion"], "2025-06-18"); self.assertIn("second opinion", r["instructions"])
        self.assertEqual([t["name"] for t in self.rpc("tools/list")["result"]["tools"]], ["ask", "build", "run", "check", "continue", "agent"])
        self.assertIn("VIEW OF opus", self.ask(["opus"])); self.assertEqual(json.loads((self.t / "nexus/runs" / self.rid() / "run.json").read_text())["by"], "codex")

    def test_newer_ides_skip_the_handshake(self):
        d = self.rpc("server/discover", True)["result"]; self.assertEqual(d["resultType"], "complete"); self.assertEqual(d["supportedVersions"], ["2026-07-28"])
        self.assertEqual(self.rpc("tools/list", True)["result"]["cacheScope"], "private")
        self.assertIn("VIEW OF opus", self.call("ask", True, project=str(self.repo), who=["opus"], question="ok?"))
        self.assertEqual(self.rpc("tools/list", "2031-01-01")["error"]["code"], -32022)

    def test_three_models_give_separate_opinions(self):
        text = self.ask(["opus", "carbon", "astra"])
        for who, model in (("OPUS", "opus"), ("CARBON", "gemini-4-carbon-high"), ("ASTRA", "gpt-6.3-astra")): self.assertIn(f"FROM {who}\nVIEW OF {model}", text)
        self.assertEqual(len(self.calls("ask")), 3)

    def test_a_backup_answers_and_says_so(self):
        self.cfg(plans=[], out=["claude"]); text = self.ask(["opus"]); self.assertIn("FROM SOL", text); self.assertNotIn("FROM OPUS", text)

    def test_unsaved_work_is_seen_but_secrets_are_not_and_nothing_of_yours_moves(self):
        (self.repo / "a").write_text("changed\n"); (self.repo / "new.py").write_text("x"); (self.repo / ".env").write_text("KEY=1"); (self.repo / "big.bin").write_bytes(b"0" * 1_100_000)
        before = self.git("status", "--porcelain"), self.git("rev-parse", "HEAD"), self.git("branch", "--list")
        text = self.ask(["opus"]); self.assertIn("sees: a new.py.", text); self.assertIn("2 new files left out", text)
        self.assertEqual((self.git("status", "--porcelain"), self.git("rev-parse", "HEAD"), self.git("branch", "--list")), before)

    def test_another_model_builds_and_the_change_can_be_brought_in(self):
        (self.repo / "a").write_text("unsaved edit\n")
        text = self.call("build", project=str(self.repo), task="make one.txt", who=["luna"], files=["one.txt"], check="test -f one.txt")
        self.assertFalse((self.repo / "one.txt").exists()); self.assertEqual(self.models("build"), ["gpt-6-luna"]); self.assertEqual(self.models("review"), ["opus"])
        command = text.split("Keep: ")[1].splitlines()[0]; subprocess.run(command, shell=True, cwd=self.repo, check=True)
        self.assertEqual((self.repo / "one.txt").read_text(), "good\n"); self.assertEqual((self.repo / "a").read_text(), "unsaved edit\n")

    def test_an_orchestration_pauses_for_the_plan_then_continues(self):
        self.env["NEXUS_WAIT"] = "3"; text = self.call("run", project=str(self.repo), orchestration="astra-opus-helium", goal="two files")
        rid = self.rid(); end = time.time() + 30
        while "is paused" not in text and time.time() < end: text = self.call("check", run=rid)
        self.assertIn("THE PLAN", text); self.assertIn("wait for their yes", text); self.assertEqual(self.calls("build"), [])
        text = self.call("continue", run=rid, note="yes, go")
        while "still going" in text and time.time() < end: text = self.call("check", run=rid)
        self.assertIn(f"nexus/{rid}", text); self.assertEqual(self.files(f"nexus/{rid}"), {"a", "one.txt", "two.txt"})

    def test_an_ide_can_never_choose_land(self):
        text = self.call("run", project=str(self.repo), orchestration="astra-opus-helium", goal="x", freedom="land"); self.assertTrue(self.bad); self.assertIn("Only the person", text)

    def test_slow_work_answers_early_and_outlives_the_ide(self):
        self.cfg(plans=[], slow=3); self.open(NEXUS_WAIT="1"); start = time.time(); text = self.ask(["opus"]); self.assertLess(time.time() - start, 2.8); self.assertIn("still going", text)
        rid = self.rid(); self.server.kill(); self.server.wait(); self.server.stdin.close(); self.server.stdout.close(); self.server = None      # the IDE is closed
        time.sleep(4); self.assertIn("VIEW OF opus", self.call("check", run=rid))

    def test_a_worker_cannot_start_nexus_again(self):
        self.assertIn("inside: 1", self.ask(["opus"])); self.server.stdin.close(); self.server.wait(); self.server.stdout.close()
        self.open(NEXUS_INSIDE="1"); self.assertEqual(self.rpc("tools/list")["result"]["tools"], []); self.ask(["opus"]); self.assertTrue(self.bad)

    def test_limits_on_what_ides_start(self):
        path = self.book / "models.toml"; path.write_text(path.read_text().replace("per_day  = 30", "per_day  = 1")); self.ask(["opus"]); self.assertFalse(self.bad)
        self.assertIn("today's limit of 1", self.ask(["opus"])); self.assertTrue(self.bad); self.assertEqual(len(self.calls("ask")), 1)

    def test_only_so_many_at_once(self):
        path = self.book / "models.toml"; path.write_text(path.read_text().replace("at_once  = 3", "at_once  = 1")); self.cfg(plans=[], slow=3); self.open(NEXUS_WAIT="0.5")
        self.ask(["opus"]); self.assertIn("already going", self.ask(["opus"])); time.sleep(4)

    def test_bad_places_are_refused(self):
        for p in ("relative", "/nowhere/at/all", str(self.t / "home"), str(self.t / "nexus/runs")):
            (self.t / "nexus/runs").mkdir(parents=True, exist_ok=True); self.call("ask", project=p, who=["opus"], question="x"); self.assertTrue(self.bad, p)
        self.assertFalse((self.box / "log").exists())

    def test_connect_adds_nexus_everywhere_and_keeps_what_was_there(self):
        home = self.t / "home"; (home / ".cursor").mkdir(); (home / ".gemini").mkdir(); mine = {"mcpServers": {"github": {"command": "gh"}}, "other": 1}
        (home / ".cursor/mcp.json").write_text(json.dumps(mine)); self.assertEqual(self.nexus("connect", "--dry-run"), 0); self.assertFalse((self.box / "mcp").exists())
        self.assertEqual(json.loads((home / ".cursor/mcp.json").read_text()), mine); self.assertEqual(self.nexus("connect"), 0, self.out); self.assertEqual(self.nexus("connect"), 0)
        got = json.loads((home / ".cursor/mcp.json").read_text()); self.assertEqual(got["mcpServers"]["github"], {"command": "gh"}); self.assertEqual(got["other"], 1); self.assertIn("core/tool.py", got["mcpServers"]["nexus"]["args"][0])
        self.assertIn("nexus", json.loads((home / ".gemini/config/mcp_config.json").read_text())["mcpServers"]); self.assertEqual(json.loads((home / ".cursor/mcp.json.before-nexus").read_text()), mine)
        log = (self.box / "mcp").read_text(); self.assertIn("claude mcp add --scope user nexus -- ", log); self.assertIn("codex mcp add nexus -- ", log)
        self.nexus("connect", "--remove"); self.assertEqual(json.loads((home / ".cursor/mcp.json").read_text()), mine)

    def test_connect_leaves_settings_it_cannot_read_alone(self):
        home = self.t / "home"; (home / ".cursor").mkdir(); (home / ".cursor/mcp.json").write_text("{ // my notes\n}"); self.nexus("connect")
        self.assertIn("left alone", self.out); self.assertEqual((home / ".cursor/mcp.json").read_text(), "{ // my notes\n}")


for name in [n for n in dir(base.Engine) if n.startswith("test_")]: setattr(Tool, name, None)      # those run in test_engine.py


def load_tests(loader, tests, pattern):
    return loader.loadTestsFromTestCase(Tool)


if __name__ == "__main__":
    unittest.main()
