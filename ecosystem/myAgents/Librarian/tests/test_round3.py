"""Comprehensive regression tests for Round 3 (R3-01..R3-10) and Round 4 (R4-01..R4-15)."""
import asyncio
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fixture_schema import TO_SCHEMA_5, project_into_legacy_schema
from librarian import authority, scope
from librarian.adapter import ContextRequest, connect
from librarian.api import Librarian
from librarian.backup import restore
from librarian.common import Error, packed
from librarian.config import policy_for
from librarian.records import handoff
from librarian.store import connect as database, init, migrate

KIT = Path(__file__).resolve().parents[1]


class IsolatedWorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix="nexus-r3-r4-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "root"
        self.root.mkdir()
        self.home = self.base / "state"
        self.env = patch.dict(os.environ, {"LIBRARIAN_HOME": str(self.home)})
        self.env.start()
        self.addCleanup(self.env.stop)

    def open(self, name="demo", **policy):
        init(self.root, name, policy_for(**policy))
        return Librarian(name)

    def grant_root(self, app):
        """A root-only workspace has no project until the operator names its root."""
        app.project_root(".", "demo")
        app.grant_project("demo", "default", reason="test")

    def file(self, relative, content):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def binary_file(self, relative, raw: bytes):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return path

    def cli(self, *args, check=True):
        proc = subprocess.run(
            [sys.executable, "-m", "librarian", *args],
            cwd=KIT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={**os.environ, "LIBRARIAN_HOME": str(self.home)},
            timeout=30,
        )
        if check and proc.returncode != 0:
            raise AssertionError(f"CLI failed ({proc.returncode}): {proc.stderr}\n{proc.stdout}")
        return proc

    def cli_json(self, *args):
        proc = subprocess.run(
            [sys.executable, "-m", "librarian", *args],
            cwd=KIT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={**os.environ, "LIBRARIAN_HOME": str(self.home)},
            timeout=30,
        )
        if proc.returncode not in (0, 7):
            raise AssertionError(f"CLI failed ({proc.returncode}): {proc.stderr}\n{proc.stdout}")
        return json.loads(proc.stdout)["data"]


class Round3Tests(IsolatedWorkspaceTest):
    def test_R3_01_canonical_name_collision_api_cli_mcp(self):
        self.file("alpha-beta/a.md", "needle alpha-beta")
        self.file("alpha_beta/b.md", "needle alpha_beta")
        app = self.open()
        app.scan(True)
        app.grant_project("alpha-beta", "default", reason="test")
        app.grant_project("alpha_beta", "default", reason="test")
        self.assertEqual([h["path"] for h in app.search("needle", project="alpha-beta")["hits"]], ["alpha-beta/a.md"])
        self.assertEqual([h["path"] for h in app.search("needle", project="alpha_beta")["hits"]], ["alpha_beta/b.md"])

        out = self.cli_json("search", "needle", "--project", "alpha-beta", "--workspace", "demo", "--json")
        self.assertEqual([h["path"] for h in out["hits"]], ["alpha-beta/a.md"])

        async def verify():
            async with connect("demo") as client:
                res = await client.call("search", query="needle", project="alpha_beta")
                self.assertEqual([h["path"] for h in res["hits"]], ["alpha_beta/b.md"])
        asyncio.run(verify())

    def test_R3_02_alias_shadows_new_project_api_cli_mcp(self):
        self.file("alpha/a.md", "needle alpha")
        app = self.open()
        app.scan(True)
        app.project_alias("beta", "alpha")
        self.file("beta/b.md", "needle beta")
        app.scan(True)
        app.grant_project("alpha", "default", reason="test")
        app.grant_project("beta", "default", reason="test")

        with self.assertRaises(Error) as ctx:
            app.search("needle", project="beta")
        self.assertIn(ctx.exception.code, ("CONFLICT", "INVALID"))

        proc = self.cli("search", "needle", "--project", "beta", "--workspace", "demo", "--json", check=False)
        self.assertNotEqual(proc.returncode, 0)

        async def verify():
            async with connect("demo") as client:
                with self.assertRaises(Error) as mctx:
                    await client.call("search", query="needle", project="beta")
                self.assertIn(mctx.exception.code, ("CONFLICT", "INVALID"))
        asyncio.run(verify())

    def test_R3_03_lockfile_mutation_api_cli_mcp(self):
        self.file("tests/test_app.py", "needle test")
        self.file("src/code.py", "needle code")
        self.file("requirements.lock", "pkg==1.0.0\n")
        app = self.open()
        app.scan(True)
        self.grant_root(app)
        hit = app.search("needle", authority="test_source")["hits"][0]
        obs = app.observe(hit["document_id"], hit["revision_id"], "pytest", "fixture", "PASS")
        self.assertEqual(obs["verification"], "verified")

        before = app.context("needle", "current_state", 8192)
        self.assertTrue(any(e["source_type"] == "outcome" and e["quote"] == "PASS" for e in before["evidence"]))

        self.file("requirements.lock", "pkg==2.0.0\n")
        after = app.context("needle", "current_state", 8192)
        self.assertIn("stale_test_result", after["gaps"])
        self.assertFalse(any(e["source_type"] == "outcome" and e["quote"] == "PASS" for e in after["evidence"]))

        cli_ctx = self.cli_json(
            "context", "--task", "needle", "--recipe", "current_state", "--budget", "8192",
            "--workspace", "demo", "--json"
        )
        self.assertIn("stale_test_result", cli_ctx["gaps"])

        async def verify():
            async with connect("demo") as client:
                mcp_ctx = await client.context(ContextRequest(task="needle", recipe="current_state", budget=8192))
                self.assertIn("stale_test_result", mcp_ctx["gaps"])
        asyncio.run(verify())

    def test_R3_04_stale_ancestor_outcome_expand_api_cli_mcp(self):
        self.file("tests/test_app.py", "needle test")
        self.file("src/code.py", "dependency")
        self.file("docs/other.md", "unrelated")
        app = self.open()
        app.scan(True)
        self.grant_root(app)
        hit = app.search("needle", authority="test_source")["hits"][0]
        app.observe(hit["document_id"], hit["revision_id"], "pytest", "fixture", "PASS", dependencies=["src/code.py"])
        parent = app.context("needle", "current_state", 8192)
        self.assertTrue(any(e["source_type"] == "outcome" for e in parent["evidence"]))

        self.file("src/code.py", "modified dependency")
        child = app.expand(parent["packet_id"], "unrelated", 8192)
        self.assertIn("stale_test_result", child["gaps"])

        cli_child = self.cli_json(
            "expand", parent["packet_id"], "--focus", "unrelated", "--budget", "8192",
            "--workspace", "demo", "--json"
        )
        self.assertIn("stale_test_result", cli_child["gaps"])

        async def verify():
            async with connect("demo") as client:
                mcp_child = await client.call(
                    "expand_context", packet_id=parent["packet_id"], focus="unrelated", additional_budget=8192
                )
                self.assertIn("stale_test_result", mcp_child["gaps"])
        asyncio.run(verify())

    def test_R3_05_superseded_linked_evidence_api_cli_mcp(self):
        self.file("alpha/old.md", "oldtoken obsolete")
        self.file("alpha/new.md", "newtoken approved replacement")
        self.file("alpha/other.md", "othertoken current")
        app = self.open()
        app.scan(True)
        app.grant_project("alpha", "default", reason="test")
        old, new, other = [app.search(t)["hits"][0]["revision_id"] for t in ("oldtoken", "newtoken", "othertoken")]
        app.relate(new, old, "supersedes", "replacement")
        app.relate(other, old, "references", "prior design")

        pkt = app.context("othertoken", "current_state", 8192, project="alpha")
        self.assertNotIn("alpha/old.md", [e.get("path") for e in pkt["evidence"]])

        cli_pkt = self.cli_json(
            "context", "--task", "othertoken", "--recipe", "current_state", "--budget", "8192",
            "--project", "alpha", "--workspace", "demo", "--json"
        )
        self.assertNotIn("alpha/old.md", [e.get("path") for e in cli_pkt["evidence"]])

        async def verify():
            async with connect("demo") as client:
                mcp_pkt = await client.context(
                    ContextRequest(task="othertoken", recipe="current_state", budget=8192, project="alpha")
                )
                self.assertNotIn("alpha/old.md", [e.get("path") for e in mcp_pkt["evidence"]])
        asyncio.run(verify())

    def test_R3_06_unverified_next_action_api_cli_mcp(self):
        self.file("alpha/a.md", "needle")
        app = self.open()
        app.scan(True)
        handoff(app.ws, {"project": "alpha", "goal": "needle", "next": "deploy to production", "refs": []}, "h-r306")
        app.grant_project("alpha", "default", reason="test")

        pkt = app.context("resume alpha", "continuation", 8192)
        self.assertNotEqual(pkt["coverage"]["next"], "satisfied")
        self.assertIn("unverified_intent", pkt["gaps"])

        cli_pkt = self.cli_json(
            "context", "--task", "resume alpha", "--recipe", "continuation", "--budget", "8192",
            "--workspace", "demo", "--json"
        )
        self.assertIn("unverified_intent", cli_pkt["gaps"])

        async def verify():
            async with connect("demo") as client:
                mcp_pkt = await client.context(ContextRequest(task="resume alpha", recipe="continuation", budget=8192))
                self.assertIn("unverified_intent", mcp_pkt["gaps"])
        asyncio.run(verify())

    def test_R3_07_nested_source_roles_api_cli_mcp(self):
        self.file("alpha/src/service.py", "needle implementation")
        self.file("alpha/tests/test_service.py", "needle test")
        self.file("alpha/specs/req.md", "needle requirement")
        app = self.open()
        app.scan(True)
        app.grant_project("alpha", "default", reason="test")

        pkt = app.context("needle", "current_state", 8192, project="alpha")
        slots = {e.get("path"): e["slot"] for e in pkt["evidence"]}
        self.assertEqual(slots.get("alpha/src/service.py"), "implementation")
        self.assertEqual(slots.get("alpha/tests/test_service.py"), "tests")

        cli_search = self.cli_json("search", "needle", "--project", "alpha", "--workspace", "demo", "--json")
        auth_by_path = {h["path"]: h["authority"] for h in cli_search["hits"]}
        self.assertEqual(auth_by_path["alpha/src/service.py"], "implementation")
        self.assertEqual(auth_by_path["alpha/tests/test_service.py"], "test_source")
        self.assertEqual(auth_by_path["alpha/specs/req.md"], "proposal")

        async def verify():
            async with connect("demo") as client:
                mcp_pkt = await client.context(
                    ContextRequest(task="needle", recipe="current_state", budget=8192, project="alpha")
                )
                mcp_slots = {e.get("path"): e["slot"] for e in mcp_pkt["evidence"]}
                self.assertEqual(mcp_slots.get("alpha/src/service.py"), "implementation")
        asyncio.run(verify())

    def test_R3_08_rare_term_suppression_retains_2_of_3_when_3_of_3_exists(self):
        self.file("alpha/full.md", "needle architecture typo")
        self.file("alpha/spec.md", "needle architecture requirements")
        self.file("alpha/impl.md", "needle architecture implementation")
        self.file("alpha/misc.md", "typo glossary")
        app = self.open()
        app.scan(True)
        app.grant_project("alpha", "default", reason="test")

        pkt = app.context("needle architecture typo", "current_state", 8192, project="alpha")
        file_paths = {e["path"] for e in pkt["evidence"] if e["source_type"] == "file"}
        self.assertTrue({"alpha/full.md", "alpha/spec.md", "alpha/impl.md"} <= file_paths)
        self.assertNotIn("alpha/misc.md", file_paths)

        cli_search = self.cli_json(
            "search", "needle architecture typo", "--project", "alpha", "--workspace", "demo", "--json"
        )
        self.assertEqual(cli_search["hits"][0]["path"], "alpha/full.md")
        self.assertTrue({"alpha/spec.md", "alpha/impl.md"} <= {h["path"] for h in cli_search["hits"]})

        async def verify():
            async with connect("demo") as client:
                res = await client.call("search", query="needle architecture typo", project="alpha")
                self.assertEqual(res["hits"][0]["path"], "alpha/full.md")
        asyncio.run(verify())

    def test_R3_09_map_ignores_reviewed_root_api_cli_mcp(self):
        self.file("docs/feature/a.md", "needle")
        app = self.open()
        app.scan(True)
        app.project_root("docs/feature", "alpha")
        app.grant_project("alpha", "default", reason="test")
        m = app.map()
        self.assertIn("[alpha](", Path(m["index"]).read_text())

        cli_map = self.cli_json("map", "--workspace", "demo", "--json")
        self.assertIn("[alpha](", Path(cli_map["index"]).read_text())

        async def verify():
            async with connect("demo") as client:
                mcp_map = await client.call("get_project_map")
                self.assertTrue(any(e["path"] == "docs/feature/a.md" for e in mcp_map["entries"]))
                mcp_search = await client.call("search", query="needle", project="alpha")
                self.assertEqual([h["path"] for h in mcp_search["hits"]], ["docs/feature/a.md"])
        asyncio.run(verify())

    def test_R3_10_unselected_stale_handoff_reference_api_cli_mcp(self):
        self.file("alpha/a.md", "needle")
        self.file("alpha/other.md", "old")
        app = self.open()
        app.scan(True)
        app.grant_project("alpha", "default", reason="test")
        handoff(app.ws, {"project": "alpha", "goal": "needle", "next": "deploy", "refs": ["alpha/other.md"]}, "h-r310")
        self.file("alpha/other.md", "modified")

        pkt = app.context("needle alpha", "continuation", 8192)
        self.assertIn("handoff_references_changed", pkt["gaps"])
        self.assertNotEqual(pkt["coverage"]["next"], "satisfied")
        self.assertIn("alpha/a.md", [e["path"] for e in pkt["evidence"] if e["source_type"] == "file"])

        cli_pkt = self.cli_json(
            "context", "--task", "needle alpha", "--recipe", "continuation", "--budget", "8192",
            "--workspace", "demo", "--json"
        )
        self.assertIn("handoff_references_changed", cli_pkt["gaps"])

        async def verify():
            async with connect("demo") as client:
                mcp_pkt = await client.context(ContextRequest(task="needle alpha", recipe="continuation", budget=8192))
                self.assertIn("handoff_references_changed", mcp_pkt["gaps"])
        asyncio.run(verify())


class Round4Tests(IsolatedWorkspaceTest):
    def test_R4_01_superseded_disputes_and_linked_hits(self):
        self.file("alpha/old.md", "oldclaim legacy")
        self.file("alpha/new.md", "newclaim replacement")
        self.file("alpha/conflict.md", "conflictclaim alternative")
        self.file("alpha/current.md", "currentclaim active")
        app = self.open()
        app.scan(True)
        old, new, conf, cur = [
            app.search(t)["hits"][0]["revision_id"]
            for t in ("oldclaim", "newclaim", "conflictclaim", "currentclaim")
        ]
        app.relate(new, old, "supersedes", "replaced")
        app.relate(old, conf, "contradicts", "obsolete dispute")
        app.relate(cur, old, "references", "see old")

        pkt = app.context("currentclaim", "research", 8192, project="alpha")
        self.assertNotIn("alpha/old.md", [e.get("path") for e in pkt["evidence"]])
        self.assertNotIn("conflicting_claims", pkt["gaps"])

    def test_R4_02_transitive_document_supersession(self):
        self.file("alpha/a.md", "tokA v1")
        self.file("alpha/b.md", "tokB v2")
        self.file("alpha/c.md", "tokC v3")
        app = self.open()
        app.scan(True)
        rev_a, rev_b, rev_c = [app.search(t)["hits"][0]["revision_id"] for t in ("tokA", "tokB", "tokC")]
        app.relate(rev_b, rev_a, "supersedes", "b replaces a")
        app.relate(rev_c, rev_b, "supersedes", "c replaces b")
        with app.ws.database() as db:
            g = app.status()["generation"]
            self.assertTrue(authority.is_superseded(db, rev_a, g))
            self.assertTrue(authority.is_superseded(db, rev_b, g))
            self.assertFalse(authority.is_superseded(db, rev_c, g))
        self.assertEqual(app.search("tokA")["hits"][0]["authority"], "superseded")

    def test_R4_03_symlink_handoff_ref_raises_denied_while_search_gets_stale(self):
        self.file("alpha/a.md", "needle")
        self.file("alpha/ref.md", "ref content")
        outside = self.base / "outside.md"
        outside.write_text("secret", encoding="utf-8")
        app = self.open()
        app.scan(True)
        hit = app.search("ref")["hits"][0]
        handoff(app.ws, {"project": "alpha", "goal": "needle", "next": "ship", "refs": ["alpha/ref.md"]}, "h-r403")

        (self.root / "alpha/ref.md").unlink()
        (self.root / "alpha/ref.md").symlink_to(outside)

        # 0.2.3 (R6-11): the link is still never followed, but it no longer fails the whole packet.
        packet = app.context("needle alpha", "continuation", 8192)
        self.assertEqual(packet["handoff_freshness"]["inaccessible"], ["alpha/ref.md"])
        self.assertIn("handoff_references_changed", packet["gaps"])
        self.assertNotIn("ship", [e["quote"] for e in packet["evidence"]])
        self.assertNotIn("secret", [e["quote"] for e in packet["evidence"]])

        with self.assertRaises(Error) as sctx:
            app.get(hit["document_id"], hit["revision_id"])
        self.assertEqual(sctx.exception.code, "STALE")

    def test_R4_04_ancestor_handoff_and_file_lineage_in_expand(self):
        self.file("alpha/a.md", "needle")
        self.file("alpha/ref.md", "initial ref")
        self.file("alpha/other.md", "unrelated")
        app = self.open()
        app.scan(True)
        handoff(app.ws, {"project": "alpha", "goal": "needle", "next": "ship", "refs": ["alpha/ref.md"]}, "h-r404")
        parent = app.context("needle alpha", "continuation", 8192)

        self.file("alpha/ref.md", "changed ref")
        child = app.expand(parent["packet_id"], "unrelated", 8192)
        self.assertIn("handoff_references_changed", child["gaps"])

        self.file("alpha/a.md", "mutated file")
        with self.assertRaises(Error) as ctx:
            app.expand(parent["packet_id"], "unrelated", 8192)
        self.assertEqual(ctx.exception.code, "STALE")

    def test_R4_05_named_projects_longest_span_and_alias_collisions(self):
        self.file("app/a.md", "alpha")
        self.file("app-web/b.md", "beta")
        app = self.open()
        app.scan(True)
        with app.ws.database() as db:
            idx = scope.project_index(db, app.status()["generation"])
            self.assertEqual(scope.named_projects(idx, "Resume app-web"), ["app-web"])

        app.project_alias("web-alias", "app-web")
        with self.assertRaises(Error) as hctx:
            handoff(app.ws, {"project": "web-alias", "goal": "g", "next": "n", "refs": []}, "h-r405")
        self.assertEqual(hctx.exception.code, "CONFLICT")

        self.file("notes/r.md", "artifact")
        with self.assertRaises(Error) as rctx:
            app.register("notes/r.md", {"project": "web-alias", "refs": ["app-web/b.md"]}, "k-r405")
        self.assertEqual(rctx.exception.code, "CONFLICT")

    def test_R4_06_20_changed_refs_at_budget_1024_retains_compact_freshness(self):
        self.file("alpha/a.md", "needle")
        refs = []
        for i in range(20):
            p = f"alpha/ref_{i:02d}.md"
            self.file(p, f"initial {i}")
            refs.append(p)
        app = self.open()
        app.scan(True)
        handoff(app.ws, {"project": "alpha", "goal": "needle", "next": "deploy", "refs": refs}, "h-r406")
        for p in refs:
            self.file(p, "changed")

        pkt = app.context("needle alpha", "continuation", 1024, "bytes")
        self.assertLessEqual(len(packed(pkt).encode()), 1024)
        self.assertIn("handoff_references_changed", pkt["gaps"])
        self.assertEqual(pkt["handoff_freshness"]["status"], "changed")
        self.assertEqual(pkt["handoff_freshness"]["changed_count"], 20)

    def test_R4_07_v2_to_v3_upgrade_interrupted_and_020_backup_restore(self):
        self.file("alpha/a.md", "amberowl content")
        app = self.open()
        app.scan(True)
        pkt = app.context("amberowl", "current_state", 8192)
        self.assertIsNotNone(pkt["packet_id"])

        archive = self.base / "backup-020"
        app.backup(archive)
        from contextlib import closing
        with closing(database(archive / "catalog.sqlite")) as bdb:
            project_into_legacy_schema(bdb, 2)
            bdb.execute("PRAGMA journal_mode=DELETE")
            bdb.commit()
        from librarian.backup import file_digest
        manifest = json.loads((archive / "manifest.json").read_text())
        manifest["schema"] = 2
        manifest["files"]["catalog.sqlite"] = file_digest(archive / "catalog.sqlite")
        (archive / "manifest.json").write_text(json.dumps(manifest))

        with patch.dict(os.environ, {"LIBRARIAN_HOME": str(self.base / "restored")}):
            restore(archive, "demo", self.root)
            restored = Librarian("demo")
            self.assertEqual(restored.search("amberowl")["hits"][0]["path"], "alpha/a.md")

    def test_R4_08_generation_scoped_artifacts_and_multi_project_map_pages(self):
        self.file("alpha/a.md", "alpha doc")
        app = self.open()
        app.scan(True)
        g1 = app.status()["generation"]
        with app.ws.database() as db:
            self.assertNotIn("beta", scope.canonical_projects(db, g1))
        self.file("shared/note.md", "shared artifact")
        receipt = app.register("shared/note.md", {"project": "beta", "refs": ["alpha/a.md"]}, "k-r408")
        app.run_job(receipt["job_id"])
        g2 = app.status()["generation"]
        with app.ws.database() as db:
            self.assertNotIn("beta", scope.canonical_projects(db, g1))
            self.assertIn("beta", scope.canonical_projects(db, g2))
        m = app.map()
        from librarian.views import slug
        beta_page = (Path(m["index"]).parent / "projects" / slug("beta") / "INDEX.md").read_text()
        self.assertIn("shared/note.md", beta_page)

    def test_R4_09_adapter_server_cli_parity_and_failing_test_gap(self):
        self.file("tests/test_fail.py", "needle failtest")
        app = self.open()
        app.scan(True)
        self.grant_root(app)
        hit = app.search("needle", authority="test_source")["hits"][0]
        app.observe(hit["document_id"], hit["revision_id"], "pytest", "fixture", "FAIL")

        pkt = app.context("needle", "current_state", 8192)
        self.assertIn("failing_test_result", pkt["gaps"])
        self.assertEqual(pkt["coverage"]["tests"], "partial")

        human_proc = self.cli("context", "--task", "needle", "--recipe", "current_state", "--budget", "8192", "--workspace", "demo", check=False)
        self.assertIn(human_proc.returncode, (0, 7))
        self.assertIn("failing_test_result", human_proc.stdout)

        async def verify():
            async with connect("demo") as client:
                mcp_pkt = await client.context(
                    ContextRequest(task="needle", recipe="current_state", budget=8192, generation=app.status()["generation"])
                )
                self.assertIn("failing_test_result", mcp_pkt["gaps"])
        asyncio.run(verify())

    def test_R4_10_inplace_edit_of_v2_does_not_resurrect_v1(self):
        self.file("alpha/v1.md", "design_token version one")
        self.file("alpha/v2.md", "design_token version two")
        app = self.open()
        app.scan(True)
        v1 = app.search("version one")["hits"][0]["revision_id"]
        v2 = app.search("version two")["hits"][0]["revision_id"]
        app.relate(v2, v1, "supersedes", "v2 supersedes v1")

        self.file("alpha/v2.md", "design_token version two edited")
        app.scan(True)
        hits = {h["path"]: h["authority"] for h in app.search("design_token")["hits"]}
        self.assertEqual(hits.get("alpha/v1.md"), "superseded")

    def test_R4_11_invalid_utf8_does_not_break_observe_or_organize(self):
        self.file("tests/test_u.py", "needle utf8")
        self.file("docs/inbox/item.md", "inbox item")
        self.binary_file("assets/bad.txt", b"\xff\xfe\x00\x80invalid")
        app = self.open()
        app.scan(True)
        hit = app.search("needle", authority="test_source")["hits"][0]
        obs = app.observe(hit["document_id"], hit["revision_id"], "pytest", "fixture", "PASS")
        self.assertEqual(obs["verification"], "verified")
        plan = app.organize("docs/inbox")
        self.assertIn("plan_id", plan)

        self.binary_file("assets/bad.txt", b"\xff\xfe\x00\x81changed")
        pkt = app.context("needle", "current_state", 8192)
        self.assertIn("stale_test_result", pkt["gaps"])

    def test_R4_12_project_scoped_input_digest_includes_root_lockfile(self):
        self.file("alpha/tests/test_a.py", "needle alpha")
        self.file("requirements.lock", "pkg==1.0")
        app = self.open()
        app.scan(True)
        hit = app.search("needle", project="alpha", authority="test_source")["hits"][0]
        obs = app.observe(hit["document_id"], hit["revision_id"], "pytest", "fixture", "PASS")
        self.assertEqual(obs["verification"], "verified")

        self.file("requirements.lock", "pkg==2.0")
        pkt = app.context("needle", "current_state", 8192, project="alpha")
        self.assertIn("stale_test_result", pkt["gaps"])

    def test_R4_13_review_root_alias_conflict_and_unalias_recovery(self):
        self.file("alpha/a.md", "alpha")
        self.file("docs/b.md", "beta")
        app = self.open()
        app.scan(True)
        app.project_alias("beta", "alpha")

        with self.assertRaises(Error) as ctx:
            app.project_root("docs", "beta")
        self.assertEqual(ctx.exception.code, "CONFLICT")

        self.cli("project-alias", "beta", "--remove", "--workspace", "demo", "--json")
        res = app.project_root("docs", "beta")
        self.assertEqual(res["project"], "beta")

    def test_R4_14_views_v3_cache_dir_renderer_and_effective_role(self):
        self.file("alpha/src/app.py", "code")
        app = self.open()
        app.scan(True)
        m = app.map()
        index_path = Path(m["index"])
        self.assertTrue(index_path.parent.name.startswith("v4-"))
        manifest = json.loads((index_path.parent / "manifest.json").read_text())
        self.assertEqual(manifest["renderer"], 4)

    def test_R4_15_nested_unknown_role_and_related_bidirectional_contradicts(self):
        self.file("alpha/notes/memo.md", "memo")
        self.file("alpha/a.md", "claimA")
        self.file("alpha/b.md", "claimB")
        app = self.open()
        app.scan(True)

        memo_hit = app.search("memo", project="alpha")["hits"][0]
        self.assertEqual(memo_hit["authority"], "unknown")

        doc_a, rev_a = [(h["document_id"], h["revision_id"]) for h in app.search("claimA")["hits"]][0]
        doc_b, rev_b = [(h["document_id"], h["revision_id"]) for h in app.search("claimB")["hits"]][0]
        app.relate(rev_a, rev_b, "contradicts", "mutually exclusive")

        rel_b = app.related(doc_b, edge_types=["contradicts"])
        self.assertTrue(any(item["document_id"] == doc_a and "authority" in item for item in rel_b["related"]))
