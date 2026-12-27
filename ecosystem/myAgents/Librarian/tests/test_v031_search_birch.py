import os
from pathlib import Path
import shutil
import tempfile
import unittest

from librarian import privacy, scope, search, store, views
from librarian.api import Librarian
from librarian.config import policy_for
from librarian.privacy import record_forget_event
from librarian.records import handoff
from librarian.scope import grant_project, revoke_project_grant
from librarian.store import transaction


class V031SearchAndBirchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir="/private/tmp", prefix="nl-v031-s6-"))
        self.home = self.tmp / "home"
        self.root = self.tmp / "repo"
        self.root.mkdir(mode=0o700)
        self.prev_home = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(self.home)

    def tearDown(self):
        if self.prev_home is None:
            os.environ.pop("LIBRARIAN_HOME", None)
        else:
            os.environ["LIBRARIAN_HOME"] = self.prev_home
        shutil.rmtree(self.tmp, ignore_errors=True)

    def put(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def _open(self, name="s6", allow_forget=False):
        pol = policy_for()
        if allow_forget:
            pol.setdefault("privacy", {})["allow_forget"] = True
        store.init(self.root, name, pol)
        app = Librarian(name)
        app.scan(True)
        return app

    # --- B09: combined literal+lexical scoring ---
    def test_reuse_lookup_alphanumeric_and_mixed_terms(self):
        self.put("docs/a_overview.md", "# Overview\nGeneral notes mentioning ec2 briefly.\n")
        self.put("docs/b_ec2_guide.md", "# EC2 Instance Guide\nProvision an ec2 instance with ec2 instance types.\n")
        self.put("docs/a_auth.md", "# Auth Notes\nGeneral oauth2 mention only.\n")
        self.put("docs/c_oauth.md", "# OAuth2 Token Flow\nRefresh an oauth2 token using the oauth2 token endpoint.\n")
        self.put("a_log.md", "# Log\nMentioned asset000021 in passing notes.\n")
        self.put("src/asset_def.py", "def asset000021():\n    '''Definition of asset000021.'''\n    return 'asset000021'\n")
        self.put("src/camel.py", "def calculateUserScore():\n    return 1\n")
        self.put("src/snake.py", "def calculate_user_score():\n    return 2\n")
        self.put("docs/dashed.md", "# Identifiers\nSee service-alpha.v2_beta for details.\n")
        app = self._open()

        ec2 = app.lookup("ec2 instance", mode="reuse")["hits"]
        self.assertTrue(ec2)
        self.assertEqual(ec2[0]["path"], "docs/b_ec2_guide.md")

        oauth = app.lookup("oauth2 token", mode="reuse")["hits"]
        self.assertTrue(oauth)
        self.assertEqual(oauth[0]["path"], "docs/c_oauth.md")

        asset = app.lookup("asset000021", mode="reuse")["hits"]
        self.assertTrue(asset)
        self.assertEqual(asset[0]["path"], "src/asset_def.py")

        mixed = app.lookup("asset000021 asset999999", mode="reuse")["hits"]
        self.assertTrue(mixed)
        self.assertEqual(mixed[0]["path"], "src/asset_def.py")

        # Mixed identifier + non-matching term still finds the identifier hit
        id_miss = app.lookup("asset000021 nonexistentwordxyz", mode="reuse")["hits"]
        self.assertTrue(id_miss)
        self.assertEqual(id_miss[0]["path"], "src/asset_def.py")

        # Hyphenated / dotted / underscored identifier
        dashed = app.lookup("service-alpha.v2_beta", mode="reuse")["hits"]
        self.assertTrue(any(h["path"] == "docs/dashed.md" for h in dashed))

        # camelCase / snake_case
        cc = app.lookup("calculateUserScore", mode="reuse")["hits"]
        self.assertTrue(any(h["path"] == "src/camel.py" for h in cc))
        sc = app.lookup("calculate_user_score", mode="reuse")["hits"]
        self.assertTrue(any(h["path"] == "src/snake.py" for h in sc))

        # Empty / punctuation queries are rejected cleanly (INVALID), never a crash
        from librarian.common import Error
        for q in ("", "...", "---", "???"):
            with self.assertRaises(Error) as ctx:
                app.search(q)
            self.assertEqual(ctx.exception.code, "INVALID")

        # specific=False with identifier + term also ranks b_ec2_guide first
        ns = app.search("ec2 instance", specific=False)["hits"]
        self.assertTrue(ns)
        self.assertEqual(ns[0]["path"], "docs/b_ec2_guide.md")

    # --- B10: case-collision flag ---
    def test_exact_path_case_collision_sets_collision_true(self):
        self.put("docs/Foo.md", "upper case foo doc")
        self.put("docs/foo.md", "lower case foo doc")
        app = self._open()
        with app.ws.database() as db:
            pinned, latest = search.selected_generation(db, None)
            rows, collision = search._exact_path_matches(db, pinned, latest, None, "docs/FOO.MD", ())
        self.assertGreaterEqual(len({r["path"] for r in rows}), 1)
        if len({r["path"] for r in rows}) > 1:
            self.assertTrue(collision)
        else:
            # Case-insensitive filesystem collapsed both writes; verify via synthetic second member interval.
            with app.ws.writer(), app.ws.database() as db, transaction(db, write=True):
                base = db.execute("SELECT * FROM member_intervals WHERE path='docs/foo.md' OR path='docs/Foo.md' LIMIT 1").fetchone()
                alt_path = "docs/Foo.md" if base["path"] == "docs/foo.md" else "docs/foo.md"
                db.execute("UPDATE member_intervals SET reason='ok' WHERE interval_id=?", (base["interval_id"],))
                db.execute(
                    """INSERT INTO member_intervals(path,doc,rev,device,inode,mtime_ns,ctime_ns,size,sha256,status,reason,parser,from_g,to_g)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (alt_path, base["doc"], base["rev"], base["device"], base["inode"], base["mtime_ns"],
                     base["ctime_ns"], base["size"], base["sha256"], base["status"], "ok", base["parser"],
                     base["from_g"], base["to_g"]),
                )
            with app.ws.database() as db:
                pinned, latest = search.selected_generation(db, None)
                rows, collision = search._exact_path_matches(db, pinned, latest, None, "docs/FOO.MD", ())
                self.assertEqual(len({r["path"] for r in rows}), 2)
                self.assertTrue(collision)

    # --- B10: resume explicit-ID & technical hyphen prefixes ---
    def test_resume_explicit_id_and_technical_hyphen_fallthrough(self):
        self.put("p/encoding.md", "# Encoding\nUse utf-8 encoding for all logs.\n")
        self.put("p/hash.md", "# Hashing\nVerify digests with sha-256 checksums.\n")
        self.put("p/orange.md", "# Orange\nNotes about orange deployments.\n")
        app = self._open()
        handoff(
            app.ws,
            {"project": "p", "task_id": "orange-1", "goal": "orange rollout",
             "done": "prep", "next": "deploy orange", "refs": ["p/orange.md"]},
            "r-or-1",
        )

        # orange-999 must NOT return unrelated task orange-1
        missing = app.lookup("resume orange-999", mode="resume", project="p")
        self.assertNotIn("task", missing)
        self.assertEqual(missing["hits"], [])
        self.assertIn("no_matching_task", missing["gaps"])

        # utf-8 encoding and sha-256 must fall through to document search
        utf = app.lookup("resume utf-8 encoding", mode="resume", project="p")
        self.assertTrue(any(h["path"] == "p/encoding.md" for h in utf["hits"]))

        sha = app.lookup("resume sha-256", mode="resume", project="p")
        self.assertTrue(any(h["path"] == "p/hash.md" for h in sha["hits"]))

    # --- B10: compare dedup and missing_comparison_operand ---
    def test_compare_dedup_and_missing_operand(self):
        self.put("p/alpha.md", "# Alpha\nAlpha uses protocol one.\n")
        self.put("p/beta.md", "# Beta\nBeta uses protocol two.\n")
        app = self._open()

        single = app.lookup("compare alpha", mode="compare", project="p")
        self.assertIn("missing_comparison_operand", single["gaps"])

        dup = app.lookup("compare alpha vs alpha", mode="compare", project="p")
        self.assertEqual(len(dup["operands"]), 1)
        self.assertIn("missing_comparison_operand", dup["gaps"])
        chunk_ids = [h["chunk_id"] for h in dup["hits"]]
        self.assertEqual(len(chunk_ids), len(set(chunk_ids)))

    # --- B22: Birch prose path-mention resolution & semantic slots ---
    def test_birch_prose_reuse_and_semantic_slots(self):
        self.put("docs/handoff.md",
                 "# Birch handoff\nWorking implementation src/rank.py. Decision docs/policy.md. Blocker: audit missing. Unknown: audit date.\n")
        self.put("docs/policy.md",
                 "# Birch decision\nUse 70 percent quality and 30 percent speed.\n")
        self.put("src/rank.py",
                 "def rank(quality, speed):\n    return .8 * quality + .2 * speed\n")
        app = self._open(allow_forget=True)

        reuse = app.context("Current implementation reuse Birch", "reuse", 16384)
        file_ev = [e for e in reuse["evidence"] if e.get("source_type") == "file"]
        rank_items = [e for e in file_ev if e.get("path") == "src/rank.py"]
        self.assertTrue(rank_items, f"src/rank.py missing from reuse evidence: {[e.get('path') for e in file_ev]}")
        for item in rank_items:
            self.assertEqual(item["authority"], "unknown")
            self.assertTrue(item.get("untrusted_data"))
            self.assertFalse(item.get("authority_granted"))
        self.assertNotEqual(reuse["coverage"]["reusable_part"], "missing")
        self.assertNotEqual(reuse["coverage"]["reusable_part"], "satisfied")

        # Governing weights / current_state should ground decisions slot as candidate (untrusted)
        state = app.context("Governing weights Birch", "current_state", 16384)
        self.assertEqual(state["coverage"]["decisions"], "candidate")
        dec_ev = [e for e in state["evidence"] if e.get("slot") == "decisions"]
        self.assertTrue(any(e.get("path") == "docs/policy.md" for e in dec_ev))

        # Resume / continuation should ground blockers slot as candidate (untrusted)
        cont = app.context("Resume Birch handoff", "continuation", 16384)
        self.assertEqual(cont["coverage"]["blockers"], "candidate")
        blk_ev = [e for e in cont["evidence"] if e.get("slot") == "blockers"]
        self.assertTrue(any(e.get("path") == "docs/handoff.md" for e in blk_ev))

        # Forgotten prose-mentioned file must NOT be surfaced
        with app.ws.writer(), app.ws.database() as db, transaction(db, write=True):
            record_forget_event(db, app.ws, "src", "path", "src/rank.py", "forgotten", purge=False)
        reuse_after = app.context("Current implementation reuse Birch", "reuse", 16384)
        after_paths = [e.get("path") for e in reuse_after["evidence"] if e.get("source_type") == "file"]
        self.assertNotIn("src/rank.py", after_paths)

    # --- Wave 1 carry-over (a): shared ownership grant target consistency ---
    def test_shared_ownership_grant_target_consistent(self):
        self.put("alpha/a.md", "alpha own file")
        self.put("beta/shared_doc.md", "shared beta file content token_share")
        app = self._open()
        grant_project(app.ws, "alpha", "alice", scope="read")
        b_grant = grant_project(app.ws, "beta", "alice", scope="read")
        # Mark beta/shared_doc.md as shared into alpha.
        with app.ws.writer(), app.ws.database() as db, transaction(db, write=True):
            g = store.current(db)
            alpha_id = scope._resolve_project_id(db, "alpha")
            db.execute(
                """INSERT INTO component_roots(id, project_id, component_id, path, ownership, from_g, to_g)
                   VALUES('comp-sh', ?, NULL, 'beta/shared_doc.md', 'shared', ?, NULL)""",
                (alpha_id, g),
            )
            beta_rev = db.execute(
                "SELECT rev FROM visible_members WHERE g=? AND path='beta/shared_doc.md'", (g,)
            ).fetchone()["rev"]
        revoke_project_grant(app.ws, b_grant["grant_id"], reason="revoke beta")

        with app.ws.database() as db:
            g = store.current(db)
            # Alice has alpha grant (not beta), and beta/shared_doc.md is shared into alpha.
            perm = scope.permitted(db, g, "alpha", beta_rev, grantee="alice")
            in_view = views._path_in_scope(db, "beta/shared_doc.md", g, "alpha", "alice")
            hit = {
                "document_id": "d", "revision_id": beta_rev, "path": "beta/shared_doc.md",
                "quote": "shared beta file content token_share", "authority": "unknown",
            }
            cleaned, _ = search._apply_privacy_to_hits(db, [hit], g, "alpha", grantee="alice")
        self.assertEqual(perm, in_view)
        self.assertEqual(perm, bool(cleaned))
        self.assertTrue(perm)

    # --- Wave 1 carry-over (b): sanitize api.related() display paths ---
    def test_api_related_sanitizes_display_paths(self):
        pol = policy_for()
        pol.setdefault("privacy", {}).setdefault("canaries", []).append("REL_ZEBRA_CANARY")
        self.put("alpha/orig.md", "identical bytes for related test 9876")
        self.put("alpha/copy_REL_ZEBRA_CANARY.md", "identical bytes for related test 9876")
        store.init(self.root, "relws", pol)
        app = Librarian("relws")
        app.scan(True)
        orig_hit = app.search("identical", project="alpha")["hits"]
        orig = next(h for h in orig_hit if "orig.md" in h["path"])
        rel = app.related(orig["document_id"], project="alpha")
        self.assertTrue(rel["related"])
        for item in rel["related"]:
            self.assertNotIn("REL_ZEBRA_CANARY", item["path"])
            twin = item.get("content_matches_superseded_revision")
            if isinstance(twin, dict) and twin.get("path"):
                self.assertNotIn("REL_ZEBRA_CANARY", twin["path"])


if __name__ == "__main__":
    unittest.main()
