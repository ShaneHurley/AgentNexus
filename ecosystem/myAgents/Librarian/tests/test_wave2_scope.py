"""Wave 2 @scope tests: A02 isolation/grants, A04 whole-project/collections/boundaries, P01 onboarding."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest

import librarian
from librarian import onboard, scope, store
from librarian.api import Librarian
from librarian.common import Error
from librarian.config import policy_for

CAND_ROOT = Path(__file__).resolve().parents[1]


class Wave2ScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir="/private/tmp", prefix="nl-w2-scope-"))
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

    def put(self, rel: str, text: str = "sample", root: Path | None = None) -> Path:
        base = root or self.root
        path = base / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_module_origin_resolves_inside_candidate_repo(self):
        resolved = Path(librarian.__file__).resolve()
        self.assertTrue(resolved.is_relative_to((CAND_ROOT / "librarian").resolve()), resolved)
        self.assertNotIn("site-packages", str(resolved))

    # --- A02: Project Isolation, Grants, Policy Epochs & Opt-in Reuse -------------------------

    def test_A02_isolation_grants_revocation_epoch_and_opt_in_reuse(self):
        self.put("p/ref.md", "marble common token")
        self.put("q/ref.md", "marble common token")
        self.put("q/note.md", "onyx private token")
        store.init(self.root, "iso", policy_for())
        app = Librarian("iso")
        app.scan(True)

        p_hit = app.search("marble", project="p")["hits"][0]
        q_ref = next(h for h in app.search("marble")["hits"] if h["path"] == "q/ref.md")
        q_sec = app.search("onyx")["hits"][0]
        app.relate(p_hit["revision_id"], q_sec["revision_id"], "tests", "cross-project link")

        # 1. Default isolation: p sees only p/ref.md; cross-project IDs, identical bytes, and edges blocked.
        self.assertEqual([h["path"] for h in app.search("marble", project="p")["hits"]], ["p/ref.md"])
        with app.ws.database() as db:
            g = store.current(db)
            self.assertFalse(scope.permitted(db, g, "p", q_ref["revision_id"]))
            self.assertFalse(scope.permitted(db, g, "p", q_sec["revision_id"]))
            self.assertFalse(scope.is_cross_project_allowed(db, "q", "p", allow_cross_project=False))
            # Opt-in flag WITHOUT grant is still denied.
            self.assertFalse(scope.is_cross_project_allowed(db, "q", "p", allow_cross_project=True))
            # Scoped host credential without grant is denied.
            self.assertEqual(scope.check_project_grant(db, "p", grantee="host-p")["reason"], "missing_project_grant")
            self.assertFalse(scope.permitted(db, g, "p", p_hit["revision_id"], grantee="host-p"))

            # grant_filter_sql blocks q even on historical generations.
            sql = scope.grant_filter_sql(alias="m", project_sql=":project", latest_g_sql=":latest_g",
                                         epoch_sql=":policy_epoch", allow_cross_project=False)
            rows = db.execute(
                f"SELECT m.path FROM visible_members m WHERE m.g=:g AND m.status='indexed' AND {sql}",
                {"g": g, "project": "p", "latest_g": g, "policy_epoch": store.current_policy_epoch(db)},
            ).fetchall()
            self.assertEqual([r["path"] for r in rows], ["p/ref.md"])

        # 2. Scoped host credential grant, policy epoch invalidation, and non-restorable revocation.
        host_grant = scope.grant_project(app.ws, "p", "host-p", scope="read", reason="host p access")
        with app.ws.database() as db:
            g_granted = store.current(db)
            self.assertTrue(scope.check_project_grant(db, "p", grantee="host-p")["allowed"])
            self.assertTrue(scope.permitted(db, g_granted, "p", p_hit["revision_id"], grantee="host-p"))

        # Advancing policy_epoch invalidates stale-epoch grants until re-granted.
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            store.advance_policy_epoch(db, app.ws, "policy-tightened")
            chk_epoch = scope.check_project_grant(db, "p", grantee="host-p")
            self.assertFalse(chk_epoch["allowed"])
            self.assertEqual(chk_epoch["reason"], "policy_epoch_mismatch")

        host_grant_2 = scope.grant_project(app.ws, "p", "host-p", scope="read", reason="re-grant epoch 2")
        scope.revoke_project_grant(app.ws, host_grant_2["grant_id"], reason="session ended")
        with app.ws.database() as db:
            # Historical generation query at g_granted MUST NOT restore revoked access!
            chk_revoked = scope.check_project_grant(db, "p", grantee="host-p", generation=g_granted)
            self.assertFalse(chk_revoked["allowed"])
            self.assertEqual(chk_revoked["reason"], "grant_revoked")
            self.assertFalse(scope.permitted(db, g_granted, "p", p_hit["revision_id"], grantee="host-p"))
        _ = host_grant

        # 3. Explicit opt-in cross-project reuse returns labeled candidate without inherited approvals.
        app.review(q_ref["document_id"], q_ref["revision_id"], "approved", "q internal approval")
        reuse_grant = scope.grant_project(app.ws, "q", "p", scope="reuse", reason="reuse approved template")
        with app.ws.database() as db:
            g_reuse = store.current(db)
            self.assertTrue(scope.is_cross_project_allowed(db, "q", "p", allow_cross_project=True))
            self.assertTrue(scope.permitted(db, g_reuse, "p", q_ref["revision_id"], allow_cross_project=True))
            labeled = scope.cross_project_reuse_label("q", "p", "approved")
            self.assertEqual(labeled["ownership"], "cross_project_candidate")
            self.assertNotEqual(labeled["authority"], "approved")
            self.assertFalse(labeled["inherited_approval"])
            sql_optin = scope.grant_filter_sql(alias="m", project_sql=":project", latest_g_sql=":latest_g",
                                               epoch_sql=":policy_epoch", allow_cross_project=True)
            rows_optin = db.execute(
                f"""SELECT m.path FROM visible_members m WHERE m.g=:g AND m.status='indexed'
                    AND {sql_optin} ORDER BY m.path""",
                {"g": g_reuse, "project": "p", "latest_g": g_reuse,
                 "policy_epoch": store.current_policy_epoch(db)},
            ).fetchall()
            self.assertEqual([r["path"] for r in rows_optin], ["p/ref.md", "q/note.md", "q/ref.md"])

        scope.revoke_project_grant(app.ws, reuse_grant["grant_id"], reason="reuse expired")
        with app.ws.database() as db:
            self.assertFalse(scope.is_cross_project_allowed(db, "q", "p", allow_cross_project=True))
            self.assertFalse(scope.permitted(db, g_reuse, "p", q_ref["revision_id"], allow_cross_project=True))

        # 4. Alias on q does not bypass isolation or grants; active forget_events suppress historical access too.
        app.project_alias("q_alias", "q")
        with app.ws.database() as db:
            g_alias = store.current(db)
            self.assertFalse(scope.is_cross_project_allowed(db, "q_alias", "p", allow_cross_project=True))
            self.assertEqual(scope.explicit_project(db, g_alias, "q_alias"), "q")
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            db.execute(
                "INSERT INTO forget_events VALUES('fg-1','q','document',?,NULL,?,?, 'forget doc', 'op', '2026-01-01T00:00:00Z')",
                (q_sec["document_id"], g_alias, store.current_policy_epoch(db)),
            )
            self.assertFalse(scope.permitted(db, g_reuse, None, q_sec["revision_id"]))
        self.assertEqual([h["path"] for h in app.search("onyx")["hits"]], [])

    # --- A04: Whole Project, Release Collection, Multi-Project, Split/Merge/Rebind/Undo -------

    def test_A04_whole_project_keeps_readme_src_tests_docs_client_server_together(self):
        self.put("README.md", "compass overview")
        self.put("pyproject.toml", "[project]\nname = 'compass'\n")
        self.put("src/lib.py", "# compass library")
        self.put("tests/check.py", "# compass tests")
        self.put("docs/design.md", "compass design")
        self.put("client/app.py", "import src.lib\n# compass app")
        self.put("server/main.py", "# compass main")
        self.put(".github/workflows/ci.yml", "name: ci")

        preview = onboard.preview_onboarding(self.root, "suite")
        self.assertEqual(preview["recommended_mode"], "single")
        self.assertEqual(preview["mode"], "single")
        self.assertIn(".github/workflows/ci.yml", preview["hints"]["ci_files"])
        self.assertIn("pyproject.toml", preview["hints"]["manifests"])
        self.assertIn("README.md", preview["hints"]["readmes"])

        confirmed = onboard.confirm_onboarding(self.root, "suite", preview=preview)
        self.assertFalse(confirmed["idempotent"])
        self.assertEqual(confirmed["projects"], ["suite"])

        # Idempotent rerun
        confirmed_again = onboard.confirm_onboarding(self.root, "suite", preview=preview)
        self.assertTrue(confirmed_again["idempotent"])

        app = Librarian("suite")
        app.scan(True)
        with app.ws.database() as db:
            g = store.current(db)
            self.assertEqual(scope.canonical_projects(db, g), {"suite"})
        hits = [h["path"] for h in app.search("compass", project="suite")["hits"]]
        self.assertEqual(
            sorted(hits),
            ["README.md", "client/app.py", "docs/design.md", "pyproject.toml",
             "server/main.py", "src/lib.py", "tests/check.py"],
        )

    def test_A04_release_collection_and_reversible_split_merge_rebind_undo(self):
        col_root = self.tmp / "collection"
        col_root.mkdir()
        self.put("nexus-librarian/pyproject.toml", "[project]\nname='nl'\n", root=col_root)
        self.put("nexus-librarian/README.md", "release candidate", root=col_root)
        self.put("repair-0.2.3/README.md", "prior repair", root=col_root)
        self.put("repair-0.2.4/README.md", "baseline repair", root=col_root)
        self.put("Nexus_Review_Kit_0.2.4/SHA256SUMS", "deadbeef  README.md", root=col_root)
        self.put("handoff/notes.md", "handoff summary", root=col_root)
        self.put("investigation-0.3.0/README.md", "investigation notes", root=col_root)

        preview = onboard.preview_onboarding(col_root, "relcol")
        self.assertEqual(preview["recommended_mode"], "components")
        self.assertTrue(preview["scope"]["release_collection"])
        conf = onboard.confirm_onboarding(col_root, "relcol", preview=preview)
        self.assertEqual(conf["projects"], ["relcol"])

        app = Librarian("relcol")
        app.scan(True)
        with app.ws.database() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM virtual_collections").fetchone()[0], 1)
            g_initial = store.current(db)
            self.assertEqual(scope.project_key(db, "repair-0.2.4/README.md", g_initial), "relcol")

        # Rebind one component without CONFLICT dead-end, preserving history.
        reb = scope.rebind_root(app.ws, "repair-0.2.4", "baseline_024", reason="isolate baseline")
        self.assertTrue(reb["reversible"])
        g_reb = reb["effective_generation"]
        with app.ws.database() as db:
            self.assertEqual(scope.project_key(db, "repair-0.2.4/README.md", g_initial), "relcol")
            self.assertEqual(scope.project_key(db, "repair-0.2.4/README.md", g_reb), "baseline_024")

        # Undo rebind -> reverts current ownership while keeping g_reb historical query intact.
        undone = scope.undo_boundary_change(app.ws, reason="restore collection")
        g_undo = undone["effective_generation"]
        with app.ws.database() as db:
            self.assertEqual(scope.project_key(db, "repair-0.2.4/README.md", g_reb), "baseline_024")
            self.assertEqual(scope.project_key(db, "repair-0.2.4/README.md", g_undo), "relcol")

        # Split & merge round-trip with historical preservation.
        spl = scope.split_project(
            app.ws,
            "relcol",
            {"relcol": ["."], "repair_24": ["repair-0.2.4"], "kit_24": ["Nexus_Review_Kit_0.2.4"]},
            reason="split review targets",
        )
        g_split = spl["effective_generation"]
        with app.ws.database() as db:
            self.assertEqual(scope.project_key(db, "repair-0.2.4/README.md", g_split), "repair_24")
            self.assertEqual(scope.project_key(db, "Nexus_Review_Kit_0.2.4/SHA256SUMS", g_split), "kit_24")
            self.assertEqual(scope.project_key(db, "handoff/notes.md", g_split), "relcol")

        mrg = scope.merge_projects(app.ws, ["repair_24", "kit_24"], "relcol", reason="recombine")
        g_merge = mrg["effective_generation"]
        with app.ws.database() as db:
            self.assertEqual(scope.project_key(db, "repair-0.2.4/README.md", g_split), "repair_24")
            self.assertEqual(scope.project_key(db, "repair-0.2.4/README.md", g_merge), "relcol")

    def test_A04_multi_project_root_and_explicit_shared_files(self):
        self.put("alpha/pyproject.toml", "[project]\nname='alpha'\n")
        self.put("alpha/a.md", "alpha omega")
        self.put("beta/package.json", '{"name":"beta"}')
        self.put("beta/b.md", "beta omega")
        self.put("neighbor/n.md", "neighbor omega")
        self.put("shared/spec.md", "shared omega")

        preview = onboard.preview_onboarding(self.root, "multiws")
        self.assertEqual(preview["recommended_mode"], "multi")
        onboard.confirm_onboarding(
            self.root, "multiws", preview=preview, shared_paths={"shared": ["alpha", "beta"]}
        )
        app = Librarian("multiws")
        app.scan(True)
        # alpha sees alpha + shared, never neighbor or beta.
        self.assertEqual(
            sorted(h["path"] for h in app.search("omega", project="alpha")["hits"]),
            ["alpha/a.md", "shared/spec.md"],
        )
        self.assertEqual(
            sorted(h["path"] for h in app.search("omega", project="beta")["hits"]),
            ["beta/b.md", "shared/spec.md"],
        )
        # neighbor is never implicitly shared with alpha or beta.
        self.assertEqual(
            sorted(h["path"] for h in app.search("omega", project="neighbor")["hits"]),
            ["neighbor/n.md"],
        )

    # --- P01: Preview, Confirm, Full Accounting, Paginated Warnings, Refusals ------------------

    def test_P01_accounting_paginated_warnings_zero_exec_and_refusals(self):
        # Poisoned script must NEVER execute during onboarding.
        canary = self.tmp / "executed_canary.txt"
        self.put("setup.py", f"open({str(canary)!r}, 'w').write('EXECUTED')\n")
        self.put("README.md", "hello")
        self.put("requirements.lock", "pkg==1.0.0\n")
        self.put("empty.md", "")
        self.put("archive.zip", "PK\x03\x04")
        self.put("cloud.md.icloud", "placeholder")
        self.put(".env", "SECRET=do_not_index")
        self.put("secrets/key.pem", "PRIVATE")
        self.put("nested/.git/HEAD", "ref: refs/heads/main\n")
        self.put("nested/sub.py", "x = 1\n")

        # Link escaping root -> excluded, never followed.
        outside = self.tmp / "outside.txt"
        outside.write_text("outside secret", encoding="utf-8")
        (self.root / "escape_link.txt").symlink_to(outside)

        # >100 warnings (110 zero-byte files) to test pagination past 100.
        for idx in range(110):
            self.put(f"zeros/z_{idx:03d}.txt", "")

        preview = onboard.preview_onboarding(self.root, "p01ws")
        self.assertFalse(canary.exists(), "Onboarding executed project code!")
        self.assertFalse(self.home.exists(), "Dry-run preview should not write state for new workspace")
        self.assertEqual(preview["planned_writes"]["source_writes"], [])
        self.assertEqual(preview["estimated_cost"]["code_executed"], False)
        self.assertIn("requirements.lock", preview["hints"]["lockfiles"])

        entries_by_path = {e["path"]: e for e in preview["entries"]}
        self.assertEqual(entries_by_path["empty.md"]["reason"], "zero_byte_file")
        self.assertEqual(entries_by_path["archive.zip"]["reason"], "unsupported_archive")
        self.assertEqual(entries_by_path["cloud.md.icloud"]["reason"], "cloud_placeholder")
        self.assertEqual(entries_by_path["escape_link.txt"]["reason"], "symlink")
        self.assertEqual(entries_by_path["nested"]["reason"], "nested_repository")
        self.assertEqual(entries_by_path["secrets"]["status"], "excluded")

        # Paginated warnings past 100
        page1 = preview["warnings"]
        self.assertGreater(page1["total"], 100)
        self.assertEqual(len(page1["items"]), 100)
        self.assertTrue(page1["has_more"])
        self.assertEqual(page1["next_offset"], 100)
        page2 = onboard.paginate_warnings(preview, offset=page1["next_offset"], limit=100)
        self.assertFalse(page2["has_more"])
        self.assertEqual(len(page1["items"]) + len(page2["items"]), page1["total"])

        # Refusal 1: stale confirm if root changed after preview.
        self.put("README.md", "modified after preview")
        with self.assertRaises(Error) as stale_err:
            onboard.confirm_onboarding(self.root, "p01ws", preview=preview)
        self.assertEqual(stale_err.exception.code, "STALE")
        self.assertFalse(self.home.exists())

        # Re-preview & confirm cleanly.
        preview2 = onboard.preview_onboarding(self.root, "p01ws")
        conf = onboard.confirm_onboarding(self.root, "p01ws", preview=preview2)
        self.assertFalse(conf["idempotent"])
        self.assertFalse(canary.exists())

        # Refusal 2: symlinked root refused.
        sym_root = self.tmp / "sym_root"
        sym_root.symlink_to(self.root)
        with self.assertRaises(Error) as sym_err:
            onboard.preview_onboarding(sym_root, "symws")
        self.assertEqual(sym_err.exception.code, "DENIED")

        # Refusal 3: overlapping root refused.
        with self.assertRaises(Error) as ov_err:
            onboard.preview_onboarding(self.root / "zeros", "subws")
        self.assertEqual(ov_err.exception.code, "DENIED")

        # Refusal 4: silent identity transfer to cloned folder refused.
        clone_root = self.tmp / "clone_repo"
        shutil.copytree(self.root, clone_root, symlinks=True)
        with self.assertRaises(Error) as clone_err:
            onboard.confirm_onboarding(clone_root, "p01ws")
        self.assertEqual(clone_err.exception.code, "CONFLICT")


if __name__ == "__main__":
    unittest.main()
