import contextlib
import io
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from librarian import cli, docsite, lookup, tidy, upkeep

LATER = time.time() + 3 * docsite.DAY


def snapshot(root):
    """Every path outside .librarian, with its content hash and hidden flag."""
    out = {}
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d != upkeep.HOME_DIR]
        for name in dirs + files:
            path = Path(folder) / name
            out[path.relative_to(root).as_posix()] = (
                "folder" if path.is_dir() else upkeep.file_hash(path), upkeep.is_hidden(path))
    return out


class Fixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "organize"
        self.root.mkdir()
        home = self.base / "home"
        home.mkdir()
        patcher = mock.patch.object(Path, "home", return_value=home)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.home = home
        self.put("reports/plan.md", "# Plan\n\n[notes](../research_notes/a.md)\n\n## Next steps\n\nMeasure the retry timeout.\n")
        self.put("research_notes/a.md", "# Notes\n\nA garden spring.\n")
        self.put("reports/result.json", '{"title": "Run 7", "secretvalue": "zebra-91", "count": 3}')
        self.put("kit-release.zip", "zip bytes")
        self.put("kit-release.zip.sha256", "abc  kit-release.zip\n")
        self.put("Nexus_Review_Old/notes.md", "# Old review\n\nObsolete walrus finding.\n")
        self.put("handoff/plan.txt", "old handoff\n")
        self.put("HELIUM-X.md", "# Helium\n")
        self.put("START-HERE.md", "# Old start\n")
        self.put("repair-0.2.0/file.txt", "kept\n")
        self.put("medicycler-github/readme.md", "# Other project\n\nkangaroo\n")
        self.put("loose.txt", "loose\n")

    def put(self, rel, text, root=None):
        path = (root or self.root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def preview(self):
        return upkeep.preview(self.root)

    def apply(self):
        target, plan = self.preview()
        upkeep.apply(self.root, target, plan["id"])
        return target, plan


class PreviewTests(Fixture):
    def test_preview_writes_only_the_plan(self):
        before = snapshot(self.root)
        target, plan = self.preview()
        after = snapshot(self.root)
        self.assertEqual(set(after) - set(before), {"reports/cleanup-preview.md"})
        self.assertEqual({k: after[k] for k in before}, before)
        self.assertFalse((self.root / upkeep.HOME_DIR).exists())
        moves = {row["src"]: row["dst"] for row in plan["moves"]}
        self.assertEqual(moves["reports"], "docs/reports")
        self.assertEqual(moves["kit-release.zip"], "archive/releases/kit-release.zip")
        self.assertEqual(moves["handoff"], "archive/reviews/handoff")
        self.assertNotIn("medicycler-github", moves)
        self.assertEqual(plan["unexpected"], ["loose.txt"])
        self.assertIn("--approve " + plan["id"], target.read_text(encoding="utf-8"))

    def test_folder_used_by_a_program_stays(self):
        self.put("medicycler-github/run.sh", f'#!/bin/sh\ncat "{self.root}/handoff/plan.txt"\n')
        _, plan = self.preview()
        self.assertIn("run.sh uses it", plan["held"]["handoff"])
        self.assertNotIn("handoff", [row["src"] for row in plan["moves"]])

    def test_outside_setting_holds_an_item_and_shows_no_other_text(self):
        self.put(".zshrc", f'export TOKEN=hunter2\nsource "{self.root}/handoff/plan.txt"\n', root=self.home)
        target, plan = self.preview()
        self.assertIn("~/.zshrc", plan["held"]["handoff"])
        self.assertNotIn("hunter2", target.read_text(encoding="utf-8"))

    def test_folder_with_a_checkout_stays(self):
        self.put("Nexus_Review_Old/inner/.git", "gitdir: /somewhere\n")
        _, plan = self.preview()
        self.assertIn("Git checkout", plan["held"]["Nexus_Review_Old"])

    def test_references_that_would_break_are_listed(self):
        self.put("index.md", "[old](Nexus_Review_Old/notes.md)\n")
        _, plan = self.preview()
        self.assertIn(("index.md", "Nexus_Review_Old"), [(b["file"], b["item"]) for b in plan["breaks"]])
        # Two folders that move together keep their links.
        self.assertNotIn("reports/plan.md", [b["file"] for b in plan["breaks"]])


    def test_current_notes_that_would_point_at_the_old_place_are_called_out(self):
        self.put("medicycler-github/status.md", f"Kit: `{self.root}/handoff/plan.txt`\n")
        target, plan = self.preview()
        self.assertIn("handoff", [row["src"] for row in plan["moves"]])
        section = target.read_text(encoding="utf-8").split("### Look at these first")[1].split("### Because")[0]
        self.assertIn("medicycler-github/status.md", section)


class ApplyTests(Fixture):
    def test_apply_then_undo_restores_every_path_and_hash(self):
        target, plan = self.preview()
        before = snapshot(self.root)
        upkeep.apply(self.root, target, plan["id"])
        visible = sorted(p.name for p in self.root.iterdir()
                         if not p.name.startswith(".") and not upkeep.is_hidden(p))
        expected = sorted(["START_HERE.md", "AGENTS.md", *upkeep.COMMANDS, "docs", "archive", "medicycler-github",
                           "loose.txt"] + ([] if hasattr(os, "chflags") else ["repair-0.2.0"]))
        self.assertEqual(visible, expected)
        for name in upkeep.COMMANDS:
            self.assertEqual((self.root / name).stat().st_mode & 0o777, 0o755)
        self.assertEqual(upkeep.undo(self.root)[0], [])
        self.assertEqual(snapshot(self.root), before)

    def test_changed_source_is_refused_and_nothing_moves(self):
        target, plan = self.preview()
        self.put("handoff/plan.txt", "changed\n")
        before = snapshot(self.root)
        with self.assertRaisesRegex(SystemExit, "handoff changed"):
            upkeep.apply(self.root, target, plan["id"])
        self.assertEqual(snapshot(self.root), before)

    def test_wrong_approval_or_edited_plan_is_refused(self):
        target, plan = self.preview()
        with self.assertRaisesRegex(SystemExit, "does not match"):
            upkeep.apply(self.root, target, "0" * 12)
        target.write_text(target.read_text(encoding="utf-8").replace('"dst": "docs/reports"', '"dst": "x"'),
                          encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "changed after"):
            upkeep.apply(self.root, target, plan["id"])

    def test_never_overwrites(self):
        target, plan = self.preview()
        self.put("archive/releases/kit-release.zip", "another")
        with self.assertRaisesRegex(SystemExit, "already exists"):
            upkeep.apply(self.root, target, plan["id"])
        self.assertEqual((self.root / "archive/releases/kit-release.zip").read_text(), "another")

    def test_second_preview_and_refresh_change_nothing(self):
        self.apply()
        _, plan = self.preview()
        self.assertEqual((plan["moves"], plan["hide"] if hasattr(os, "chflags") else [], plan["create"]), ([], [], []))
        docsite.refresh(self.root)
        before = snapshot(self.root)
        state = upkeep.state_path(self.root).read_bytes()
        self.assertEqual(docsite.refresh(self.root)[-1], "0 files written, 0 documents re-indexed.")
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(upkeep.state_path(self.root).read_bytes(), state)

    def test_refresh_and_lookup_wait_for_an_approved_cleanup(self):
        before = snapshot(self.root)
        for command in (["refresh"], ["toc"]):
            with self.assertRaisesRegex(SystemExit, "not been tidied"):
                upkeep.main(["--root", str(self.root), *command])
        self.assertEqual(snapshot(self.root), before)


class RefreshTests(Fixture):
    def setUp(self):
        super().setUp()
        self.apply()

    def test_inbox_takes_only_old_loose_files_nobody_names(self):
        self.put("named.txt", "keep me\n")
        self.put("docs/uses.md", "# Uses\n\nSee named.txt for details.\n")
        docsite.refresh(self.root)
        self.assertTrue((self.root / "loose.txt").exists(), "younger than a day")
        docsite.refresh(self.root, now=LATER)
        self.assertTrue((self.root / "archive/inbox/loose.txt").exists())
        self.assertTrue((self.root / "named.txt").exists())
        self.assertEqual(upkeep.undo(self.root)[0], [])
        self.assertTrue((self.root / "loose.txt").exists())
        self.assertTrue((self.root / "docs/reports/plan.md").exists(), "undo reverses one step at a time")

    def test_hand_written_text_is_never_overwritten(self):
        start = self.root / "START_HERE.md"
        start.write_text("My own line.\n" + start.read_text(encoding="utf-8"), encoding="utf-8")
        self.put("docs/new.md", "# Brand new\n")
        docsite.refresh(self.root)
        text = start.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("My own line.\n"))
        self.assertIn("Brand new", text)
        start.write_text(text.replace("## Look something up", "## My heading"), encoding="utf-8")
        edited = start.read_bytes()
        self.put("docs/newer.md", "# Newer page\n")
        report = docsite.refresh(self.root)
        self.assertEqual(start.read_bytes(), edited)
        self.assertIn("Newer page", (self.root / "START_HERE.new.md").read_text(encoding="utf-8"))
        self.assertTrue(any("edited by hand" in line for line in report))
        self.assertLessEqual(len(text.splitlines()), 100)

    def test_pages_cards_and_flags(self):
        card = (self.root / "docs/data/reports/result.json.md").read_text(encoding="utf-8")
        self.assertIn("Run 7", card)
        self.assertIn("`secretvalue`", card)
        self.assertNotIn("zebra-91", card)
        self.assertTrue((self.root / "docs/reports/result.json").exists())
        page = (self.root / "docs/index.html").read_text(encoding="utf-8")
        self.assertIn("Measure the retry timeout.", page)
        self.assertNotIn("walrus", page)
        self.put("docs/broken.md", "# B\n\n[gone](nowhere.md) <script>x</script>\n")
        report = docsite.refresh(self.root)
        self.assertTrue(any("docs/broken.md:3" in line for line in report))
        self.assertNotIn("<script>x", (self.root / "docs/index.html").read_text(encoding="utf-8"))

    def test_lookup(self):
        lookup.update(self.root)
        rows = lookup.search(self.root, "retry timeout")
        self.assertEqual(lookup.label(rows[0]), "docs/reports/plan.md:5-7 #next-steps")
        fallback = lookup.search(self.root, "retry timeout", fts=False)
        self.assertEqual(lookup.label(fallback[0]), lookup.label(rows[0]))
        self.assertEqual(lookup.search(self.root, "walrus"), [])
        self.assertTrue(lookup.label(lookup.search(self.root, "walrus", archived=True)[0]).endswith("[historical]"))
        self.assertEqual(lookup.search(self.root, "kangaroo", archived=True), [])
        lookup.search(self.root, 'a "quoted" AND (odd) NEAR: query*')
        self.assertTrue(lookup.get(self.root, "docs/reports/plan.md#next-steps").startswith("docs/reports/plan.md:5-7\n"))
        self.assertIn("Next steps", lookup.get(self.root, "docs/reports/plan.md#plan"))
        with self.assertRaisesRegex(SystemExit, "historical"):
            lookup.get(self.root, "archive/reviews/Nexus_Review_Old/notes.md")
        for budget in (20, 60, 500):
            out = lookup.context(self.root, "retry timeout notes garden", budget)
            self.assertTrue(out.startswith("docs/"))
            self.assertLessEqual(len(out), budget * 4 + 40)

    def test_bare_headings_are_not_results_but_name_their_subsections(self):
        self.put("docs/gates.md", "# Narwhal gates\n\n## Evidence\n\nNone recorded yet.\n")
        lookup.update(self.root)
        for fts in (True, False):
            rows = lookup.search(self.root, "narwhal evidence", fts=fts)
            self.assertEqual([lookup.label(r) for r in rows], ["docs/gates.md:3-5 #evidence"])

    def test_secrets_are_not_indexed(self):
        self.put("docs/keys.md", "# Keys\n\naws AKIA" + "ABCDEFGHIJKLMNOP marmoset\n")
        self.put("docs/.env", "PASSWORD=marmoset\n")
        lookup.update(self.root)
        self.assertEqual(lookup.search(self.root, "marmoset", archived=True), [])

    def test_commands_run(self):
        stub = self.base / "bin"
        self.put("open", "#!/bin/sh\necho opened $1\n", root=stub).chmod(0o755)
        env = {**os.environ, "PATH": f"{stub}:{os.environ['PATH']}", "SHELL": "/usr/bin/true"}
        for name in upkeep.COMMANDS:
            done = subprocess.run([str(self.root / name)], cwd=self.base, env=env, capture_output=True, text=True)
            self.assertIn("opened docs/index.html", done.stdout, done.stderr)
            self.assertNotIn("Refresh failed", done.stdout, done.stderr)
        done = subprocess.run([str(self.root / ".librarian/lib"), "find", "retry"], capture_output=True, text=True)
        self.assertIn("docs/reports/plan.md:", done.stdout, done.stderr)


class CommandRoutingTests(unittest.TestCase):
    def test_folder_goes_to_the_organizer_and_subcommands_stay(self):
        with tempfile.TemporaryDirectory() as folder:
            for argv in ([folder], ["--plan", "p", folder], [f"--apply={folder}"], ["--preview", folder], ["upkeep", "toc"]):
                with mock.patch.object(tidy, "main", return_value=42) as organizer:
                    self.assertEqual(cli.main(argv), 42, argv)
                    organizer.assert_called_once_with(argv)
        for argv in (["search", "x"], ["docs", "status"], ["organize"], ["--help"], ["/no/such/folder"], []):
            self.assertFalse(cli.for_the_organizer(argv), argv)

    def test_run_list_names_scripts_that_moved_into_scripts(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "project"
            source.mkdir()
            (source / "README.md").write_text("# P\n", encoding="utf-8")
            (source / "start.sh").write_text("#!/bin/sh\necho hi\n", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(tidy.main([str(source), "--out", str(Path(folder) / "copy")]), 0)
            page = (Path(folder) / "copy/START_HERE.md").read_text(encoding="utf-8")
            self.assertTrue((Path(folder) / "copy/scripts/start.sh").exists())
            self.assertIn("scripts/start.sh", page.split("## How to run it")[1].split("##")[0])


if __name__ == "__main__":
    unittest.main()
