"""Wave 1 Task 2 tests (B01, B02, B13): public surface isolation and MCP server hardening."""
import asyncio
from contextlib import asynccontextmanager
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

from librarian import docs_publish, privacy, records, scope, search, server, store, views
from librarian.adapter import connect
from librarian.api import Librarian
from librarian.common import Error
from librarian.config import policy_for

CAND_ROOT = Path(__file__).resolve().parents[1]


class V031IsolationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir="/private/tmp", prefix="nl-v031-iso-"))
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

    def _setup_alpha_beta(self):
        pol = policy_for()
        pol.setdefault("privacy", {}).setdefault("canaries", []).append("TOPSECRET_TOKEN")
        self.put("alpha/guide.md", "alpha falcon shared guide content")
        self.put("alpha/dup_copy.md", "identical bytes marker 12345")
        self.put("alpha/alpha_TOPSECRET_TOKEN.md", "benign alpha content with secret filename")
        self.put("beta/notes.md", "beta osprey private content")
        self.put("beta/dup_copy.md", "identical bytes marker 12345")
        self.put("beta/beta_warn.bin", "\x00\x01\x02binary")
        store.init(self.root, "iso", pol)
        app = Librarian("iso")
        app.scan(True)
        # Grant alpha and beta, capture beta refs while granted, then revoke beta.
        app.grant_project("alpha", "default", scope="read", reason="alpha ok")
        b_grant = app.grant_project("beta", "default", scope="read", reason="beta temp")
        self.beta_hit = app.search("osprey", project="beta")["hits"][0]
        self.beta_dup = app.search("identical", project="beta")["hits"][0]
        app.revoke_project_grant(b_grant["grant_id"], reason="beta revoked")
        return app

    def test_project_map_scopes_project_sanitizes_filenames_and_binds_cursor(self):
        app = self._setup_alpha_beta()
        pmap = app.project_map(project="alpha")
        paths = [e["path"] for e in pmap["entries"]]
        self.assertTrue(any("alpha/guide.md" == p for p in paths), paths)
        self.assertFalse(any(p.startswith("beta/") for p in paths), f"Leaked beta paths: {paths}")
        self.assertFalse(
            any("TOPSECRET_TOKEN" in p for p in paths),
            f"Unsanitized secret filename in member_intervals fast path: {paths}",
        )

        # Write pages review page must filter revoked/forgotten warnings and sanitize filenames.
        stage = self.tmp / "stage"
        stage.mkdir()
        with app.ws.database() as db:
            gen = store.current(db)
            views.write_pages(stage, app.ws, db, gen, pmap["entries"], project="alpha", grantee="default")
        review_text = (stage / "review" / "INDEX.md").read_text(encoding="utf-8")
        self.assertNotIn("beta/", review_text)
        self.assertNotIn("TOPSECRET_TOKEN", review_text)

        # Cursor token must embed project, grantee, and policy_epoch.
        with app.ws.database() as db:
            gen = store.current(db)
            # Construct a valid next_cursor by adding enough alpha files OR directly testing logical_map cursor scope.
            page = views.logical_map(db, app.ws, cursor=0, project="alpha", grantee="default")
            # Build a fake cursor using offset=0 and old fingerprint logic without project/grantee/epoch.
            from librarian.common import fingerprint
            legacy_token = fingerprint({
                "workspace": app.ws.name, "policy": app.ws.policy_hash,
                "generation": gen, "topic": None, "offset": 0,
            })
            with self.assertRaises(Error) as ctx:
                views.logical_map(db, app.ws, cursor=f"0.{legacy_token}", project="alpha", grantee="default")
            self.assertEqual(ctx.exception.code, "STALE")

            # Add alpha/p000..p105 files in a fresh check to verify real next_cursor invalidates on epoch bump.
            _ = page
        for i in range(105):
            self.put(f"alpha/extra_{i:03d}.md", f"alpha extra page {i}")
        app.scan(True)
        p1 = app.project_map(project="alpha")
        self.assertIsNotNone(p1["next_cursor"])
        # Reusing alpha cursor for beta or different grantee must fail STALE/DENIED.
        with app.ws.database() as db:
            with self.assertRaises(Error) as ctx:
                views.logical_map(db, app.ws, cursor=p1["next_cursor"], project="alpha", grantee="other")
            self.assertEqual(ctx.exception.code, "STALE")
        # Bumping policy_epoch invalidates the cursor.
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            store.advance_policy_epoch(db, app.ws, "epoch changed")
            with self.assertRaises(Error) as ctx:
                views.logical_map(db, app.ws, cursor=p1["next_cursor"], project="alpha", grantee="default")
            self.assertEqual(ctx.exception.code, "STALE")

    def test_related_blocks_cross_project_existence_and_sha256_oracle(self):
        app = self._setup_alpha_beta()
        beta_hit = self.beta_hit
        beta_dup = self.beta_dup

        with self.assertRaises(Error) as ctx:
            app.related(beta_hit["document_id"], project="alpha", grantee="default")
        self.assertIn(ctx.exception.code, {"DENIED", "NOT_FOUND"})

        with self.assertRaises(Error) as ctx2:
            app.related(beta_dup["document_id"], project="alpha", grantee="default")
        self.assertIn(ctx2.exception.code, {"DENIED", "NOT_FOUND"})

        # search.lookup(mode="related", document_id=beta_dup, project="alpha") must also deny.
        with app.ws.database() as db:
            with self.assertRaises(Error) as ctx3:
                search.lookup(
                    db, app.ws, "related", mode="related",
                    document_id=beta_dup["document_id"], project="alpha", grantee="default",
                )
            self.assertIn(ctx3.exception.code, {"DENIED", "NOT_FOUND"})

    def test_mcp_alpha_not_denied_when_beta_revoked(self):
        app = self._setup_alpha_beta()
        # Capture an alpha handoff and an alpha context packet before revoking/testing.
        alpha_hit = app.search("falcon", project="alpha")["hits"][0]
        records.handoff(
            app.ws,
            {
                "project": "alpha", "task_id": "alpha-task-1", "goal": "alpha falcon goal",
                "decision": "use falcon", "next": "run alpha tests",
                "refs": [alpha_hit["path"]],
            },
            "op",
        )
        pkt = app.context("alpha falcon goal", "continuation", 8192, project="alpha")

        async def verify():
            async with connect("iso") as client:
                session = client.session
                for tool_name, args in (
                    ("lookup", {"workspace_id": "iso", "query": "alpha falcon goal", "mode": "resume", "project": "alpha"}),
                    ("lookup", {"workspace_id": "iso", "query": "falcon", "mode": "related", "project": "alpha",
                                "document_id": alpha_hit["document_id"]}),
                    ("build_context", {"workspace_id": "iso", "task": "alpha falcon goal", "recipe": "continuation",
                                       "budget": 8192, "project": "alpha"}),
                    ("get_project_map", {"workspace_id": "iso", "project": "alpha"}),
                    ("docs_status", {"workspace_id": "iso", "project": "alpha"}),
                    ("expand_context", {"workspace_id": "iso", "packet_id": pkt["packet_id"],
                                        "focus": "falcon", "additional_budget": 4096}),
                ):
                    res = await session.call_tool(tool_name, args)
                    self.assertFalse(res.isError, f"{tool_name}({args}) failed: {res.structuredContent}")
                    self.assertNotIn("beta/", str(res.structuredContent))

        asyncio.run(verify())

    def test_mcp_checked_result_rejects_mid_read_epoch_bump_and_revocation(self):
        app = self._setup_alpha_beta()
        orig_lookup = Librarian.lookup

        def bump_epoch_during_lookup(self_lib, *args, **kwargs):
            res = orig_lookup(self_lib, *args, **kwargs)
            with self_lib.ws.writer(), self_lib.ws.database() as db, store.transaction(db, write=True):
                store.advance_policy_epoch(db, self_lib.ws, "mid-read policy bump")
            return res

        async def verify_epoch_bump():
            # Invoke _serve's internal check indirectly by testing a patched lookup in-process via server module helper.
            with app.ws.database() as db:
                checked_gen, grantee, checked_epoch = server._host_scope(
                    db, "lookup", {"query": "falcon", "mode": "exact", "project": "alpha"}
                )
            with mock.patch.object(Librarian, "lookup", bump_epoch_during_lookup):
                res = Librarian("iso").lookup("falcon", mode="exact", project="alpha", grantee=grantee)
            with self.assertRaises(Error) as ctx:
                server._checked_result(
                    app.ws, res,
                    checked_generation=checked_gen,
                    checked_epoch=checked_epoch,
                    grantee=grantee,
                    project_id="alpha",
                    tool_name="lookup",
                )
            self.assertIn(ctx.exception.code, {"DENIED", "STALE"})

        asyncio.run(verify_epoch_bump())

    def test_mcp_checked_result_rejects_mid_read_revocation(self):
        app = self._setup_alpha_beta()
        with app.ws.database() as db:
            checked_gen, grantee, checked_epoch = server._host_scope(
                db, "lookup", {"query": "falcon", "mode": "exact", "project": "alpha"}
            )
            alpha_grant_id = db.execute(
                "SELECT grant_id FROM project_grants WHERE project_id='alpha' AND revoked_g IS NULL LIMIT 1"
            ).fetchone()[0]
        res = Librarian("iso").lookup("falcon", mode="exact", project="alpha", grantee=grantee)
        app.revoke_project_grant(alpha_grant_id, reason="mid-read revoke")
        with self.assertRaises(Error) as ctx:
            server._checked_result(
                app.ws, res,
                checked_generation=checked_gen,
                checked_epoch=checked_epoch,
                grantee=grantee,
                project_id="alpha",
                tool_name="lookup",
            )
        self.assertIn(ctx.exception.code, {"DENIED", "STALE"})

    def test_mcp_budgeted_lookup_filters_once(self):
        app = self._setup_alpha_beta()
        call_count = 0
        orig_filter = server._filter_mcp_result

        def counting_filter(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            return orig_filter(*args, **kwargs)

        with mock.patch.object(server, "_filter_mcp_result", counting_filter):
            out = server._call_tool_sync(
                "iso", "lookup",
                {"workspace_id": "iso", "query": "alpha/guide.md", "mode": "exact",
                 "project": "alpha", "budget": 4096, "meter": "bytes"},
                allow_register=False,
            )
        self.assertFalse(out.isError, out)
        self.assertEqual(call_count, 1, f"Expected single privacy filter on budgeted lookup, got {call_count}")

    def test_write_pages_does_not_shadow_project_or_leak_revoked_handoffs(self):
        app = self._setup_alpha_beta()
        self.put("alpha/alpha_warn.bin", "\x00\x01\x02binary")
        app.scan(True)
        # Re-grant beta temporarily to record a beta handoff, then revoke beta again.
        gb = app.grant_project("beta", "default", scope="read", reason="temp")
        records.handoff(
            app.ws,
            {
                "project": "beta", "task_id": "beta-secret-task",
                "goal": "beta secret handoff goal XYZ",
                "decision": "private", "next": "do beta", "refs": ["beta/notes.md"],
            },
            "op",
        )
        app.revoke_project_grant(gb["grant_id"], reason="revoked again")
        stage = self.tmp / "stage_handoff"
        stage.mkdir()
        with app.ws.database() as db:
            gen = store.current(db)
            pmap = views.logical_map(db, app.ws, project="alpha", grantee="default")
            views.write_pages(stage, app.ws, db, gen, pmap["entries"], project="alpha", grantee="default")
        index_text = (stage / "INDEX.md").read_text(encoding="utf-8")
        review_text = (stage / "review" / "INDEX.md").read_text(encoding="utf-8")
        self.assertNotIn("beta secret handoff goal XYZ", index_text)
        self.assertIn("alpha/alpha\\_warn.bin", review_text)
        self.assertNotIn("beta/beta\\_warn.bin", review_text)
        self.assertNotIn("beta/beta_warn.bin", review_text)

    def test_view_data_sanitizes_superseded_twin_path(self):
        app = self._setup_alpha_beta()
        fake_assessed = {
            "authority": "requires_review",
            "requires_review": True,
            "content_matches_superseded_revision": {
                "path": "alpha/old_TOPSECRET_TOKEN.md",
                "same_project": True,
            },
        }
        with mock.patch.object(views, "authority_assessment", return_value=fake_assessed):
            with app.ws.database() as db:
                _, entries = views.view_data(db, app.ws, project="alpha", grantee="default")
        self.assertTrue(entries)
        for entry in entries:
            twin = entry.get("content_matches_superseded_revision")
            self.assertIsNotNone(twin)
            self.assertNotIn("TOPSECRET_TOKEN", twin["path"])

    def test_mcp_budgeted_lookup_refilters_after_dropping_suggestions(self):
        import json
        app = self._setup_alpha_beta()
        self.put("alpha/long.md", "alpha falcon doc " + ("word " * 80))
        app.scan(True)
        orig_lookup = search.lookup

        def lookup_with_suggestions(*a, **kw):
            r = orig_lookup(*a, **kw)
            r["suggestions"] = [{"query": "x" * 600, "reason": "hint"}]
            return r

        with app.ws.database() as db:
            base_r = orig_lookup(db, app.ws, "alpha/long.md", mode="exact", project="alpha", grantee="default")
        from librarian.common import packed
        from mcp import types as mcp_types
        # Compute exact MCP CallToolResult size without suggestions, then add headroom smaller than the suggestion.
        no_sug = dict(base_r, omitted_suggestions=1)
        wrapped_no_sug = mcp_types.CallToolResult(
            structuredContent=no_sug,
            content=[mcp_types.TextContent(type="text", text=packed(no_sug))],
        ).model_dump(mode="json", by_alias=True, exclude_none=True)
        budget = max(1024, len(packed(wrapped_no_sug).encode()) + 100)
        with mock.patch.object(search, "lookup", lookup_with_suggestions):
            out = server._call_tool_sync(
                "iso", "lookup",
                {"workspace_id": "iso", "query": "alpha/long.md", "mode": "exact",
                 "project": "alpha", "budget": budget, "meter": "bytes"},
                allow_register=False,
            )
        self.assertFalse(out.isError, out)
        self.assertNotIn("suggestions", out.structuredContent)
        self.assertEqual(out.structuredContent.get("omitted_suggestions"), 1)

    def test_mcp_checked_result_rechecks_expand_context_without_project_param(self):
        app = self._setup_alpha_beta()
        pkt = app.context("alpha falcon", "continuation", 8192, project="alpha")
        with app.ws.database() as db:
            cg, gr, ce = server._host_scope(
                db, "expand_context",
                {"packet_id": pkt["packet_id"], "focus": "falcon", "additional_budget": 4096},
            )
            pinned, _ = search.selected_generation(db, None)
            checked_projects = server._resolved_checked_projects(
                db, "expand_context",
                {"packet_id": pkt["packet_id"], "focus": "falcon", "additional_budget": 4096},
                pinned, cg,
            )
            alpha_grant_id = db.execute(
                "SELECT grant_id FROM project_grants WHERE project_id='alpha' AND revoked_g IS NULL LIMIT 1"
            ).fetchone()[0]
        self.assertEqual(checked_projects, ("alpha",))
        # Simulate grant revocation without epoch bump to specifically verify grant recheck.
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            db.execute("UPDATE project_grants SET revoked_g=0 WHERE grant_id=?", (alpha_grant_id,))
        with self.assertRaises(Error) as ctx:
            server._checked_result(
                app.ws, {"packet_id": pkt["packet_id"]},
                checked_generation=cg, checked_epoch=ce, grantee=gr,
                project_id=None, tool_name="expand_context",
                checked_projects=checked_projects,
            )
        self.assertEqual(ctx.exception.code, "DENIED")
        # _host_scope itself must also deny expand_context when the parent packet's project grant is revoked.
        with app.ws.database() as db:
            with self.assertRaises(Error) as ctx_host:
                server._host_scope(
                    db, "expand_context",
                    {"packet_id": pkt["packet_id"], "focus": "falcon", "additional_budget": 4096},
                )
        self.assertEqual(ctx_host.exception.code, "DENIED")

    def test_api_obligations_and_task_reads_enforce_grants(self):
        app = self._setup_alpha_beta()
        with self.assertRaises(Error) as ctx:
            app.obligations("beta")
        self.assertEqual(ctx.exception.code, "DENIED")
        with self.assertRaises(Error) as ctx2:
            app.check_task("beta", "t1", "e1")
        self.assertEqual(ctx2.exception.code, "DENIED")
        with self.assertRaises(Error) as ctx3:
            app.task_show("beta", "t1")
        self.assertEqual(ctx3.exception.code, "DENIED")
        obs = app.obligations()
        self.assertTrue(all(r.get("project") != "beta" for r in obs["obligations"]))


if __name__ == "__main__":
    unittest.main()
