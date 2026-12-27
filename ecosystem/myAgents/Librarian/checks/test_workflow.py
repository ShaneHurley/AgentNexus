import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from engine.runtime import Run, size, digest, canonical
from engine.source import preview,copy_plan
from engine.catalog import Catalog,ref
from engine.nexus_bridge import augment
from engine.writing import guide,status
from engine.inspectors import smoke,SAMPLE


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name).resolve()
        for mod in ('engine.catalog','engine.source','engine.writing','engine.runtime'):
            ctx=patch(mod+'.HOME',self.home/'out')
            ctx.start()
            self.addCleanup(ctx.stop)
        self.root=self.home/"A project"
        self.root.mkdir()
        self.file=self.root/"queue_policy.py"
        self.file.write_bytes((SAMPLE/self.file.name).read_bytes())
        self.run=Run(defaults={})

    def test_scope_and_source(self):
        (self.root/'.env').write_text('private')
        (self.root/'secret.md').write_text('sk_'+'live_'+'a'*30)
        (self.root/'archive').mkdir()
        (self.root/'archive/obsolete.md').write_text('obsolete')
        (self.root/'also.md').symlink_to(self.file)
        before=self.file.read_bytes()
        with Catalog(self.root,self.run) as db:
            self.assertEqual(db.stats['files'],1)
            self.assertEqual(db.refresh()['changed'],0)
            self.assertFalse(db.search('obsolete'))
            self.assertEqual(db.select('reserve_questions')['body'], '\n'.join(before.decode().splitlines()[3:]))
            self.assertEqual(self.file.read_bytes(),before)
            self.assertFalse((self.root/'.librarian').exists())

    def test_review_and_history(self):
        with Catalog(self.root,self.run) as db:
            s=db.select('reserve_questions')
            a=db.draft(s)
            self.assertEqual(a,db.draft(s))
            self.assertNotIn('answer',db.lookup('reserve_questions')[0])
            db.decide(a['id'],True)
            for term in [a['note']['key'],'reserve_questions','reserve questions']:
                result=db.lookup(term)
                self.assertEqual(result[0]['answer'],a['note']['answer'])
                self.assertEqual(db.lookup(term,size(result)),result)
                self.assertNotEqual(db.lookup(term,size(result)-1),result)
                self.assertIsNone(db.lookup(term,1))
            original=self.file.read_bytes()
            self.file.write_bytes(original+b'\n# revision')
            with self.assertRaises(ValueError):
                db.lookup(a['note']['key'])
            db.refresh()
            self.assertEqual(db.db.execute("SELECT state FROM notes").fetchone()[0],'stale')
            self.file.unlink()
            db.refresh()
            self.assertFalse(db.search('reserve_questions'))
            self.file.write_bytes(original)
            db.refresh()
            self.assertEqual(len(db.history()),4)
            self.assertEqual(db.draft(db.select('reserve_questions'))['state'],'draft')

    def test_separate_projects_and_rejection(self):
        with Catalog(self.root,self.run) as db:
            draft=db.draft(db.select('reserve_questions'))
            self.assertEqual(db.decide(draft['id'],False),'rejected')
            self.assertNotIn("answer",db.lookup('reserve_questions')[0])
        other=self.home/'other'
        other.mkdir()
        with Catalog(other,self.run) as child:
            self.assertFalse(child.search("reserve_questions"))
            self.assertNotEqual(db.db_path,child.db_path)

    def test_document_pair_preserves_independent_evidence_and_review(self):
        from engine.cli import execute, parser
        args = parser().parse_args(["--use", "compress=verbatim", "document",
                                    str(self.root), "reserve_questions"])
        with patch("engine.writing.voice_draft", side_effect=AssertionError("must stay offline")):
            result = execute(args)
        ai, human = result["ai"], result["human"]
        self.assertEqual((ai["state"], human["status"]), ("draft", "draft"))
        self.assertEqual(ai["id"], human["ai_proposal"])
        for field in ("source", "sha256"):
            self.assertEqual(ai["note"][field], human[field])
        folder = Path(human["folder"])
        locked = Run(lock=json.loads((folder / "run.lock.json").read_bytes()),
                     roles={"extract", "rank", "ai", "compress", "human"})
        with Catalog(self.root, locked) as db:
            self.assertIn("excerpt", db.lookup("reserve_questions")[0])
            self.assertTrue(status(db)[0]["guide_unchanged"])
            (folder / "guide.md").write_text("edited manually")
            self.assertFalse(status(db)[0]["guide_unchanged"])
            self.assertEqual(db.decide(ai["id"], True), "accepted")
            self.file.write_text("def other(): pass")
            db.refresh()
            self.assertFalse(status(db)[0]["source_current"])
            self.assertIsNone(db.lookup("reserve_questions"))

    def test_forged_sections_and_ambiguous_definitions(self):
        with Catalog(self.root, self.run) as db:
            section = db.select("reserve_questions")
            fake = dict(section, body="def reserve_questions(): return 999")
            with self.assertRaisesRegex(ValueError, "indexed source"):
                db.draft(fake)
            with self.assertRaisesRegex(ValueError, "indexed source"):
                guide(db, fake, "maintainers")
            self.assertEqual(db.db.execute("select count(*) from notes").fetchone()[0], 0)
            (self.root / "second.py").write_bytes(self.file.read_bytes())
            db.refresh()
            with self.assertRaisesRegex(ValueError, "Ambiguous"):
                db.select("reserve_questions")
            paths = {hit["path"] for hit in db.search("reserve_questions", distinct_text=False)}
            self.assertEqual(paths, {"queue_policy.py", "second.py"})
            self.assertEqual(db.select(ref(section))["body"], section["body"])

    def test_cache_renames_deletions_changes_and_project_identity(self):
        from threading import Lock
        cache = (Lock(), {}, self.home / "cache")
        def ask(question):
            return augment(self.run, "Read\nQUESTION\n" + question, self.root,
                           "job/look-1", cache=cache)
        self.assertIn("queue_policy.py:4-14", ask("reserve_questions"))
        self.file.write_text("def replaced(): return 25")
        self.assertNotIn("LOCAL EXCERPTS", ask("reserve_questions"))
        self.assertIn("return 25", ask("replaced"))
        new = self.root / "added.py"
        self.file.rename(new)
        self.assertIn("added.py:1-1", ask("replaced"))
        new.unlink()
        self.assertNotIn("LOCAL EXCERPTS", ask("replaced"))
        other = self.home / "other"
        other.mkdir()
        with self.assertRaisesRegex(ValueError, "another project"):
            Catalog(other, self.run, db_path=next(cache[2].glob("*.sqlite")))

    def test_secret_check_follows_file_type_on_rename(self):
        extra = self.root / "constants.py"
        extra.write_text("password = variable_name")
        with Catalog(self.root, self.run) as db:
            self.assertTrue(db.search("variable_name"))
            extra.rename(self.root / "config.txt")
            db.refresh()
            self.assertIn("config.txt", db.excluded)
            self.assertFalse(db.search("variable_name"))

    def test_live_response_checks_and_source_derived_signature(self):
        with Catalog(self.root, self.run) as db:
            s = db.select("reserve_questions")
            for text in ("No citation", ref(s) + "\n\n```python\ndef reserve_questions(a,b)\n```",
                         ref(s) + "\n" + self.run.load("myVoice")["technical"]):
                with patch("engine.writing.voice_draft", return_value=(text, "stub")):
                    with self.assertRaises(ValueError):
                        guide(db, s, "reviewer", "stub")
            self.assertEqual(status(db), [])
            with patch("engine.writing.voice_draft", return_value=(ref(s) + "\nCOMMENT: NONE", "stub")):
                folder = Path(guide(db, s, "reviewer", "stub")["folder"])
            self.assertIn(s["body"].splitlines()[0], (folder / "guide.md").read_text())
            self.assertEqual((folder / "comment.txt").read_text(), "")

    def test_copy_is_bound_to_preview(self):
        plan=preview(self.run,self.root)
        dest=self.home/'copy'
        before=self.file.read_bytes()
        with self.assertRaises(ValueError):
            copy_plan(self.run,self.root,'wrong',dest)
        self.assertFalse(dest.exists())
        self.file.write_text("changed")
        with self.assertRaises(ValueError):
            copy_plan(self.run,self.root,plan['approval'],dest)
        self.file.write_bytes(before)
        copy_plan(self.run,self.root,plan['approval'],dest)
        self.assertEqual((dest/plan['files'][0]['target']).read_bytes(),before)
        self.assertEqual(self.file.read_bytes(),before)
        for folder in [dest,self.root/'output']:
            with self.assertRaises(ValueError):
                copy_plan(self.run,self.root,plan['approval'],folder)

    def test_untrusted_lookup_prompt(self):
        prompt="Answer from evidence\nQUESTION\nreserve_questions"
        self.assertEqual(augment(self.run,prompt,self.root,'worker'),prompt)
        self.assertIn("queue_policy.py:4-14",augment(self.run,prompt,self.root,'worker/look-1'))
        self.assertEqual(augment(self.run,prompt,self.root,'worker/look-2',1),prompt)

    def test_fences_and_conditional_symbols(self):
        extract=self.run['extract']
        text="- " + chr(96)*3+"python\n  # ignore\n  "+chr(96)*3+"\n# Visible\nBody"
        units=extract('guide.md',text)
        self.assertIn('Visible',[u['title'] for u in units])
        self.assertNotIn('ignore',[u['title'] for u in units])
        units=extract('p.py','if flag:\n    class A:\n        if flag:\n            def f(self): pass\n')
        self.assertIn('A.f',[u['symbol'] for u in units])

    def test_changed_plugin_lock(self):
        self.run.load('myVoice')
        replay=Run(lock=self.run.lock)
        self.assertEqual(replay.lock,self.run.lock)
        for role,name in [('rank','plain'),('compress','verbatim')]:
            alt=Run({role:name},defaults={})
            smoke(alt)
            self.assertNotEqual(alt.identity(role),self.run.identity(role))
        self.run.lock['parts']['ai']['sha256']='wrong'
        with self.assertRaises(ValueError):
            Run(lock=self.run.lock)

    def test_draft_assets_and_staleness(self):
        with Catalog(self.root,self.run) as db:
            s=db.select('reserve_questions')
            draft=guide(db,s,'maintainers')
            folder=Path(draft['folder'])
            self.assertIn(ref(s),(folder/'guide.md').read_text())
            self.assertIn("return", (folder/'flow.mmd').read_text())
            self.assertEqual(self.run.lock,json.loads((folder/'run.lock.json').read_text()))
            self.assertTrue(status(db)[0]['source_current'])
            self.assertTrue(status(db)[0]['writer_and_voice_current'])
            with patch("engine.writing.Run", side_effect=OSError("unavailable")):
                self.assertIsNone(status(db)[0]['writer_and_voice_current'])
            if draft['html']:
                self.assertNotIn('@import',(folder/'flow.svg').read_text())
            self.file.write_text('new behavior')
            db.refresh()
            self.assertFalse(status(db)[0]['source_current'])

    def test_persistent_and_temporary_switches(self):
        from engine.cli import execute, parser
        from engine.runtime import active
        def command(*args):
            return execute(parser().parse_args(args))
        with patch('engine.cli.HOME', self.home/'out'):
            before = command("lock")
            command("switch", "compress=verbatim")
            self.assertEqual(active(), {"compress":"verbatim"})
            current = command("doctor")["lock"]
            self.assertNotEqual(before["parts"]["compress"], current["parts"]["compress"])
            alt = command("--use", "compress=compact", "lock")
            self.assertEqual(alt, before)
            saved = self.home / "saved.json"
            saved.write_text(json.dumps(before))
            self.assertEqual(command("--lock", str(saved), "lock"), before)
            with self.assertRaises((KeyError, ValueError)):
                command("switch", "compress=missing")
            with patch('engine.cli.smoke', side_effect=ValueError("failed check")):
                with self.assertRaises(ValueError):
                    command("switch", "compress=compact")
            self.assertEqual(command("lock"), current)
            command("switch", "compress=compact")
            self.assertEqual(command("lock"), before)

    def test_isolated_component_checks_load_only_selected_implementation(self):
        from engine.cli import execute, parser
        from engine.runtime import SIGNATURES
        from registry.releases import read_file
        for role in SIGNATURES:
            with self.subTest(role=role), patch("engine.runtime.read_file", wraps=read_file) as read:
                result = execute(parser().parse_args(["check", role]))
                self.assertEqual(result["status"], "ok")
                self.assertEqual(read.call_count, 1)

    def test_real_nexus_helper_hook_and_restoration_without_model_calls(self):
        from engine.nexus_bridge import connect, launch
        nx = connect()
        prompt = "Check local files\nQUESTION\nreserve_questions"
        def exercise(argv):
            worker = nx.Callers(nx.BOOK / "models.toml", self.home, nx.LIMITS,
                                lambda *a, **k: None, lambda: False)
            worker.helper_context = nx.HELPER_CONTEXT
            with patch.object(worker, "ask", side_effect=[
                    ("LOOK UP: reserve_questions", "test"), ("answer", "test"), ("done", "test")]) as ask:
                worker.think(["test"], "Check local files", self.root, "build")
                question = ask.call_args_list[1].args[1]
                self.assertIn("queue_policy.py:4-14", question)
                self.assertEqual(question.count("LOCAL EXCERPTS"), 1)
                self.assertNotIn("LOCAL EXCERPTS", ask.call_args_list[0].args[1])
            return 0
        before = nx.Callers.ask
        with patch.object(nx, "main", side_effect=exercise):
            self.assertEqual(launch(self.run, ["test"]), 0)
        self.assertIs(nx.Callers.ask, before)
        self.assertIsNone(nx.HELPER_CONTEXT)

    def test_accepted_notes_are_scoped_to_their_compressor(self):
        with Catalog(self.root, self.run) as db:
            note = db.draft(db.select("reserve_questions"))
            db.decide(note["id"], True)
        alternative = Run({"compress":"verbatim"}, defaults={})
        with Catalog(self.root, alternative) as db:
            self.assertIn("excerpt", db.lookup("reserve_questions")[0])
        with Catalog(self.root, self.run) as db:
            self.assertIn("answer", db.lookup("reserve_questions")[0])

    def test_lookup_priority_and_fts_accepted_note(self):
        query = "shared budget queue lock"
        with Catalog(self.root, self.run) as db:
            before = db.lookup(query)
            self.assertIn("excerpt", before[0])
            note = db.draft(db.select("reserve_questions"))
            db.decide(note["id"], True)
            after = db.lookup(query)
            self.assertIn("answer", after[0])
            self.assertEqual(after[0]["key"], note["note"]["key"])
            self.assertNotIn("excerpt", after[0])
            # Exact topic key returns the accepted note directly.
            by_key = db.lookup(note["note"]["key"])
            self.assertEqual(by_key[0]["key"], note["note"]["key"])
            self.assertIn("answer", by_key[0])
        alternative = Run({"compress": "verbatim"}, defaults={})
        with Catalog(self.root, alternative) as db:
            self.assertIn("excerpt", db.lookup(query)[0])

    def test_clean_stdout_on_progress_and_ranker_swaps(self):
        import io
        from contextlib import redirect_stdout
        from engine import source as src_mod

        def noisy_survey(root, exclude=()):
            print("Progress: 1000 files read", flush=True)
            return {"queue_policy.py": self.file.stat().st_size}, {}

        buf = io.StringIO()
        with patch.object(src_mod.tidy, "survey", side_effect=noisy_survey), redirect_stdout(buf):
            files, _ = src_mod.inventory(self.root)
        self.assertEqual(buf.getvalue(), "")
        self.assertIn("queue_policy.py", files)

        for rank_name in ("plain", "lexical", "weighted"):
            alt = Run({"rank": rank_name}, defaults={})
            smoke(alt)

    def test_layered_orchestration_dry_run_and_cached_lookup(self):
        import subprocess
        from engine.nexus_bridge import augment

        db_file = self.home / "cached.sqlite"
        with Catalog(self.root, self.run, db_path=db_file) as db1:
            self.assertEqual(db1.stats["files"], 1)
        # Reopening an existing db_path reuses unchanged spans.
        with Catalog(self.root, self.run, db_path=db_file) as db2:
            self.assertEqual(db2.stats["changed"], 0)
            self.assertEqual(db2.select("reserve_questions")["symbol"], "reserve_questions")
        from threading import Lock
        prompt = "Answer strictly.\nQUESTION\nreserve_questions"
        res = augment(self.run, prompt, self.root, "core/look-1", cache=(Lock(), {}, self.home / "cache"))
        self.assertIn("LOCAL EXCERPTS", res)

        lib_root = Path(__file__).resolve().parents[1]
        proc = subprocess.run(
            [str(lib_root / "agents"), "nexus", "run", "system-review", "Verify dry run", "--dry-run"],
            cwd=lib_root, capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for step_id in ("core-pack", "runtime-evidence", "verdict"):
            self.assertIn(step_id, proc.stdout)
