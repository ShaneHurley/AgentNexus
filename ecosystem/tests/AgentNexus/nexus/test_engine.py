"""The whole engine with stand-ins for codex, claude and agy. No real model is called."""
import json, os, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "AgentNexus"
FAKE = r'''#!%s
import fcntl, json, os, re, sys, time
tool, box = os.path.basename(sys.argv[0]), os.environ["FAKE"]
a = sys.argv[1:]
if tool == "codex" and a[:1] == ["app-server"]:
    for line in sys.stdin:
        m = json.loads(line); i = m.get("id")
        if i == 3: r = {"rateLimits": {"primary": {"usedPercent": 100 if os.path.exists(box + "/codex_used_up") else 5, "windowDurationMins": 300}, "secondary": {"usedPercent": 5, "windowDurationMins": 10080}}}
        else: r = {}
        if i: print(json.dumps({"id": i, "result": r}), flush=True)
    sys.exit()
if a[:1] == ["mcp"]: open(box + "/mcp", "a").write(tool + " " + " ".join(a) + "\n"); sys.exit()
if a[:1] == ["usage"]:
    print(json.dumps({"command": {"data": {"groups": [{"name": "Gemini Models", "buckets": [{"window": "5h", "remaining_fraction": .9}, {"window": "weekly", "remaining_fraction": .9}]}]}}})); sys.exit()
model = a[a.index("--model") + 1] if "--model" in a else a[a.index("-m") + 1]
prompt = a[a.index("-p") + 1] if tool == "agy" else a[-1] if tool == "agent" else sys.stdin.read()
cfg = json.load(open(box + "/cfg.json")); start = time.time()
kind = ("hello" if prompt.startswith("This is a connection test") else "ask" if prompt.startswith("Another AI agent") else "lookup" if "\nQUESTION\n" in prompt else "review" if prompt.startswith("Review this change") else "build" if prompt.startswith("Finish this job") else
        "plan" if prompt.startswith("Plan how") else "critique" if prompt.startswith("Find what is wrong") else "replan")
def log(**k):
    with open(box + "/log", "a") as f: fcntl.flock(f, 2); f.write(json.dumps({"tool": tool, "model": model, "kind": kind, "start": start, "end": time.time(), "prompt": prompt, **k}) + "\n")
def say(text, bad=False):
    log(bad=bad)
    if tool == "codex":
        print(json.dumps({"type": "turn.failed", "error": {"message": text}}) if bad else json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": text}}))
        if not bad: print(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 100, "output_tokens": 10}}))
    else: print(json.dumps({"is_error": bad, "result": text, "usage": {"input_tokens": 100, "output_tokens": 10}}))
    sys.exit(1 if bad else 0)
if model in cfg.get("unknown", []): say("model %%s is not recognized as a known model" %% model, True)
time.sleep(cfg.get("slow", 0))
if kind == "build" and "calc.py" not in prompt:
    name = re.search(r"make (\w+)\.txt", prompt).group(1)
    if tool in cfg.get("dies_midway", []): open("half_" + name, "w").write("x"); os.rename("half_" + name, name + ".half"); say("You have hit your usage limit.", True)
if tool in cfg.get("out", []): say("You have hit your usage limit.", True)
if kind == "hello": say("HELLO")
if kind == "build" and "calc.py" in prompt: open("calc.py", "w").write("def add(a, b):\n    return a %%s b\n" %% ("*" if cfg.get("wrong") else "+")); say("fixed")
if kind == "replan": 
    n = sum(1 for l in open(box + "/log") if json.loads(l)["kind"] == "replan") if os.path.exists(box + "/log") else 0
    plans = cfg["plans"]; say("Here is the plan:\n" + json.dumps({"question": "", "jobs": plans[min(n, len(plans) - 1)]}))
if kind == "build":
    if cfg.get("asks") and "LOOK UP:" in prompt and "RESEARCHERS FOUND" not in prompt: say("LOOK UP: where is the price table?")
    word = "bad" if model in cfg.get("sloppy", []) and "NOT GOOD ENOUGH" not in prompt else "good"
    open(name + ".txt", "w").write(word + "\n")
    for f in cfg.get("also_writes", []): open(f, "w").write("x")
    if os.path.exists(name + ".half"): os.remove(name + ".half"); log(note="found half")
    say("made it")
if kind == "review": say(json.dumps({"problems": [{"serious": True, "where": "x:1", "problem": "it says bad"}] if "+bad" in prompt else []}))
if kind == "ask": say("VIEW OF %%s. sees: %%s. inside: %%s" %% (model, " ".join(sorted(f for f in os.listdir(".") if f != ".git")), os.environ.get("NEXUS_INSIDE")))
say({"plan": "PLAN BY " + model, "critique": "CRITIC " + model, "lookup": "prices.py:4 has it"}[kind])
''' % sys.executable
job = lambda name, **k: {"id": name, "task": f"make {name}.txt", "writes": [f"{name}.txt"], "needs": [], "check": f"test -f {name}.txt", "tests": [], **k}


class Engine(unittest.TestCase):
    def setUp(self):
        t = Path(tempfile.mkdtemp(prefix="nx-")); self.t, self.box, self.repo = t, t / "box", t / "repo"
        for d in (self.box, self.repo, t / "bin", t / "home"): d.mkdir()
        for n in ("codex", "claude", "agy", "agent"): (t / "bin" / n).write_text(FAKE); (t / "bin" / n).chmod(0o755)
        self.env = {**os.environ, "HOME": str(t / "home"), "PATH": f"{t / 'bin'}:{os.environ['PATH']}", "FAKE": str(self.box), "NEXUS_HOME": str(t / "nexus"), "PYTHONDONTWRITEBYTECODE": "1"}
        self.book = t / "book"; shutil.copytree(ROOT.parent / "Orchstrations", self.book); self.env["NEXUS_BOOK"] = str(self.book)     # never write in the real folder
        self.git("init", "-q"); self.git("config", "user.email", "t@t"); self.git("config", "user.name", "t")
        (self.repo / "a").write_text("a\n"); self.git("add", "."); self.git("commit", "-qm", "base"); self.base = self.git("rev-parse", "HEAD")
        self.cfg(plans=[[job("one"), job("two")]])

    def git(self, *a): return subprocess.run(["git", "-C", str(self.repo), *a], check=True, capture_output=True, text=True, env=getattr(self, "env", None)).stdout.strip()
    def cfg(self, **k): self.box.joinpath("cfg.json").write_text(json.dumps(k))
    def nexus(self, *a):
        r = subprocess.run([sys.executable, str(ROOT / "core/nexus.py"), *a], cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=120)
        self.out = r.stdout + r.stderr; return r.returncode
    def run_it(self, freedom="build"): return self.nexus("run", "astra-opus-helium", "make two files", "--freedom", freedom)
    def calls(self, kind=None): return [c for c in map(json.loads, (self.box / "log").read_text().splitlines()) if "note" not in c and (not kind or c["kind"] == kind)]
    def models(self, kind): return [c["model"] for c in self.calls(kind) if not c["bad"]]
    def rid(self): return sorted(p.name for p in (self.t / "nexus/runs").iterdir())[-1]
    def files(self, ref): return set(self.git("ls-tree", "--name-only", ref).split())

    def test_your_flow_runs_start_to_finish(self):
        self.assertEqual(self.run_it(), 0, self.out)
        self.assertEqual(self.models("plan"), ["gpt-6.3-astra"]); self.assertEqual(set(self.models("critique")), {"opus", "gemini-4-carbon-high"})
        self.assertEqual(self.models("replan"), ["gpt-6.3-astra"]); self.assertEqual(self.models("build"), ["gemini-helium-high"] * 2); self.assertEqual(self.models("review"), ["gemini-4-carbon-high"] * 2)
        self.assertIn("PLAN BY gpt-6.3-astra", self.calls("critique")[0]["prompt"]); final = self.calls("replan")[0]["prompt"]
        self.assertIn("CRITIC opus", final); self.assertIn("OPINION 2", final)
        self.assertEqual(self.files(f"nexus/{self.rid()}"), {"a", "one.txt", "two.txt"})
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base); self.assertEqual(self.git("status", "--porcelain"), "")      # your branch is untouched
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)

    def test_switches_company_when_one_runs_out_and_stops_asking_it(self):
        self.cfg(plans=[[job("one"), job("two")]], out=["codex"])
        self.assertEqual(self.run_it(), 0, self.out)
        self.assertEqual(self.models("plan"), ["opus"]); self.assertEqual(len([c for c in self.calls() if c["tool"] == "codex"]), 1)   # asked once, then left alone

    def test_builder_dies_midway_and_another_company_finishes_its_files(self):
        self.cfg(plans=[[job("one")]], dies_midway=["agy"])
        self.assertEqual(self.run_it(), 0, self.out)
        self.assertEqual(self.models("build"), ["gpt-6-luna"]); self.assertIn("found half", (self.box / "log").read_text())
        self.assertNotIn("gemini-4-carbon-high", self.models("review"))                                    # Carbon shares Helium's wallet, so it is out too

    def test_everyone_out_pauses_and_go_carries_on(self):
        self.cfg(plans=[[job("one")]], out=["codex", "claude", "agy"])
        self.assertEqual(self.limited("minutes = 240", "minutes = 1"), 3, self.out); self.assertIn("Nothing is lost", self.out)
        self.cfg(plans=[[job("one")]]); self.assertEqual(self.nexus("go", self.rid(), "--freedom", "build"), 0, self.out)

    def limited(self, old, new, freedom="build"):
        """Run a changed copy of the orchestration under another name."""
        path = self.book / "zz-test.toml"; text = (ROOT.parent / "Orchstrations/astra-opus-helium.toml").read_text(); self.assertIn(old, re.sub(" +", " ", text))
        path.write_text(re.sub(re.escape(old).replace(r"\ ", " +"), new, text))
        return self.nexus("run", "zz-test", "make files", "--freedom", freedom)

    def test_call_limit_pauses_and_finished_steps_are_not_paid_for_twice(self):
        self.assertEqual(self.limited("calls = 40", "calls = 5"), 3, self.out); self.assertIn("limit of 5 calls", self.out)
        info = self.t / "nexus/runs" / self.rid() / "run.json"; d = json.loads(info.read_text()); d["book"]["limits"]["calls"] = 40; info.write_text(json.dumps(d))
        self.assertEqual(self.nexus("go", self.rid()), 0, self.out); self.assertEqual(len(self.models("plan")), 1); self.assertEqual(len(self.models("replan")), 1)

    def test_a_critic_who_already_answered_is_not_asked_again(self):
        self.assertEqual(self.limited("calls = 40", "calls = 2"), 3, self.out); self.assertEqual(len(self.models("critique")), 1)
        info = self.t / "nexus/runs" / self.rid() / "run.json"; d = json.loads(info.read_text()); d["book"]["limits"]["calls"] = 40; info.write_text(json.dumps(d))
        self.assertEqual(self.nexus("go", self.rid()), 0, self.out); self.assertEqual(len(self.models("critique")), 2)

    def test_freedom_plan_pauses_once_before_building(self):
        self.assertEqual(self.run_it("plan"), 3); self.assertEqual(self.calls("build"), []); self.assertIn("Paused before build", self.out)
        self.assertEqual(self.nexus("go", self.rid(), "--say", "keep it tiny"), 0, self.out); self.assertEqual(len(self.models("build")), 2)

    def test_freedom_watch_pauses_before_every_step(self):
        self.assertEqual(self.run_it("watch"), 3); self.assertFalse((self.box / "log").exists())
        for _ in range(3): self.assertEqual(self.nexus("go", self.rid()), 3, self.out)
        self.assertEqual(self.nexus("go", self.rid()), 0, self.out)

    def test_freedom_land_moves_your_branch_only_when_proved(self):
        self.assertEqual(self.run_it("land"), 0, self.out); self.assertEqual(self.files("HEAD"), {"a", "one.txt", "two.txt"})

    def test_land_refuses_a_piece_with_no_test(self):
        self.cfg(plans=[[job("one", check="")]]); self.assertEqual(self.run_it("land"), 0, self.out)
        self.assertIn("Not landed", self.out); self.assertEqual(self.git("rev-parse", "HEAD"), self.base)

    def test_an_agent_can_send_a_cheaper_model_for_a_fact(self):
        self.cfg(plans=[[job("one")]], asks=True); self.assertEqual(self.run_it(), 0, self.out)
        self.assertEqual(self.models("lookup"), ["haiku"]); self.assertIn("prices.py:4", self.calls("build")[-1]["prompt"])

    def test_a_test_that_already_passes_is_sent_back_to_the_planner(self):
        self.cfg(plans=[[job("one", check="true")], [job("one")]]); self.assertEqual(self.run_it(), 0, self.out)
        self.assertEqual(len(self.models("replan")), 2); self.assertIn("already passes", self.calls("replan")[1]["prompt"])

    def test_a_serious_review_sends_it_to_the_harder_model(self):
        self.cfg(plans=[[job("one")]], sloppy=["gemini-helium-high"]); self.assertEqual(self.run_it(), 0, self.out)
        self.assertEqual(self.models("build"), ["gemini-helium-high", "gpt-6.2-sol"]); self.assertEqual(self.git("show", f"nexus/{self.rid()}:one.txt"), "good")

    def test_changing_files_outside_the_list_is_refused(self):
        self.cfg(plans=[[job("one")]], also_writes=["sneaky"]); self.assertEqual(self.run_it(), 3, self.out)
        self.assertIn("outside your list", self.out); self.assertEqual(self.models("review"), [])

    def test_pieces_overlap_in_time_except_where_a_program_allows_one(self):
        self.cfg(plans=[[job("one"), job("two"), job("three")]], slow=.6); self.assertEqual(self.run_it(), 0, self.out)
        overlap = lambda cs: any(a is not b and a["start"] < b["end"] and b["start"] < a["end"] for a in cs for b in cs)
        self.assertFalse(overlap([c for c in self.calls() if c["tool"] == "agy"])); self.assertTrue(overlap(self.calls("critique")))
        (self.box / "log").unlink(); self.cfg(plans=[[job("one"), job("two"), job("three")]], slow=.6, out=["agy"]); self.assertEqual(self.run_it(), 0, self.out)
        self.assertTrue(overlap([c for c in self.calls("build") if c["tool"] == "codex"]))

    def test_same_file_pieces_run_one_after_the_other(self):
        self.cfg(plans=[[job("one", writes=["one.txt", "two.txt"]), job("two", writes=["two.txt"])]], out=["agy"], slow=.3); self.assertEqual(self.run_it(), 0, self.out)
        a, b = sorted((c for c in self.calls("build") if not c["bad"]), key=lambda c: c["start"]); self.assertLessEqual(a["end"], b["start"])

    def test_the_self_test_passes_when_everything_works(self):
        self.assertEqual(self.nexus("test"), 0, self.out)
        answers, builds = self.out.split("RESULT")[1].split("  builds")
        for t in ("claude", "codex", "agy", "cursor"): self.assertRegex(answers, rf"{t} +works"); self.assertRegex(builds, rf"{t} +works    can edit files")
        self.assertIn("reviewed it", builds); self.assertEqual(len(self.calls()), 9); self.assertEqual(self.git("status", "--porcelain"), "")

    def test_the_self_test_names_what_is_broken(self):
        (self.box / "codex_used_up").write_text(""); self.cfg(out=["agent"]); self.assertEqual(self.nexus("test"), 1); answers, builds = self.out.split("RESULT")[1].split("  builds")
        self.assertRegex(answers, "codex +skipped  luna: used up for now"); self.assertRegex(answers, "cursor +FAILED"); self.assertRegex(answers, "claude +works"); self.assertRegex(builds, "cursor +not tried"); self.assertRegex(builds, "claude +works")
        self.cfg(wrong=True); self.assertEqual(self.nexus("test"), 1); self.assertRegex(self.out, "claude +FAILED"); self.assertEqual(self.nexus("keep-going", "--once"), 0); self.assertNotIn("carrying on", self.out)

    def test_real_error_messages_become_plain_reasons(self):
        for words, said in (("ActionRequiredError: Model unavailable on Free Free includes Grok 4.7, Grok 4.6, and Auto with fixed settings.", "your account doesn't include it"), ('agy: no output produced — a tool required the "command" permission that headless mode cannot prompt for, so it was auto-denied.', "was refused the command permission")):
            (self.t / "bin/claude").write_text(f"#!/bin/sh\ncat >/dev/null\nprintf '%s\\n' '{words}' >&2\nexit 1\n"); self.nexus("test"); self.assertIn(said, self.out)

    def test_antigravity_edits_in_its_sandbox_and_is_never_let_loose(self):
        sys.path.insert(0, str(ROOT / "core")); import callers
        w, r = (callers.command("agy", "agy", "m", None, "/w", write, "do it", 5)[0] for write in (True, False))
        self.assertIn("--mode=auto", w); self.assertIn("--mode=plan", r); self.assertIn("command(git push)", json.loads(w[w.index("--settings") + 1])["permissions"]["deny"])
        for a in (w, r): self.assertIn("--sandbox", a); self.assertNotIn("--dangerously-skip-permissions", a); self.assertTrue(a[-1].startswith("do it"))

    def test_an_unknown_model_name_tries_the_next_name(self):
        self.cfg(plans=[[job("one")]], unknown=["gpt-6.3-astra"]); self.assertEqual(self.run_it(), 0, self.out); self.assertEqual(self.models("plan"), ["gpt-6-astra"])

    def test_events_make_a_tree(self):
        self.run_it(); ev = [json.loads(l) for l in (self.t / "nexus/runs" / self.rid() / "events.jsonl").read_text().splitlines()]
        got = {(e["node"], e["part"], e["parent"]) for e in ev}
        self.assertLessEqual({("plan", "root", None), ("build", "trunk", None), ("build/one", "leaf", "build"), ("build/one/review", "root", "build/one")}, got)

    def test_a_broken_orchestration_is_explained_not_run(self):
        path = self.book / "zz-bad.toml"; path.write_text('[[step]]\nid="a"\nwho=["nobody"]\nsay="x"\nsees=["later"]\n')
        self.assertNotEqual(self.nexus("run", "zz-bad", "x"), 0); self.assertIn("nobody is not in models.toml", self.out); self.assertIn("later must be an earlier step", self.out)

    def test_unsaved_changes_stop_it_before_any_call(self):
        (self.repo / "loose").write_text("x"); self.assertNotEqual(self.run_it(), 0); self.assertIn("unsaved changes", self.out); self.assertFalse((self.box / "log").exists())


if __name__ == "__main__":
    unittest.main()
