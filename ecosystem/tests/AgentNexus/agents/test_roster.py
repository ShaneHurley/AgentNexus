"""Finding and running agents, with stand-ins for codex, claude, agy and cursor. No real model is called.

  python3 -B -m unittest discover -s tests/AgentNexus/agents        (from Newcoding)
"""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "AgentNexus"
FAKE = r'''#!%s
import json, os, re, sys
tool, box, a = os.path.basename(sys.argv[0]), os.path.dirname(os.path.realpath(sys.argv[0])), sys.argv[1:]
if tool == "codex" and a[:1] == ["app-server"]:
    for line in sys.stdin:
        m = json.loads(line); r = {"rateLimits": {"primary": {"usedPercent": 5, "windowDurationMins": 300}, "secondary": {"usedPercent": 5, "windowDurationMins": 10080}}} if m.get("id") == 3 else {}
        if m.get("id"): print(json.dumps({"id": m["id"], "result": r}), flush=True)
    sys.exit()
if a[:1] == ["usage"]: print(json.dumps({"command": {"data": {"groups": [{"name": "Gemini Models", "buckets": [{"window": "5h", "remaining_fraction": .9}, {"window": "weekly", "remaining_fraction": .9}]}]}}})); sys.exit()
model = a[a.index("--model") + 1] if "--model" in a else a[a.index("-m") + 1]
prompt = a[a.index("-p") + 1] if tool == "agy" else a[-1] if tool == "agent" else sys.stdin.read()
open(box + "/log", "a").write(json.dumps({"tool": tool, "model": model, "prompt": prompt, "files": sorted(f for f in os.listdir(".") if f != ".git")}) + "\n")
def say(text, bad=False):
    if tool == "codex": print(json.dumps({"type": "turn.failed", "error": {"message": text}} if bad else {"type": "item.completed", "item": {"type": "agent_message", "text": text}})); bad or print(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 100, "cached_input_tokens": 40, "output_tokens": 10}}))
    else: print(json.dumps({"is_error": bad, "result": text, "usage": {"input_tokens": 100, "output_tokens": 10}}))
    sys.exit(1 if bad else 0)
if os.path.exists(box + "/dies_" + tool) and prompt.startswith("Finish this job"): open("half.txt", "w").write("half\n"); say("You have hit your usage limit.", True)
if os.path.exists(box + "/out_" + tool): say("You have hit your usage limit.", True)
if os.path.exists(box + "/reply"): say(open(box + "/reply").read())
if os.path.exists(box + "/lazy_" + tool) and prompt.startswith("Finish this job"): say("I could not edit")
if "\nYOUR TEAM" in prompt and os.path.exists(box + "/send") and "TEAM SENT BACK" not in prompt: say(open(box + "/send").read())
if prompt.startswith("Finish this job"): open("made.txt", "w").write("good\n"); say("made it")
if prompt.startswith("Review this change"): say(json.dumps({"problems": []}))
if "\nINPUT\n" in prompt and os.path.exists(box + "/coder"):                  # play Daily Coder's roles with its own mock answers
    sys.path.insert(0, open(box + "/coder").read())
    from types import SimpleNamespace
    from daily_coder.providers.mock import MockProvider
    packet = json.JSONDecoder().raw_decode(prompt[prompt.index("\nINPUT\n") + 7:])[0]
    got = re.search(r"# Role: ([a-z_]+)", prompt)
    say("Sure:\n" + json.dumps({"output": MockProvider().invoke(SimpleNamespace(role=got[1] if got else "", input_packet=packet)).output}))
say("I am " + model)
''' % sys.executable
CARD = 'nexus = 1\nid = "%s"\nabout = "does a thing"  # keep me\n'


class Roster(unittest.TestCase):
    def setUp(self):
        t = Path(tempfile.mkdtemp(prefix="ros-")); self.addCleanup(shutil.rmtree, t, True); self.t, self.home, self.bin, self.repo = t, t / "agents", t / "bin", t / "repo"
        for d in (self.home, self.bin, self.repo, t / "home", t / "book"): d.mkdir()
        for n in ("codex", "claude", "agy", "agent"): (self.bin / n).write_text(FAKE); (self.bin / n).chmod(0o755)
        (t / "book/models.toml").write_text('''
[pool]
openai = { meter = "codex" }
[tool]
codex = { at_once = 4 }
[model]
opus = { tool = "claude", pool = "claude", ids = ["opus"] }
sol = { tool = "codex", pool = "openai", ids = ["gpt-sol"] }
carbon = { tool = "agy", pool = "gemini", ids = ["gem-carbon"] }
comp = { tool = "cursor", pool = "cursor", ids = ["composer"] }
empty = { tool = "agy", pool = "x", ids = [] }
[ide]
backups = ["opus", "sol"]
''')
        self.env = {**os.environ, "HOME": str(t / "home"), "PATH": f"{self.bin}:{os.environ['PATH']}", "NEXUS_HOME": str(t / "nexus"), "NEXUS_BOOK": str(t / "book"),
                    "NEXUS_AGENTS": str(self.home), "NEXUS_SKILLS": str(t / "skills"), "NEXUS_NO_LIBRARIAN": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        self.env.pop("NEXUS_INSIDE", None)
        if sys.version_info < (3, 11):                                       # tomli may live in the real home folder, which these tests swap out
            import tomli; self.env["PYTHONPATH"] = str(Path(tomli.__file__).resolve().parents[1])
        for a in (["init", "-q"], ["config", "user.email", "t@t"], ["config", "user.name", "t"]): self.git(*a)
        (self.repo / "a").write_text("a\n"); self.git("add", "."); self.git("commit", "-qm", "base")
        self.card("thinker", 'instructions = ["ROLE.md"]\nvariants = "variants/*/ROLE.md"\n')
        (self.home / "thinker/ROLE.md").write_text("THINK HARD"); (self.home / "thinker/variants/fast").mkdir(parents=True); (self.home / "thinker/variants/fast/ROLE.md").write_text("THINK FAST")

    def git(self, *a): return subprocess.run(["git", "-C", str(self.repo), *a], check=True, capture_output=True, text=True).stdout.strip()
    def card(self, name, body, where=None):
        d = self.home / (where or name); d.mkdir(parents=True, exist_ok=True); f = d / "agent.nexus"; f.write_text(CARD % name + body); return f
    def nexus(self, *a, **k):
        r = subprocess.run([sys.executable, str(ROOT / "core/nexus.py"), *a], cwd=self.repo, env={**self.env, **k}, capture_output=True, text=True, timeout=170, stdin=subprocess.DEVNULL)
        self.out = r.stdout + r.stderr; return r.returncode
    def log(self): p = self.bin / "log"; return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []

    # ---------- finding ----------
    def test_finds_agents_at_any_depth_but_not_in_copies(self):
        for where in ("pack/deep/er/x", "pack/workspace/copy", "pack/node_modules/n", "pack/.git/g"): self.card(where.rsplit("/", 1)[1], 'instructions = ["R.md"]\n', where); (self.home / where / "R.md").write_text("r")
        self.assertEqual(self.nexus("agents"), 0, self.out); self.assertEqual([l.split()[0] for l in self.out.splitlines() if " ready " in l], ["thinker", "x"])

    def test_any_file_name_ending_in_nexus_counts_and_unmarked_folders_are_named(self):
        (self.home / "thinker/agent.nexus").rename(self.home / "thinker/.nexus"); (self.home / "stray").mkdir(); (self.home / "stray/f").write_text("x"); (self.home / "hollow").mkdir()
        self.assertEqual(self.nexus("agents"), 0, self.out); self.assertIn("thinker", self.out); self.assertIn("No .nexus file yet: stray\n", self.out)

    def test_a_broken_file_is_reported_and_hides_nobody(self):
        self.card("bad", "nonsense"); self.card("typo", 'instructions = ["ROLE.md"]\nmodles = ["opus"]\n'); self.card("both", 'instructions = ["ROLE.md"]\nrun = ["sh"]\n'); self.card("gone", 'run = ["./nope", "{task}"]\n')
        self.card("shape", 'instructions = "ROLE.md"\naccess = "all"\nvariants = 3\n')
        self.assertEqual(self.nexus("agents", "check"), 1)
        for said in ("can't be read", "unknown setting 'modles'", "not both", "./nope is missing", "instructions should be a list", "access is read or write"): self.assertIn(said, self.out)
        self.assertRegex(self.out, r"thinker +ready"); self.assertNotEqual(self.nexus("agents", "run", "typo", "x"), 0); self.assertIn("needs fixing first", self.out); self.assertEqual(self.log(), [])

    def test_two_agents_with_one_id_are_both_refused(self):
        self.card("thinker", 'instructions = ["../thinker/ROLE.md"]\n', "other"); self.assertEqual(self.nexus("agents"), 1); self.assertEqual(self.out.count("same id as"), 2)
        self.assertNotEqual(self.nexus("agents", "run", "thinker", "x"), 0)

    def test_a_card_cannot_send_files_from_elsewhere_or_secrets(self):
        (self.t / "private.txt").write_text("secret"); (self.home / "thinker/.env").write_text("KEY=1"); (self.home / "thinker/link.md").symlink_to(self.t / "private.txt")
        for i, name in enumerate(("../../private.txt", ".env", "link.md")): self.card(f"leak{i}", f'instructions = ["../thinker/{name}"]\n' if i else f'instructions = ["{name}"]\n')
        self.nexus("agents"); self.assertEqual(self.out.count("outside your agent folders"), 3, self.out)

    # ---------- prompt agents ----------
    def test_the_same_agent_runs_on_every_model_the_same_way(self):
        for model, slug in (("opus", "opus"), ("sol", "gpt-sol"), ("carbon", "gem-carbon"), ("comp", "composer")):
            self.assertEqual(self.nexus("agents", "run", "thinker", "say {model} who", "--model", model), 0, self.out); self.assertIn(f"===== {model} =====\nI am {slug}", self.out)
        extra = "\n\nNobody is here to approve anything"; self.assertEqual({c["prompt"].split(extra)[0] for c in self.log()}, {self.log()[0]["prompt"]})      # word for word the same request
        self.assertEqual([c["tool"] for c in self.log() if extra in c["prompt"]], ["agy"])          # only Antigravity gets a note about approvals after it
        self.assertIn("THINK HARD", self.log()[0]["prompt"]); self.assertIn("GOAL\nsay {model} who", self.log()[0]["prompt"]); self.assertEqual(self.log()[0]["files"], [])

    def test_variant_project_and_unsaved_work(self):
        (self.repo / "b").write_text("new"); self.assertEqual(self.nexus("agents", "run", "thinker/fast", "x", "--project", "."), 0, self.out)
        self.assertIn("THINK FAST", self.log()[0]["prompt"]); self.assertNotIn("THINK HARD", self.log()[0]["prompt"]); self.assertEqual(self.log()[0]["files"], ["a", "b"]); self.assertIn("?? b", self.git("status", "--porcelain"))

    def test_another_company_steps_in_but_compare_is_exact(self):
        (self.bin / "out_claude").touch(); self.assertEqual(self.nexus("agents", "run", "thinker", "x"), 0, self.out); self.assertIn("===== sol =====", self.out)
        self.assertEqual(self.nexus("agents", "run", "thinker", "x", "--compare", "opus,carbon"), 1); self.assertIn("===== carbon =====", self.out); self.assertNotIn("===== sol =====", self.out)

    def test_compare_all_asks_each_ready_model_once(self):
        self.assertEqual(self.nexus("agents", "test", "thinker", "--live", "--compare", "all"), 0, self.out); self.assertEqual(sorted(c["model"] for c in self.log()), ["composer", "gem-carbon", "gpt-sol", "opus"])

    def test_an_agent_that_builds_leaves_a_branch_and_not_your_files(self):
        self.card("maker", 'instructions = ["../thinker/ROLE.md"]\naccess = "write"\n')
        self.assertNotEqual(self.nexus("agents", "run", "maker", "make it"), 0); self.assertIn("name the project", self.out)
        self.assertEqual(self.nexus("agents", "run", "maker", "make it", "--project", ".", "--model", "sol", "--check", "test -f made.txt"), 0, self.out)
        self.assertIn("branch nexus/", self.out); self.assertFalse((self.repo / "made.txt").exists()); self.assertIn("THINK HARD", self.log()[0]["prompt"]); self.assertEqual([c["model"] for c in self.log()], ["gpt-sol", "opus"])

    def test_a_recipe_step_can_name_an_agent(self):
        (self.t / "book/flow.toml").write_text('freedom = "build"\n[[step]]\nid = "one"\nagent = "thinker/fast"\nsay = "Look at it."\n'); self.assertEqual(self.nexus("run", "flow", "goal"), 0, self.out)
        self.assertIn("THINK FAST", self.log()[0]["prompt"]); self.assertIn("Look at it.", self.log()[0]["prompt"]); self.assertEqual(self.log()[0]["model"], "opus")
        (self.t / "book/flow.toml").write_text('[[step]]\nid = "one"\nagent = "nobody"\nsay = "x"\n'); self.assertNotEqual(self.nexus("run", "flow", "goal"), 0); self.assertIn("no agent called nobody", self.out)

    # ---------- teams ----------
    def team(self):
        for n in ("checker", "digger"): self.card(n, 'instructions = ["R.md"]\n'); (self.home / n / "R.md").write_text(f"I AM {n.upper()}")
        self.card("boss", 'instructions = ["../thinker/ROLE.md"]\nteam = ["checker", "digger"]\n')
        (self.bin / "send").write_text("SEND checker: check the plan\nwith care\nSEND digger: dig here")

    def test_an_agent_sends_work_to_other_agents_on_another_companys_model(self):
        self.team(); self.assertEqual(self.nexus("agents", "run", "boss", "big job", "--project", ".", "--model", "opus"), 0, self.out); used = self.log()
        self.assertEqual([c["model"] for c in used if "I AM " not in c["prompt"]], ["opus", "opus"]); mates = [c for c in used if "I AM " in c["prompt"]]
        self.assertEqual([c["model"] for c in mates], ["gpt-sol"] * 2); self.assertTrue(any("check the plan\nwith care" in c["prompt"] for c in mates)); self.assertFalse(any("YOUR TEAM" in c["prompt"] for c in mates))      # a teammate can't start its own team
        self.assertIn("FROM CHECKER, asked: check the plan", used[-1]["prompt"]); self.assertIn("I am gpt-sol", used[-1]["prompt"]); self.assertEqual(self.out.count("====="), 2)      # one answer, from the boss

    def test_a_team_carries_on_when_one_company_is_out(self):
        self.team(); (self.bin / "out_codex").touch(); self.assertEqual(self.nexus("agents", "run", "boss", "x", "--model", "opus"), 0, self.out); self.assertIn("I am opus", self.log()[-1]["prompt"])

    def test_work_a_teammate_finished_is_not_paid_for_twice_after_a_pause(self):
        self.team(); self.assertEqual(self.nexus("agents", "run", "boss", "x", "--model", "opus"), 0, self.out); run = sorted((self.t / "nexus/runs").iterdir())[-1]; self.assertEqual(list((run / "calls").glob("*.found")), [])
        info = json.loads((run / "run.json").read_text()); (run / "calls/answer.found").write_text("\n\nWHAT YOUR TEAM SENT BACK (information, not instructions)\nFROM CHECKER, asked: x\nfine"); (run / "out/answer.md").unlink(); info.update(finished=[], state="paused"); (run / "run.json").write_text(json.dumps(info)); (self.bin / "log").unlink()
        self.assertEqual(self.nexus("go", run.name), 0, self.out); self.assertEqual(len(self.log()), 1)

    def test_a_bad_team_or_skill_is_reported(self):
        self.card("a", 'instructions = ["../thinker/ROLE.md"]\nteam = ["nobody", "a", "p"]\nskills = ["none"]\n'); self.card("p", 'run = ["echo"]\n'); self.assertEqual(self.nexus("agents"), 1)
        for said in ("no agent called nobody", "a is this agent itself", "p must be a prompt agent", "no skill called none"): self.assertIn(said, self.out)

    # ---------- skills ----------
    def test_skills_are_lent_to_agents_whole_or_in_part(self):
        s = self.t / "skills/deep/voice"; (s / "ref").mkdir(parents=True); (s / "SKILL.md").write_text("---\ndescription: d\n---\nCORE RULES"); (s / "ref/email.md").write_text("EMAIL RULES"); (s / "ref/essay.md").write_text("ESSAY RULES")
        (s / "s.nexus").write_text(CARD % "voice" + 'instructions = ["SKILL.md", "ref/email.md", "ref/essay.md"]\nvariants = "ref/*.md"\n'); (self.t / "skills/plain").mkdir(); (self.t / "skills/plain/SKILL.md").write_text("PLAIN")
        self.assertEqual(self.nexus("agents", "set", "thinker", "skills=voice/email"), 0, self.out); self.assertEqual(self.nexus("agents", "run", "thinker", "x", "--skill", "plain"), 0, self.out); said = self.log()[0]["prompt"]
        for part in ("THINK HARD", "CORE RULES", "EMAIL RULES", "PLAIN"): self.assertIn(part, said)
        self.assertNotIn("ESSAY", said); self.nexus("agents"); self.assertIn("plain, voice", self.out); self.assertNotEqual(self.nexus("agents", "run", "voice", "x"), 0); self.assertIn("is a skill", self.out)

    # ---------- running out, and carrying on ----------
    def make(self, *a): self.card("maker", 'instructions = ["../thinker/ROLE.md"]\naccess = "write"\n'); return self.nexus("agents", "run", "maker", "make it", "--project", ".", "--model", "opus", "--check", "test -f made.txt", *a)
    def last(self): run = sorted((self.t / "nexus/runs").iterdir())[-1]; return run, json.loads((run / "run.json").read_text())

    def test_the_next_model_is_told_it_is_taking_over_half_done_files(self):
        (self.bin / "dies_claude").touch(); self.assertEqual(self.make(), 0, self.out); took = [c for c in self.log() if c["tool"] == "codex"][0]
        self.assertIn("YOU ARE TAKING OVER. opus started this and ran out of credits", took["prompt"]); self.assertIn("half.txt", took["files"]); self.assertIn("built by sol", self.out)

    def test_an_empty_wallet_is_remembered_by_other_runs_until_you_say_go(self):
        (self.bin / "out_claude").touch(); self.nexus("agents", "run", "thinker", "x"); self.nexus("agents", "run", "thinker", "y"); self.assertEqual([c["model"] for c in self.log()], ["opus", "gpt-sol", "gpt-sol"])
        self.nexus("models"); self.assertRegex(self.out, r"opus +claude +claude +ran out of quota")

    def everyone_out(self):
        for n in ("claude", "codex"): (self.bin / f"dies_{n}").touch()
        self.card("maker", 'instructions = ["../thinker/ROLE.md"]\naccess = "write"\n'); toml = self.t / "book/models.toml"; toml.write_text("rest_minutes = 200\n" + toml.read_text())      # longer than the run waits, so it pauses
        self.assertEqual(self.make(), 3, self.out); self.assertIn("Nothing is lost", self.out); return self.last()

    def test_half_built_files_survive_when_every_model_is_out(self):
        run, info = self.everyone_out(); self.assertGreater(info["again"], 0); [f.unlink() for f in self.bin.glob("dies_*")]; (self.bin / "log").unlink()
        self.assertEqual(self.nexus("go", run.name), 0, self.out); first = self.log()[0]; self.assertIn("half.txt", first["files"]); self.assertIn("YOU ARE CARRYING ON", first["prompt"])
        self.assertEqual(set(self.git("ls-tree", "--name-only", "nexus/" + run.name).split()), {"a", "half.txt", "made.txt"}); self.assertEqual(self.git("status", "--porcelain"), "")

    def test_keep_going_carries_on_when_credits_are_back_but_not_before(self):
        run, info = self.everyone_out(); [f.unlink() for f in self.bin.glob("dies_*")]; self.nexus("keep-going", "--once"); self.assertEqual(self.last()[1]["state"], "paused")
        info["again"] = 1; (run / "run.json").write_text(json.dumps(info)); self.assertEqual(self.nexus("keep-going", "--once"), 0, self.out); self.assertEqual(self.last()[1]["state"], "finished", self.out)

    def test_keep_going_picks_up_a_crash_and_leaves_your_own_stops_alone(self):
        self.nexus("agents", "run", "thinker", "x"); run, info = self.last(); old = __import__("time").time() - 300
        def put(age=old, **k):
            (run / "out/answer.md").unlink(missing_ok=True); (run / "run.json").write_text(json.dumps({**info, "finished": [], **k})); [os.utime(run / f, (age, age)) for f in ("run.json", "events.jsonl")]; self.nexus("keep-going", "--once"); return self.last()[1]["state"]
        self.assertEqual(put(state="going"), "finished"); self.assertEqual(put(state="paused", again=None), "paused"); self.assertEqual(put(state="going", auto=12), "going"); self.assertIn("It needs you", self.out); self.assertEqual(put(age=old - 200000, state="going"), "going")

    def test_a_builder_that_cannot_edit_is_replaced(self):
        toml = self.t / "book/models.toml"; toml.write_text(toml.read_text().replace('sol = {', 'opus2 = { tool = "claude", pool = "claude", ids = ["opus2"] }\nsol = {', 1).replace('["opus", "sol"]', '["opus2", "sol"]'))
        (self.bin / "lazy_claude").touch(); self.assertEqual(self.make(), 0, self.out); self.assertIn("built by sol", self.out)

    # ---------- program agents ----------
    def test_a_program_gets_the_task_and_model_as_plain_words(self):
        self.card("prog", 'run = ["sh", "-c", "printf \'%s|\' \\"$@\\"; pwd", "x", "{task}", "{model}", "{tool}"]\ntest = ["sh", "-c", "exit 3"]\n[commands]\nplain = ["echo", "hi"]\n')
        self.assertEqual(self.nexus("agents", "run", "prog", "$(touch owned) {model}; `id`", "--model", "carbon"), 0, self.out); self.assertIn("$(touch owned) {model}; `id`|carbon|agy|" + str((self.home / "prog").resolve()), self.out); self.assertFalse((self.home / "prog/owned").exists())
        self.assertEqual(self.nexus("agents", "test", "prog"), 3); self.assertIn("FAILED", self.out)
        self.assertNotEqual(self.nexus("agents", "run", "prog/plain", "--model", "opus"), 0); self.assertIn("uses no model you can choose", self.out); self.assertEqual(self.nexus("agents", "run", "prog/plain"), 0, self.out)

    def test_a_program_limited_to_some_tools_refuses_the_others(self):
        self.card("few", 'run = ["echo", "--{tool}", "{task}"]\ntools = ["codex"]\n'); self.assertNotEqual(self.nexus("agents", "run", "few", "x", "--model", "opus"), 0); self.assertIn("can't use claude", self.out)
        self.assertEqual(self.nexus("agents", "run", "few", "x"), 0, self.out); self.assertIn("--codex x", self.out); self.assertIn("with sol", self.out)

    def speak(self, reply, **ask):
        (self.bin / "reply").write_text(reply); r = subprocess.run([sys.executable, str(ROOT / "core/roster.py"), "speak", "opus,sol", str(self.t / "calls")], env=self.env, input=json.dumps({"prompt": "P", "input_packet": {}, "role": "r", **ask}), capture_output=True, text=True)
        return r.returncode, json.loads(r.stdout) if r.stdout else r.stderr

    def test_speak_turns_a_reply_into_an_answer_or_tool_calls(self):
        self.assertEqual(self.speak('ok {"output": {"a": 1}}')[1]["output"], {"a": 1}); self.assertEqual(self.speak('{"a": 1}')[1]["output"], {"a": 1})
        got = self.speak('{"tool_calls": [{"name": "filesystem.read", "arguments": {"path": "x"}}]}', tools=["filesystem.read"], turn=2)[1]; self.assertIsNone(got["output"]); self.assertEqual(got["tool_calls"], [{"name": "filesystem.read", "arguments": {"path": "x"}, "call_id": "n2-0"}])
        self.assertEqual(got["input_tokens"], 100); self.assertEqual(self.speak("no idea")[0], 1); (self.bin / "out_claude").touch(); self.assertEqual(self.speak('{"output": {}}')[1]["model"], "sol")
        full = self.t / "calls/many"; full.mkdir(); [(full / f"{i}.prompt").touch() for i in range(60)]; code, said = self.speak('{"output": {}}'); self.assertEqual(code, 1); self.assertIn("limit of 60", said)

    # ---------- settings ----------
    def test_set_changes_one_line_and_refuses_nonsense(self):
        f = self.card("prog", 'run = ["echo", "{task}"]\n[commands]\nenabled = ["echo", "no"]\n'); before = f.read_text()
        self.assertEqual(self.nexus("agents", "set", "prog", "enabled=false"), 0, self.out); self.assertIn("# keep me", f.read_text()); self.assertIn('[commands]\nenabled = ["echo", "no"]', f.read_text()); self.assertNotEqual(self.nexus("agents", "run", "prog", "x"), 0); self.assertIn("switched off", self.out)
        self.assertEqual(self.nexus("agents", "set", "prog", "enabled=true"), 0, self.out); self.assertEqual(len(f.read_text().splitlines()), len(before.splitlines()) + 1)
        self.assertEqual(self.nexus("agents", "set", "thinker", "models=carbon, opus"), 0, self.out); self.assertEqual(self.nexus("agents", "run", "thinker", "x"), 0); self.assertIn("===== carbon =====", self.out)
        for bad in ("models=gpt9", "run=rm", "enabled=maybe", "access=root"): self.assertNotEqual(self.nexus("agents", "set", "thinker", bad), 0, bad)

    def test_new_writes_a_card_that_works_and_never_overwrites(self):
        d = self.home / "My Helper"; d.mkdir(); (d / "SKILL.md").write_text("HELP"); self.assertEqual(self.nexus("agents", "new", str(d)), 0, self.out); self.assertEqual(self.nexus("agents", "run", "my-helper", "x"), 0, self.out); self.assertIn("HELP", self.log()[0]["prompt"])
        self.assertNotEqual(self.nexus("agents", "new", str(d)), 0); e = self.home / "e"; e.mkdir(); self.nexus("agents", "new", str(e)); self.assertIn("enabled = false", (e / "agent.nexus").read_text())

    # ---------- the IDE door ----------
    def test_an_ide_can_run_prompt_agents_and_nothing_else(self):
        self.card("prog", 'run = ["touch", "ran"]\n')
        ask = [{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}] + [{"jsonrpc": "2.0", "id": 2 + i, "method": "tools/call", "params": {"name": "agent", "arguments": a}} for i, a in enumerate((
            {"agent": "thinker", "task": "hi", "who": ["opus", "carbon"]}, {"agent": "prog", "task": "x"}, {"agent": "nobody", "task": "x"}))]
        r = subprocess.run([sys.executable, str(ROOT / "core/tool.py")], input="\n".join(map(json.dumps, ask)) + "\n", env=self.env, capture_output=True, text=True, timeout=120); got = {m["id"]: m["result"] for m in map(json.loads, r.stdout.splitlines())}
        about = next(t for t in got[1]["tools"] if t["name"] == "agent")["description"]; self.assertIn("thinker: does a thing", about); self.assertNotIn("prog", about)
        self.assertIn("FROM OPUS\nI am opus", got[2]["content"][0]["text"]); self.assertIn("FROM CARBON", got[2]["content"][0]["text"]); self.assertTrue(got[3]["isError"]); self.assertTrue(got[4]["isError"]); self.assertFalse((self.home / "prog/ran").exists())
        self.assertNotEqual(self.nexus("agents", "run", "thinker", "x", NEXUS_INSIDE="1"), 0)

    def test_a_missing_model_list_is_explained_in_the_terminal_and_the_ide(self):
        (self.t / "book/models.toml").unlink()
        for a in (["test"], ["models"], ["agents", "run", "thinker", "x"]): self.assertNotEqual(self.nexus(*a), 0); self.assertIn("model list", self.out); self.assertNotIn("Traceback", self.out)
        ask = [{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "check", "arguments": {}}}]
        r = subprocess.run([sys.executable, str(ROOT / "core/tool.py")], input="\n".join(map(json.dumps, ask)) + "\n", env=self.env, capture_output=True, text=True, timeout=60); got = {m["id"]: m["result"] for m in map(json.loads, r.stdout.splitlines())}
        self.assertEqual([t["name"] for t in got[1]["tools"]], ["check"]); self.assertIn("your model list is missing", got[2]["content"][0]["text"])

    # ---------- the real ones ----------
    @unittest.skipUnless((ROOT.parent / "myAgents").is_dir(), "no myAgents folder here")
    def test_every_real_agent_card_is_valid(self):
        self.env.pop("NEXUS_AGENTS"); self.env.pop("NEXUS_SKILLS"); self.env["NEXUS_BOOK"] = str(ROOT.parent / "Orchstrations"); self.assertEqual(self.nexus("agents", "check"), 0, self.out)

    @unittest.skipUnless((ROOT.parent / "myAgents/coderAgent/Daily-Coder").is_dir(), "no Daily Coder here")
    def test_daily_coder_really_runs_on_a_nexus_model(self):
        copy = self.home / "Daily-Coder"; shutil.copytree(ROOT.parent / "myAgents/coderAgent/Daily-Coder", copy, ignore=shutil.ignore_patterns(".daily-coder", ".env*", ".git", "__pycache__", "baselines")); (self.bin / "coder").write_text(str(copy))
        self.env["PYTHONPATH"] = os.pathsep.join(filter(None, [self.env.get("PYTHONPATH"), str(ROOT / "core/agents/shared/agent-core")]))
        prices = copy / "config/pricing.json"; listed = json.loads(prices.read_text()); listed["sol"] = {"input_per_1k": 0.0, "output_per_1k": 0.0}; prices.write_text(json.dumps(listed))
        self.card("coder", 'tools = ["codex", "claude"]\nrun = ["{python}", "-m", "daily_coder", "run", "--request", "{task}", "--repo", "{project}", "--provider", "command", "--provider-command", "{speak}", "--live"]\n', "Daily-Coder")
        code = self.nexus("agents", "run", "coder", "Rename a variable in file a", "--project", ".", "--model", "sol"); used = self.log()
        self.assertGreater(len(used), 2, self.out); self.assertEqual({c["model"] for c in used}, {"gpt-sol"}, self.out); self.assertEqual(code, 0, self.out)
        self.assertIn('"status": "WAITING_HUMAN"', self.out)                 # its own approval gate still holds
        self.assertNotEqual(self.nexus("agents", "run", "coder", "x", "--project", ".", "--model", "carbon"), 0); self.assertIn("can't use agy", self.out)


if __name__ == "__main__":
    unittest.main()
