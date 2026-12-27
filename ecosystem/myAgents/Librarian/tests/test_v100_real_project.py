"""A real project end to end: onboard a plain folder, resume it, and publish a repository copy.

Nothing here sets up grants, project roots or catalog rows by hand. That is how earlier tests
passed while an ordinary folder failed.
"""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import shlex
import sys
import tempfile
import unittest

from librarian import api, cli, privacy
from librarian.common import Error

HOME = "/" + "Users/alex"
TOKEN = "sk_" + "live_abcdefghijklmnop1234"
FILES = {
    "README.md": f"# Pump\n\n[notes](NOTES.md) [setup](docs/setup.md) [code](src/) ![logo](assets/logo.png)\n{HOME}/pump\n",
    "NOTES.md": "# Notes\n\nDecision: use SQLite.\nBlocker: sensor is broken.\n[readme](README.md) [gone](gone.md)\n",
    "PUMP_HANDOFF.md": "# Handoff\n\n[notes](NOTES.md#notes)\n",
    "legacy_plan.md": "# Old plan\n",
    "docs/setup.md": "[up](../README.md)\n",
    "src/main.py": "NAME = open('legacy_plan.md')\npassword: str\n",
    "src/types.ts": "interface Login { password: string; token: string }\n",
    "tests/test_y.py": "import unittest\n",
    ".gitignore": "build/\n", ".env.example": "KEY=\n", ".env": "KEY=abc12345\n",
    ".github/workflows/ci.yml": "on: push\n", ".npmrc": "x\n",
    "build/out.o": "o", "dist/app.js": "1", "node_modules/x/i.js": "x",
}


class RealProject(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "pump"
        for name, text in FILES.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        (self.root / "assets").mkdir()
        (self.root / "assets/logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\xff")
        (self.root / "run.sh").write_text("#!/bin/sh\n")
        (self.root / "run.sh").chmod(0o755)
        old = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(self.base / "state")
        self.addCleanup(lambda: os.environ.pop("LIBRARIAN_HOME") if old is None
                        else os.environ.update(LIBRARIAN_HOME=old))
        self.out = self.base / "out"
        self.run_cli("onboard", str(self.root), "--workspace", "w", "--confirm")

    def run_cli(self, *args, ok=True):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main([*args, "--json"])
        result = json.loads(out.getvalue())
        self.assertEqual(code == 0, ok, result)
        return result["data"] if ok else result["error"]

    def scan(self):
        self.run_cli("scan", "--wait", "--workspace", "w")

    def copy(self, *args, ok=True, verb="copy-plan"):
        return self.run_cli(verb, "--workspace", "w", "--project", "w", "--destination", str(self.out), *args, ok=ok)

    def codes(self, plan):
        return {(u["code"], u.get("path")) for u in plan["unresolved"]}

    def test_unscanned_workspace_is_an_error_not_an_empty_copy(self):
        self.assertEqual(self.copy(ok=False)["code"], "UNAVAILABLE")

    def test_every_file_is_copied_or_explained(self):
        self.scan()
        plan = self.copy()
        copied, left = {r["src"] for r in plan["rows"]}, {e["path"]: e["reason"] for e in plan["left_out"]}
        self.assertLessEqual({"assets/logo.png", ".gitignore", ".env.example", ".github/workflows/ci.yml",
                              "README.md", "run.sh"}, copied)
        self.assertEqual(left[".env"], "possible_credentials")
        self.assertEqual({left[n] for n in ("dist", "node_modules")}, {"build_output_or_dependency"})
        self.assertEqual(left["build"], "ignored_by_gitignore")
        self.assertEqual(left[".npmrc"], "hidden_file")
        on_disk = {p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual({p for p in on_disk if p not in copied
                          and not any(p == e or p.startswith(e + "/") for e in left)}, set())
        self.assertEqual({r["src"]: r["mode"] for r in plan["rows"]}["run.sh"], "0755")
        # Type annotations are not credentials. The home path is found and blocks.
        self.assertEqual(self.codes(plan), {("absolute_home_path", "README.md"), ("link_unresolved", "NOTES.md")})

    def test_example_settings_files_are_copied_but_still_checked(self):
        (self.root / "src/secrets.example.h").write_text('#define WIFI_SSID "name"\n')
        (self.root / "src/secrets.h").write_text('#define WIFI_SSID "home"\n')
        (self.root / "key.example.pem").write_text("x\n")
        self.scan()
        copied = {r["src"] for r in self.copy()["rows"]}
        self.assertIn("src/secrets.example.h", copied)
        self.assertFalse({"src/secrets.h", "key.example.pem"} & copied)
        (self.root / "src/secrets.example.h").write_text(f'#define KEY "{TOKEN}"\n')
        self.scan()
        self.assertIn(("secret_content", "src/secrets.example.h"), self.codes(self.copy()))

    def test_gitignore_and_patterns_are_respected(self):
        (self.root / ".gitignore").write_text("build/\nwifi_local.h\nlocal/\n")
        for name in ("src/wifi_local.h", "local/a/one.txt", "local/two.txt", "src/old.c.bak", "NOTES.md.bak"):
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text("home network\n")
        self.scan()
        plan = self.copy("--exclude", "*.bak", "--exclude", "tests")
        left = {e["path"]: e["reason"] for e in plan["left_out"]}
        self.assertEqual({left[n] for n in ("src/wifi_local.h", "local")}, {"ignored_by_gitignore"})
        self.assertEqual({left[n] for n in ("src/old.c.bak", "NOTES.md.bak", "tests")}, {"excluded_by_owner"})
        self.assertFalse([r["src"] for r in plan["rows"] if "wifi" in r["src"] or r["src"].startswith("local")])
        self.assertIn("local/two.txt", {r["src"] for r in self.copy("--include", "local")["rows"]})
        self.assertFalse((self.root / ".git").exists())

    def test_large_files_full_of_home_paths_and_build_folders(self):
        import time
        (self.root / "big.json").write_text(f'"{HOME}/a/b"\n' * 200000)
        (self.root / "out-x").mkdir()
        (self.root / "out-x/CMakeCache.txt").write_text(HOME)
        for name in "abcdefgh":  # Nested build folders must be reported the same way in every run.
            (self.root / "out-x" / name).mkdir()
            (self.root / "out-x" / name / "CMakeCache.txt").write_text("x")
        self.scan()
        start = time.monotonic()
        plan = self.copy()
        self.assertLess(time.monotonic() - start, 15)
        issue = next(u for u in plan["unresolved"] if u.get("path") == "big.json")
        self.assertEqual((issue["count"], issue["lines"][:3]), (200000, [1, 2, 3]))
        self.assertEqual([e for e in plan["left_out"] if e["path"].startswith("out-x")],
                         [{"path": "out-x", "reason": "build_output_or_dependency"}])

    def test_scan_cost_does_not_grow_with_the_square_of_file_size(self):
        from librarian import store
        (self.root / "big.h").write_text("".join(f"struct Name{i} {{ int field{i}; }};\n\n" * 6 for i in range(900)))
        self.scan()
        ws = store.Workspace("w")
        with ws.database() as db:
            rows = db.execute("SELECT count(*) FROM active_chunks WHERE path='big.h'").fetchone()[0]
            self.assertGreater(rows, 20)
            seen = []
            db.set_trace_callback(seen.append)
            list(store._active_chunk_rows(db, store.current(db)))
            db.set_trace_callback(None)
        self.assertLess(sum("FROM symbols" in s for s in seen), 30)

    def test_new_file_and_links_and_tokens_block(self):
        self.scan()
        (self.root / "late.txt").write_text("x")
        (self.root / "link.md").symlink_to("README.md")
        plan = self.copy("--home-paths", "shorten")
        self.assertIn(("not_scanned", "late.txt"), self.codes(plan))
        self.assertIn(("cannot_copy_symbolic_link", "link.md"), self.codes(plan))
        (self.root / "late.txt").write_text(f"k = {TOKEN}\n")
        self.scan()
        plan = self.copy("--home-paths", "shorten", "--exclude", "link.md")
        self.assertIn(("secret_content", "late.txt"), self.codes(plan))
        self.assertNotIn(TOKEN, json.dumps(plan))
        error = self.copy("--home-paths", "shorten", "--exclude", "link.md", verb="copy-apply", ok=False)
        self.assertEqual(error["code"], "DENIED")
        plan = self.copy("--home-paths", "shorten", "--exclude", "link.md", "--accept", "late.txt")
        self.assertNotIn("secret_content", {c for c, _ in self.codes(plan)})
        # A credential file cannot be accepted or included.
        plan = self.copy("--include", ".env", "--accept", ".env", "--include", "dist")
        self.assertNotIn(".env", {r["src"] for r in plan["rows"]})
        self.assertIn("dist/app.js", {r["src"] for r in plan["rows"]})

    def test_organized_copy_is_complete_runnable_and_repeatable(self):
        self.scan()
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        options = ("--home-paths", "shorten", "--organize")
        approval = self.copy(*options, verb="copy-apply")["approval"]
        self.assertFalse(self.out.exists())
        failing = f"{shlex.quote(sys.executable)} -c 'raise SystemExit(3)'"
        self.assertEqual(self.copy(*options, "--approve", approval, "--verify", failing, verb="copy-apply",
                                   ok=False)["code"], "DENIED")
        self.assertEqual([p.name for p in self.base.iterdir() if "nexus-copy" in p.name or p.name == "out"], [])
        # Different choices need a different approval.
        approval = self.copy(*options, verb="copy-apply")["approval"]
        self.assertEqual(self.copy(*options, "--exclude", "NOTES.md", "--approve", approval, verb="copy-apply",
                                   ok=False)["code"], "STALE")
        approval = self.copy(*options, verb="copy-apply")["approval"]
        check = f"{shlex.quote(sys.executable)} -c 'import pathlib; pathlib.Path(\"junk\").write_text(\"x\")'"
        done = self.copy(*options, "--approve", approval, "--verify", check, verb="copy-apply")
        self.assertEqual([b["target"] for b in done["verification"]["broken_links"]], ["gone.md"])
        self.assertFalse((self.out / "junk").exists())
        self.assertTrue(os.access(self.out / "run.sh", os.X_OK))
        self.assertEqual((self.out / "assets/logo.png").read_bytes(), (self.root / "assets/logo.png").read_bytes())
        self.assertTrue((self.out / "docs/project/NOTES.md").is_file())
        self.assertTrue((self.out / "legacy_plan.md").is_file(), "a document that code opens must not move")
        readme = (self.out / "README.md").read_text()
        self.assertIn("docs/project/NOTES.md", readme)
        self.assertNotIn(HOME, readme)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_publish_needs_no_compiler_or_source_checkout(self):
        self.scan()
        from librarian.copy_stage import load_exclusive_renamer
        (self.base / "a").mkdir()
        (self.base / "b").mkdir()
        fd = os.open(self.base, os.O_RDONLY)
        self.addCleanup(os.close, fd)
        rename = load_exclusive_renamer()
        with self.assertRaises(Error) as caught:
            rename(fd, "a", fd, "b")
        self.assertEqual(caught.exception.code, "CONFLICT")
        rename(fd, "a", fd, "c")
        self.assertTrue((self.base / "c").is_dir())

    def test_subfolder_project_becomes_repository_root(self):
        two = self.base / "many"
        for name in ("alpha", "beta"):
            (two / name / "docs").mkdir(parents=True)
            (two / name / "README.md").write_text(f"# {name}\n[g](docs/g.md)\n")
            (two / name / "docs/g.md").write_text("[r](../README.md)\n")
        self.run_cli("onboard", str(two), "--workspace", "many", "--mode", "multi", "--confirm")
        self.run_cli("scan", "--wait", "--workspace", "many")
        plan = self.run_cli("copy-plan", "--workspace", "many", "--project", "alpha", "--destination", str(self.out))
        self.assertEqual({r["dst"] for r in plan["rows"]}, {"README.md", "docs/g.md"})
        self.assertEqual(plan["unresolved"], [])

    def remember(self, line, kind, source="NOTES.md"):
        args = ("remember", source, "--line", str(line), "--kind", kind, "--project", "w", "--workspace", "w")
        self.run_cli(*args, "--approve", self.run_cli(*args)["approval"])

    def resume(self, *args):
        return self.run_cli("resume", "--project", "w", "--workspace", "w", *args)

    def test_forgetting_one_file_keeps_other_remembered_evidence(self):
        self.scan()
        self.remember(4, "blocker")
        self.remember(1, "fact", "legacy_plan.md")
        app = api.Librarian("w")
        app.enable_forget("test")
        preview = app.forget_preview("w", "path", "legacy_plan.md")
        done = app.forget("w", "path", "legacy_plan.md", "test", preview_id=preview["preview_id"])
        self.assertEqual(done["remembered_evidence_removed"], 1)
        brief = self.resume()
        self.assertEqual([b["text"] for b in brief["blockers"]], ["Blocker: sensor is broken."])
        self.assertEqual(brief["changes"], [])

    def test_resume_shows_next_words_and_open_blocker(self):
        self.scan()
        app = api.Librarian("w")
        base = {"project": "w", "goal": "Ship pump", "refs": ["README.md"]}
        first = self.base / "h.json"
        first.write_text(json.dumps({**base, "task_id": "T1", "next": "run the soak test on unit 7"}))
        app.handoff(str(first), "k1")
        self.assertEqual(self.resume()["next_text"], "run the soak test on unit 7")
        first.write_text(json.dumps({**base, "task_id": "T1", "next": "run the soak test", "status": "open",
                                     "blocker": "unit 7 has no power", "event": "update", "expected_event": self.resume()["head"]}))
        app.handoff(str(first), "k2")
        brief = self.resume()
        self.assertEqual(([b["text"] for b in brief["blockers"]], brief["next_text"]), (["unit 7 has no power"], ""))
        with self.assertRaises(Error) as caught:
            app.resume("typo")
        self.assertEqual(caught.exception.code, "NOT_FOUND")

    def test_changed_source_of_a_blocker_is_named(self):
        self.scan()
        self.remember(4, "blocker")
        with (self.root / "NOTES.md").open("a") as handle:
            handle.write("more\n")
        self.scan()
        change = self.resume()["changes"][0]
        self.assertEqual((change["kind"], change["source"]), ("blocker", "NOTES.md:4"))

    def test_small_budget_still_shows_the_blocker(self):
        self.scan()
        self.remember(4, "blocker")
        self.assertIn("sensor", self.resume("--budget", "620")["blockers"][0]["text"])

    def test_restore_without_witness_can_be_released_from_the_command_line(self):
        self.scan()
        self.run_cli("backup", "--output", str(self.base / "bk"), "--workspace", "w")
        archive = next(p for p in [self.base / "bk", *(self.base / "bk").glob("*")] if (p / "manifest.json").exists())
        os.environ["LIBRARIAN_HOME"] = str(self.base / "state2")
        self.run_cli("restore", "--from", str(archive), "--rebind-root", str(self.root), "--workspace", "w")
        self.assertEqual(self.run_cli("recovery-status", "--workspace", "w")["recovery_mode"],
                         "unverified_freshness_read_only")
        self.assertIn("recovery-acknowledge", self.copy(verb="copy-apply", ok=False)["message"])
        self.run_cli("recovery-acknowledge", "--reason", "checked", "--workspace", "w")
        self.assertEqual(self.run_cli("recovery-status", "--workspace", "w")["recovery_mode"], "owner_acknowledged")


class Secrets(unittest.TestCase):
    def test_only_real_home_folders_count(self):
        from librarian.copy_plan import _ABS_HOME_RE
        users, home = "/" + "Users/", "/" + "home/"
        for real in (HOME + "/x", "file://" + HOME, home + "alex/x", users + "username2/x"):
            self.assertTrue(_ABS_HOME_RE.search(real), real)
        for fine in (users + "name/x", home + "runner/work", "https://site.com" + home + "page", users + "$USER"):
            self.assertFalse(_ABS_HOME_RE.search(fine), fine)

    def test_common_formats_are_redacted(self):
        samples = ["glpat-" + "a1" * 10, "npm_" + "a1" * 18, "pypi-" + "Ab1" * 14, TOKEN, "ASIA" + "ABCD1234" * 2,
                   "SG." + "a1" * 10 + "." + "b2" * 10, "hf_" + "a1" * 17,
                   "https://hooks.slack.com/services/" + "T000/B000/" + "a1" * 12,
                   "https://discord.com/api/webhooks/123/" + "a1" * 20,
                   "Authorization: Basic " + "dXNlcjpwYXNz" * 2, "DB_PASS=" + "hunter2x", "Pwd=" + "hunter2x",
                   "AccountKey=" + "abc123==xyz",
                   "-----BEGIN PGP PRIVATE KEY BLOCK-----\nabc\n-----END PGP PRIVATE KEY BLOCK-----"]
        for sample in samples:
            with self.subTest(sample=sample[:12]):
                self.assertTrue(privacy.redact_text("x " + sample)[1])
        self.assertEqual(privacy.find_secrets("tiktoken==0.14.0 \\\nif token == expected:\n", ".lock"), [])
        self.assertEqual(privacy.find_secrets("DB_PASSWORD=\nPORT_NUMBER=8080\n", ".example"), [])
        for plain in ("bypass=enabled1", "compass: northwest", "see https://discord.com/channels/1"):
            with self.subTest(plain=plain):
                self.assertEqual(privacy.redact_text(plain)[1], [])


if __name__ == "__main__":
    unittest.main()
