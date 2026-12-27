"""ideMark2 core: sizer, map verify, scheduler, plan check, witness, adapters, receipts, host generation."""
import copy, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "scripts"))
from mark3lib import dispatch, gitcopy, hostgen, mapcheck, metrics, plan_check, receipts, schemas, sizer, witness  # noqa: E402
from mark3lib.adapters import HOSTS, claude, codex  # noqa: E402
from mark3lib.store import Store  # noqa: E402

HOST_MANIFEST = (ROOT.parents[2] / "AgentNexus/core/hosts/manifest.toml" if ROOT.name == "Mark3" else ROOT / "hosts/manifest.toml")
FIX = HERE / "fixtures" / "mark3"
CODEX_FIXTURE = (ROOT.parent / "simpleIDE" if ROOT.name == "Mark3" else ROOT / "simpleIDE") / "tests" / "host_fixtures" / "codex-0.167.0-alpha.3.2" / "exec.jsonl"


def brief(**o):
    b = json.loads((FIX / "brief-valid.json").read_text()); b.update(o); return b


def make_repo(files=None):
    d = Path(tempfile.mkdtemp(prefix="m3test-"))
    run = lambda *a: subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True)
    run("init", "-q")
    for p, t in (files or {"src/api/export.py": "def export_csv():\n    return 1\n", "tests/test_x.py": "pass\n"}).items():
        (d / p).parent.mkdir(parents=True, exist_ok=True); (d / p).write_text(t)
    run("add", "."); run("commit", "-q", "-m", "base")
    return d, run


class Sizer(unittest.TestCase):
    def test_flags_win(self): self.assertEqual(sizer.pre_size("x", "LARGE"), ("LARGE", True))
    def test_named_files_small(self): self.assertEqual(sizer.pre_size("fix src/a.py and src/b.py"), ("SMALL", False))
    def test_unnamed_needs_scout(self): self.assertEqual(sizer.pre_size("make export faster"), ("MEDIUM", True))
    def test_three_named_files_scout(self): self.assertEqual(sizer.pre_size("edit a.py b.py c.py"), ("MEDIUM", True))

    def test_final_size(self):
        m = json.loads((FIX / "scoutmap-valid.json").read_text())
        self.assertEqual(sizer.final_size(m), "SMALL")
        m["risk_flags"] = ["persistence"]; self.assertEqual(sizer.final_size(m), "MEDIUM")
        m["risk_flags"] = []; m["touch_candidates"] = [{"file": f"d{i}/f.py", "confidence": 0.9, "evidence": "E1"} for i in range(3)]
        self.assertEqual(sizer.final_size(m), "LARGE")        # three top-level folders

    def test_route_team_needs_disjoint_writes(self):
        a, b = brief(brief_id="a"), brief(brief_id="b", FILES={"read": ["z.py"], "write": ["z.py"]})
        self.assertEqual(sizer.route("LARGE", [a, b]), "team")
        self.assertEqual(sizer.route("LARGE", [a, brief(brief_id="c")]), "scouted")
        self.assertEqual(sizer.route("SMALL", [a]), "solo")


class MapCheck(unittest.TestCase):
    def setUp(self):
        self.repo, _ = make_repo({"src/api/export.py": "def export_csv():\n    return 1\n", "src/cli.py": "x = 'export_csv'\n", "tests/test_x.py": "pass\n"})
        self.m = json.loads((FIX / "scoutmap-valid.json").read_text())
        self.m["callers"][0]["command"] = "rg -n --no-heading export_csv src"; self.m["callers"][0]["count"] = 2
        self.m["entry_points"][0]["line"] = 1; self.m["tests"][0]["file"] = "tests/test_x.py"

    def test_honest_map_ok_with_missed_string_wiring(self):
        rep = mapcheck.verify(self.m, self.repo)
        self.assertEqual(rep["drift"], [])
        self.assertIn("src/cli.py", rep["missed"])            # quoted-string wiring found by the independent sweep

    def test_wrong_count_is_drift(self):
        self.m["callers"][0]["count"] = 9
        self.assertEqual(mapcheck.verify(self.m, self.repo)["drift"][0]["actual"], 2)

    def test_wrong_line_is_drift(self):
        self.m["entry_points"][0]["line"] = 50
        self.assertIn("E1", mapcheck.verify(self.m, self.repo)["drift"])

    def test_only_rg_or_grep_no_shell(self):
        for bad in ("cat /etc/passwd", "rg --pre sh x", "rg x; rm -rf /", "rg x ../other", "rg x ~/.ssh"):
            self.assertRaises(ValueError, mapcheck.argv_for, bad)

    def test_stale_when_mapped_file_changed(self):
        self.assertTrue(mapcheck.verify(self.m, self.repo, head="zzz", changed_since=["src/api/export.py"])["stale"])

    def test_missing_test_file_is_broken(self):
        self.m["tests"][0]["file"] = "tests/nope.py"
        rep = mapcheck.verify(self.m, self.repo); self.assertEqual(mapcheck.exit_code(rep), 2)


class Scheduler(unittest.TestCase):
    def setUp(self):
        self.s = Store(":memory:"); self.s.add_task("t", "/r", "g", "LARGE")

    def add(self, i, role="worker", needs=(), write=None, tokens=1000):
        w = [f"f{i}.py"] if write is None else write
        b = brief(brief_id=f"t.{i}", task_id="t", role=role, needs=list(needs), FILES={"read": w, "write": [] if role in ("scout", "reviewer") else w})
        b["budget"]["tokens"] = tokens; self.s.add_brief(b, "h")

    def test_dependencies_gate_ready(self):
        self.add("a"); self.add("b", needs=["t.a"])
        self.assertEqual(self.s.tick(), ["t.a"])
        self.s.move("t.a", "running"); self.s.move("t.a", "collected"); self.s.move("t.a", "checking"); self.s.move("t.a", "passed")
        self.assertEqual(self.s.tick(), ["t.b"])

    def test_two_writers_third_slot_read_only(self):
        for i in "abc": self.add(i)
        self.add("r", role="reviewer")
        leased = self.s.tick()
        self.assertEqual(sorted(leased), ["t.a", "t.b", "t.r"])     # third writer waits; reviewer takes the last slot

    def test_token_budget_blocks_start(self):
        self.add("a", tokens=5000)
        self.assertEqual(self.s.tick(tokens_left={"t": 4000}), [])
        self.assertEqual(self.s.tick(tokens_left={"t": 6000}), ["t.a"])

    def test_illegal_transition_refused(self):
        self.add("a")
        with self.assertRaises(ValueError): self.s.move("t.a", "passed")

    def test_dead_lease_returns_to_ready_without_spending_a_round(self):
        self.add("a"); self.s.tick(pid=99999)
        self.s.reclaim(alive=lambda pid: False)
        n = self.s.node("t.a"); self.assertEqual((n["state"], n["round"]), ("ready", 0))

    def test_two_repair_rounds_then_needs_you(self):
        self.add("a"); self.s.tick()
        for _ in range(3):
            self.s.move("t.a", "running"); self.s.move("t.a", "collected"); self.s.move("t.a", "checking"); self.s.move("t.a", "failed")
            self.s.fail("t.a")
            if self.s.node("t.a")["state"] == "ready": self.s.tick()
        self.assertEqual((self.s.node("t.a")["state"], self.s.node("t.a")["round"]), ("needs-you", 2))

    def test_broken_never_retried(self):
        self.add("a"); self.s.tick()
        for st in ("running", "collected", "checking", "broken", "needs-you"): self.s.move("t.a", st)
        with self.assertRaises(ValueError): self.s.move("t.a", "ready")

    def test_every_change_leaves_an_event(self):
        self.add("a"); self.s.tick()
        kinds = [r["kind"] for r in self.s.db.execute("SELECT kind FROM events")]
        self.assertIn("queued->ready", kinds); self.assertIn("ready->leased", kinds)


class PlanAndWitness(unittest.TestCase):
    def setUp(self):
        self.repo, self.run = make_repo()
        self.base = gitcopy.git(self.repo, "rev-parse", "--short", "HEAD")
        self.check = {"id": "C1-ok", "command": "PYTHONPATH=. python3 acceptance/t/test_c.py", "expect_fail": "NEEDS_FEATURE", "kind": "new-behaviour",
                      "files": [{"path": "acceptance/t/test_c.py", "content": "import sys\nfrom src.api import export\nsys.exit(0 if hasattr(export, 'stream') else (print('NEEDS_FEATURE') or 1))\n"}]}

    def test_good_check_proves(self): self.assertEqual(plan_check.prove(self.repo, self.base, self.check), (True, "ok"))

    def test_non_discriminating(self):
        self.check["files"][0]["content"] = "print('always passes')\n"
        self.assertIn("NON-DISCRIMINATING", plan_check.prove(self.repo, self.base, self.check)[1])

    def test_wrong_reason(self):
        self.check["expect_fail"] = "SOMETHING_ELSE"
        self.assertIn("WRONG-REASON", plan_check.prove(self.repo, self.base, self.check)[1])

    def test_syntax_error_is_broken_not_fail(self):      # the 63,413-token lesson
        self.check["files"][0]["content"] = "def (:\n"
        self.assertIn("BROKEN", plan_check.prove(self.repo, self.base, self.check)[1])

    def test_missing_command_is_broken(self):
        self.check["command"] = "definitely-not-a-command-xyz"
        self.assertIn("BROKEN", plan_check.prove(self.repo, self.base, self.check)[1])

    def test_refactor_must_pass_before(self):
        self.check["kind"] = "refactor"
        self.assertIn("refactor", plan_check.prove(self.repo, self.base, self.check)[1])

    def full_plan(self, done="check:C1-ok"):
        b = brief(brief_id="t.w1", task_id="t", base_commit=self.base, DONE_WHEN=[done], FILES={"read": ["src/api/export.py"], "write": ["src/api/export.py"]})
        return {"schema": "mark3.plan/1", "task_id": "t", "route": "scouted", "question": "", "checks": [self.check], "briefs": [b]}

    def test_unknown_check_id_refused(self):
        self.assertEqual(plan_check.run(self.repo, self.full_plan("check:NOPE"), "t", self.base, freeze=False)[0], 1)

    def test_freeze_commits_acceptance_alone_then_witness_pass_and_tamper(self):
        code, msgs, frozen = plan_check.run(self.repo, self.full_plan(), "t", self.base)
        self.assertEqual((code, msgs), (0, ["ok"]))
        self.assertEqual(gitcopy.git(self.repo, "show", "--name-only", "--format=", frozen).splitlines(), ["acceptance/t/test_c.py"])
        # a good candidate
        (self.repo / "src/api/export.py").write_text("def export_csv():\n    return 1\ndef stream():\n    pass\n")
        self.run("commit", "-q", "-am", "feature"); good = gitcopy.git(self.repo, "rev-parse", "HEAD")
        v, _ = witness.verdict(self.repo, "t", frozen, good, [self.check["command"]]); self.assertEqual(v, "PASS")
        # a candidate that weakens the check is refused even though it would pass
        (self.repo / "acceptance/t/test_c.py").write_text("print('weakened')\n")
        self.run("commit", "-q", "-am", "weaken"); bad = gitcopy.git(self.repo, "rev-parse", "HEAD")
        v, why = witness.verdict(self.repo, "t", frozen, bad, [self.check["command"]])
        self.assertEqual(v, "FAIL"); self.assertIn("verifier changed", why)

    def test_conftest_change_refused(self):
        _, _, frozen = plan_check.run(self.repo, self.full_plan(), "t", self.base)
        (self.repo / "conftest.py").write_text("# sneaky\n"); self.run("add", "conftest.py"); self.run("commit", "-q", "-m", "c")
        v, why = witness.verdict(self.repo, "t", frozen, gitcopy.git(self.repo, "rev-parse", "HEAD"), [self.check["command"]])
        self.assertEqual(v, "FAIL")

    def test_failing_candidate_fails(self):
        _, _, frozen = plan_check.run(self.repo, self.full_plan(), "t", self.base)
        self.assertEqual(witness.verdict(self.repo, "t", frozen, frozen, [self.check["command"]])[0], "FAIL")


class Adapters(unittest.TestCase):
    def test_codex_fixture_usage(self):
        p = codex.parse(CODEX_FIXTURE.read_text())
        self.assertEqual(p["session_id"], "01a22408-91b4-7b50-ae0a-10069e37262d")
        self.assertEqual((p["usage"]["cache_read"], p["usage"]["input_uncached"], p["usage"]["output"]), (31232, 48180 - 31232, 43))
        self.assertIsNone(p["usage"]["cache_write"]); self.assertIsNone(p["model_observed"])
        self.assertEqual(p["reply"], "42")

    def test_claude_parse_and_missing_fields_null(self):
        j = json.dumps({"result": "{}", "session_id": "s1", "total_cost_usd": 0.01, "usage": {"input_tokens": 5, "output_tokens": 2},
                        "modelUsage": {"claude-sonnet-5-5": {}}})
        p = claude.parse(j)
        self.assertEqual((p["session_id"], p["model_observed"], p["usage"]["cache_read"]), ("s1", "claude-sonnet-5-5", None))

    def test_unparseable_output_gives_nulls_not_zeros(self):
        p = claude.parse("not json"); self.assertEqual(p["usage"], {})
        r = receipts.make(claude, p, host_version="1", binary_path="/b", model_requested="sonnet", prefix_sha256="0" * 64, exit_code=0, wall_seconds=1, stdout_path="x")
        self.assertTrue(all(r[f] is None for f in receipts.FIELDS))
        self.assertEqual(receipts.describe(receipts.total([r])["claude-input-excludes-cache"]), "unknown, 0 of 1 calls reported")

    def test_conventions_never_summed(self):
        a = receipts.make(claude, claude.parse(json.dumps({"usage": {"input_tokens": 1}})), host_version="1", binary_path="/b", model_requested="s", prefix_sha256="0" * 64, exit_code=0, wall_seconds=1, stdout_path="x")
        b = receipts.make(codex, codex.parse(CODEX_FIXTURE.read_text()), host_version="1", binary_path="/b", model_requested="s", prefix_sha256="0" * 64, exit_code=0, wall_seconds=1, stdout_path="x")
        self.assertEqual(len(receipts.total([a, b])), 2)

    def test_agy_never_skips_permissions_and_cursor_force_only_when_writing(self):
        a = HOSTS["agy"].command("agy", "flash", "p", "/w"); self.assertNotIn("--dangerously-skip-permissions", a)
        self.assertIn("--force", HOSTS["cursor"].command("agent", "", "p", "/w"))
        self.assertNotIn("--force", HOSTS["cursor"].command("agent", "", "p", "/w", readonly=True))

    def test_codex_resume_form(self):
        a = codex.command("codex", "", "-", "/w", resume="T1"); self.assertEqual(a[:4], ["codex", "exec", "resume", "T1"])


class Dispatch(unittest.TestCase):
    def setUp(self):
        self.repo, _ = make_repo(); self.m, _ = hostgen.load(HOST_MANIFEST)
        self.base = gitcopy.git(self.repo, "rev-parse", "--short", "HEAD")

    def test_invalid_brief_never_launches(self):
        called = []
        b = brief(base_commit=self.base, FILES={"read": ["acceptance/x.py"], "write": ["acceptance/x.py"]})
        with self.assertRaises(ValueError): dispatch.launch(b, self.m, self.repo, host="claude", out_dir=tempfile.mkdtemp(), runner=lambda *a, **k: called.append(1))
        self.assertEqual(called, [])

    def test_launch_writes_receipt_and_collect_commits(self):
        def fake(argv, cwd, **k):
            (Path(cwd) / "src/api/export.py").write_text("def export_csv():\n    return 2\n")
            return subprocess.CompletedProcess(argv, 0, json.dumps({"result": "{}", "session_id": "S", "usage": {"input_tokens": 3, "output_tokens": 4}, "modelUsage": {"m": {}}}), "")
        b = brief(base_commit=self.base)
        rec, parsed, work = dispatch.launch(b, self.m, self.repo, host="claude", out_dir=tempfile.mkdtemp(), runner=fake, binary_path="/bin/claude")
        self.assertEqual((rec["host"], rec["session_id"], rec["input_uncached"], rec["cache_read"]), ("claude", "S", 3, None))
        self.assertEqual(rec["prefix_sha256"], __import__("mark3lib.prompt", fromlist=["x"]).prefix_sha256("worker"))
        self.assertTrue(dispatch.collect(work, b["brief_id"]))
        self.assertIsNone(dispatch.collect(work, b["brief_id"]))      # nothing changed the second time

    def test_api_keys_removed_from_child_env(self):
        seen = {}
        def fake(argv, cwd, env, **k): seen.update(env); return subprocess.CompletedProcess(argv, 0, "{}", "")
        os.environ["OPENAI_API_KEY"] = "secret"
        try: dispatch.launch(brief(base_commit=self.base), self.m, self.repo, host="claude", out_dir=tempfile.mkdtemp(), runner=fake, binary_path="/b")
        finally: del os.environ["OPENAI_API_KEY"]
        self.assertNotIn("OPENAI_API_KEY", seen)

    def test_choose_skips_out_of_quota_and_unqualified_hosts(self):
        b = brief(host="auto")
        self.assertEqual(dispatch.choose(b, self.m, lambda h: "ok", lambda h: True), "claude")
        self.assertEqual(dispatch.choose(b, self.m, lambda h: "out" if h == "claude" else "ok", lambda h: True), "codex")
        self.assertIsNone(dispatch.choose(b, self.m, lambda h: "out", lambda h: True))
        self.assertEqual(dispatch.choose(brief(host="agy"), self.m, lambda h: "ok", lambda h: True), "agy")

    def test_prompt_prefix_is_stable_and_state_goes_last(self):
        from mark3lib import prompt
        a, b = prompt.assemble(brief(brief_id="x")), prompt.assemble(brief(brief_id="y"), "boom", 1)
        pre = prompt.prefix("worker").rstrip("\n")
        self.assertTrue(a.startswith(pre) and b.startswith(pre)); self.assertTrue(b.endswith("boom"))
        self.assertNotIn("t-2026", pre)


class HostGen(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        for p in ("hosts/manifest.toml", *(f"agents/ide/mark3/roles/{r}.md" for r in ("scout", "worker", "reviewer"))):
            (self.d / p).parent.mkdir(parents=True, exist_ok=True); (self.d / p).write_bytes((HOST_MANIFEST if p == "hosts/manifest.toml" else ROOT / p).read_bytes())

    def test_gen_then_check_clean_then_drift(self):
        self.assertTrue(hostgen.gen(self.d))
        self.assertEqual(hostgen.gen(self.d, check=True), [])
        (self.d / ".claude/agents/mark3-scout.md").write_text("tampered")
        self.assertEqual(hostgen.gen(self.d, check=True), [".claude/agents/mark3-scout.md"])

    def test_scout_is_cheap_and_readonly_everywhere(self):
        hostgen.gen(self.d)
        self.assertIn("model: haiku", (self.d / ".claude/agents/mark3-scout.md").read_text())
        self.assertNotIn("Edit", (self.d / ".claude/agents/mark3-scout.md").read_text().split("---")[1])
        self.assertIn('sandbox_mode = "read-only"', (self.d / ".codex/agents/mark3-scout.toml").read_text())
        self.assertIn("readonly: true", (self.d / ".cursor/agents/mark3-scout.md").read_text())

    def test_merge_keeps_foreign_settings(self):
        (self.d / ".claude").mkdir(); (self.d / ".claude/settings.json").write_text(json.dumps({"permissions": {"deny": ["Bash(rm -rf:*)"]}, "model": "opus"}))
        hostgen.gen(self.d); s = json.loads((self.d / ".claude/settings.json").read_text())
        self.assertIn("Bash(rm -rf:*)", s["permissions"]["deny"]); self.assertIn("Write(acceptance/**)", s["permissions"]["deny"]); self.assertEqual(s["model"], "opus")
        hostgen.gen(self.d); self.assertEqual(json.loads((self.d / ".claude/settings.json").read_text()), s)    # idempotent

    def test_protect_hook_blocks_acceptance_and_allows_src(self):
        hostgen.gen(self.d); hook = self.d / "agents/ide/mark3/hooks/protect.py"
        run = lambda p: subprocess.run([sys.executable, str(hook)], input=json.dumps({"tool_input": {"file_path": p}}), text=True, capture_output=True,
                                       env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.d)})
        self.assertEqual(run(str(self.d / "acceptance/t/x.py")).returncode, 2)
        self.assertEqual(run(".mark3/tasks/a.json").returncode, 2)
        self.assertEqual(run("src/a.py").returncode, 0)

    def test_broken_hook_reported_not_silent(self):
        hostgen.gen(self.d); (self.d / "agents/ide/mark3/hooks/protect.py").write_text("def (:\n")
        out = hostgen.gen(self.d, check=True); self.assertTrue(any("BROKEN" in x for x in out))


class Metrics(unittest.TestCase):
    def test_scout_scores_and_cache_flag(self):
        m = json.loads((FIX / "scoutmap-valid.json").read_text())
        self.assertEqual(metrics.scout_scores(m, ["src/api/export.py", "acceptance/t/x.py"]), {"precision": 1.0, "recall": 1.0})
        self.assertEqual(metrics.scout_scores(m, ["other.py"])["recall"], 0.0)
        r = json.loads((FIX / "receipt-valid.json").read_text()); r2 = dict(r, cache_read=0); r1 = dict(r, cache_read=0)
        self.assertEqual(metrics.cache_flags([r1, r2]), [r["prefix_sha256"]])


if __name__ == "__main__":
    unittest.main()


class Qualify(unittest.TestCase):
    def test_probe_records_observed_and_unobserved(self):
        from mark3lib import qualify
        manifest, _ = hostgen.load(HOST_MANIFEST)
        calls = []
        def fake(argv, **k):
            calls.append(argv)
            if "--version" in argv: return subprocess.CompletedProcess(argv, 0, "9.9.9\n", "")
            return subprocess.CompletedProcess(argv, 0, json.dumps({"result": '{"ok": true}', "session_id": "S", "usage": {"input_tokens": 4, "output_tokens": 2}}), "")
        rep, code = qualify.probe("claude", manifest, runner=fake, binary="/bin/claude")
        self.assertEqual((rep["version"], rep["session_id"], rep["resume_works"], rep["model_observed"]), ("9.9.9", "OBSERVED", "OBSERVED", "UNOBSERVED"))
        self.assertEqual(rep["usage_fields"]["cache_read"], "UNOBSERVED"); self.assertEqual(code, 1)       # model never reported -> not fully qualified
        self.assertIn("--resume", calls[-1])

    def test_missing_binary(self):
        from mark3lib import qualify
        manifest, _ = hostgen.load(HOST_MANIFEST)
        self.assertEqual(qualify.probe("cursor", manifest, binary=None)[1] if __import__("shutil").which("agent") is None else 127, 127)
