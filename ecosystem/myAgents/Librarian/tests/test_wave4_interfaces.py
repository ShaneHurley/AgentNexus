"""Scoped Wave 4 tests for P04: CLI, Python API, and real stdio MCP surface."""
import asyncio
import contextlib
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import librarian
from librarian import cli, config, history, store
from librarian.adapter import ContextRequest, connect
from librarian.api import Librarian
from librarian.common import Error, packed
from librarian.server import tools_for


class Wave4InterfacesTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix="nexus-w4-if-", dir="/private/tmp")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "repo"
        self.root.mkdir()
        (self.root / "alpha").mkdir()
        (self.root / "beta").mkdir()
        (self.root / "alpha" / "guide.md").write_text(
            "# Alpha Guide\n\nAlpha falcon configuration guide.\n", encoding="utf-8"
        )
        (self.root / "alpha" / "service.py").write_text(
            "def start_falcon():\n    return 'falcon'\n", encoding="utf-8"
        )
        (self.root / "beta" / "notes.md").write_text(
            "# Beta Notes\n\nBeta osprey reference.\n", encoding="utf-8"
        )
        self.home = self.base / "home"
        self.env = patch.dict(os.environ, {"LIBRARIAN_HOME": str(self.home)})
        self.env.start()
        self.addCleanup(self.env.stop)

    def run_cli(self, *argv):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = cli.main([*argv, "--json"])
        payload = json.loads(stdout.getvalue())
        return code, payload, stderr.getvalue()

    def test_runtime_inside_candidate_and_mcp_tool_allowlist(self):
        cand_root = Path(__file__).resolve().parents[1] / "librarian"
        self.assertTrue(Path(librarian.__file__).resolve().is_relative_to(cand_root))

        ro_tools = set(tools_for(False))
        expected_ro = {
            "workspace_status", "job_status", "search", "lookup", "get_document",
            "get_project_map", "get_related", "build_context", "expand_context",
            "check_task", "history_search", "history_show", "history_diff", "docs_status",
        }
        self.assertEqual(ro_tools, expected_ro)
        self.assertEqual(len(ro_tools), 14)

        reg_tools = set(tools_for(True))
        self.assertEqual(len(reg_tools), 16)
        forbidden = {
            "onboard", "init", "review", "relate", "reactivate", "revoke_link",
            "waive", "invalidate", "docs_publish", "docs_build", "history_export",
            "history_restore_head", "history_forget", "backup", "restore",
            "split_project", "merge_projects", "rebind_root", "share_root",
            "grant_project", "revoke_project_grant",
        }
        self.assertFalse(reg_tools & forbidden)

    def test_cli_and_api_onboard_refresh_lookup_boundaries_history_docs_and_error_sanitization(self):
        # 1. CLI onboard preview + confirm without writing into source repo.
        code, env_prev, _ = self.run_cli(
            "onboard", str(self.root), "--workspace", "demo", "--preview", "--mode", "components"
        )
        self.assertEqual(code, 0, env_prev)
        preview = env_prev["data"]
        self.assertIn("preview_id", preview)
        self.assertEqual(preview["mode"], "components")

        code, env_conf, _ = self.run_cli(
            "onboard", str(self.root), "--workspace", "demo", "--confirm",
            "--mode", "components", "--preview-id", preview["preview_id"],
            "--expected-fingerprint", preview["fingerprint"],
        )
        self.assertEqual(code, 0, env_conf)
        self.assertIn("confirmed_g", env_conf["data"])
        self.assertFalse((self.root / "docs").exists())
        self.assertEqual(len(env_conf["data"]["projects"]), 1)
        proj_id = env_conf["data"]["projects"][0]
        self.assertIsInstance(proj_id, str)

        app = Librarian("demo")

        # 2. Refresh after editing a source file.
        (self.root / "alpha" / "guide.md").write_text(
            "# Alpha Guide\n\nAlpha kestrel configuration guide.\n", encoding="utf-8"
        )
        code, env_ref, _ = self.run_cli("refresh", "--workspace", "demo")
        self.assertEqual(code, 0, env_ref)
        self.assertGreaterEqual(env_ref["data"]["generation"], 1)

        # 3. Lookup via CLI + API across modes, budget, meter, and project scope.
        code, env_lk, _ = self.run_cli(
            "lookup", "kestrel", "--workspace", "demo", "--mode", "reuse",
            "--budget", "4096", "--meter", "bytes", "--project", proj_id,
        )
        self.assertEqual(code, 0, env_lk)
        self.assertTrue(any(h["path"] == "alpha/guide.md" for h in env_lk["data"]["hits"]))

        api_lk = app.lookup("start_falcon", mode="exact", project=proj_id)
        self.assertTrue(any(h["path"] == "alpha/service.py" for h in api_lk["hits"]))

        # 4. History capture + CLI search/show/diff/export/verify + API restore_head/forget.
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            v1 = history.capture_version(
                db, proj_id, "doc-guide", "alpha/guide.md",
                b"# Guide v1\n\nOriginal kestrel guidance.\n", origin="capture", reason="v1",
            )
            v2 = history.capture_version(
                db, proj_id, "doc-guide", "alpha/guide.md",
                b"# Guide v2\n\nUpdated kestrel guidance.\n", origin="capture", reason="v2",
            )

        code, env_hs, _ = self.run_cli("history", "search", proj_id, "kestrel", "--workspace", "demo")
        self.assertEqual(code, 0, env_hs)
        self.assertTrue(env_hs["data"]["hits"])

        code, env_hshow, _ = self.run_cli(
            "history", "show", proj_id, v1["version_id"], "--workspace", "demo"
        )
        self.assertEqual(code, 0, env_hshow)
        self.assertEqual(env_hshow["data"]["version_id"], v1["version_id"])

        code, env_hdiff, _ = self.run_cli(
            "history", "diff", proj_id, v1["version_id"], v2["version_id"], "--workspace", "demo"
        )
        self.assertEqual(code, 0, env_hdiff)
        self.assertIn("Updated kestrel guidance", env_hdiff["data"]["diff"])

        export_target = self.base / "exported_v1.md"
        code, env_hexp, _ = self.run_cli(
            "history", "export", proj_id, v1["version_id"],
            "--output", str(export_target), "--workspace", "demo",
        )
        self.assertEqual(code, 0, env_hexp)
        self.assertTrue(export_target.exists())

        code, env_hver, _ = self.run_cli("history", "verify", "--workspace", "demo", "--strict")
        self.assertEqual(code, 0, env_hver)
        self.assertIs(env_hver["data"]["ok"], True)

        restored = app.history_restore_head(proj_id, v1["version_id"], "restore v1")
        self.assertEqual(restored["content_key"], v1["content_key"])

        # 5. Docs build (private) + preview + publish requires --publish + status.
        code, env_db, _ = self.run_cli("docs", "build", "--workspace", "demo")
        self.assertEqual(code, 0, env_db)
        self.assertEqual(env_db["data"]["mode"], "private")
        self.assertFalse((self.root / "docs").exists())

        code, env_dp_fail, _ = self.run_cli("docs", "publish", "--workspace", "demo")
        self.assertNotEqual(code, 0)
        self.assertEqual(env_dp_fail["error"]["code"], "INVALID")

        code, env_prev_docs, _ = self.run_cli("docs", "preview", "--publish", "--workspace", "demo")
        self.assertEqual(code, 0, env_prev_docs)
        docs_prev_id = env_prev_docs["data"]["preview_id"]

        code, env_dp_ok, _ = self.run_cli(
            "docs", "publish", "--publish", "--preview-id", docs_prev_id, "--workspace", "demo"
        )
        self.assertEqual(code, 0, env_dp_ok)
        self.assertEqual(env_dp_ok["data"]["mode"], "published")

        code, env_ds, _ = self.run_cli("docs", "status", "--workspace", "demo")
        self.assertEqual(code, 0, env_ds)
        self.assertIn("manifests", env_ds["data"])

        # 6. Boundary grant/revoke + CLI secret sanitization on errors.
        multi_root = self.base / "multi"
        import shutil
        shutil.copytree(self.root, multi_root, ignore=shutil.ignore_patterns("docs"))
        Librarian.onboard(app, str(multi_root), workspace="multi", mode="multi", confirm=True)
        collection = Librarian("multi")
        collection.refresh()
        grant = collection.grant_project("beta", "default", scope="read", reason="test grant")
        revoked = collection.revoke_project_grant(grant["grant_id"], reason="revoke beta")
        self.assertEqual(revoked["grant_id"], grant["grant_id"])
        with self.assertRaises(Error) as denied:
            collection.lookup("osprey", project="beta", grantee="default")
        self.assertEqual(denied.exception.code, "DENIED")

        with patch.object(Librarian, "status", side_effect=Error("INVALID", "Bad sk-secret1234567890abcd")):
            code, env_err, _ = self.run_cli("status", "--workspace", "demo")
        self.assertNotEqual(code, 0)
        self.assertNotIn("sk-secret1234567890abcd", env_err["error"]["message"])
        self.assertEqual("Bad [redacted:credential]", env_err["error"]["message"])

    def test_real_stdio_mcp_tools_scope_history_docs_and_redaction(self):
        store.init(self.root, "demo", config.policy_for())
        app = Librarian("demo")
        app.scan(True)
        app.project_root("alpha", "alpha")
        app.project_root("beta", "beta")
        app.grant_project("alpha", "default", reason="test")
        app.grant_project("beta", "default", reason="test")
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            v1 = history.capture_version(
                db, "alpha", "doc-guide", "alpha/guide.md",
                b"# Alpha v1\n\nFalcon first.\n", origin="capture", reason="v1",
            )
            v2 = history.capture_version(
                db, "alpha", "doc-guide", "alpha/guide.md",
                b"# Alpha v2\n\nFalcon second.\n", origin="capture", reason="v2",
            )
        with self.assertRaises(Error) as ambiguous:
            app.docs_build()
        self.assertEqual(ambiguous.exception.code, "INVALID")
        app.docs_build(project_id="alpha")

        async def verify():
            async with connect("demo") as client:
                listed = await client.session.list_tools()
                names = {tool.name for tool in listed.tools}
                self.assertEqual(len(names), 14)
                self.assertIn("lookup", names)
                self.assertIn("history_search", names)
                self.assertIn("history_show", names)
                self.assertIn("history_diff", names)
                self.assertIn("docs_status", names)
                self.assertNotIn("propose_reorganization", names)
                self.assertNotIn("onboard", names)

                lk = await client.lookup("falcon", mode="reuse", project="alpha")
                self.assertTrue(any(h["path"] == "alpha/guide.md" for h in lk["hits"]))

                sr = await client.call("search", query="falcon", project="alpha")
                hit = sr["hits"][0]
                opened = await client.call(
                    "get_document",
                    document_id=hit["document_id"],
                    revision_id=hit["revision_id"],
                    chunk_id=hit["chunk_id"],
                    project="alpha",
                )
                self.assertEqual(opened["path"], hit["path"])

                pm = await client.call("get_project_map", project="alpha")
                self.assertIn("entries", pm)

                rel = await client.call("get_related", document_id=hit["document_id"], project="alpha")
                self.assertIn("related", rel)

                ctx = await client.context(ContextRequest(task="falcon", recipe="reuse", budget=4096, project="alpha"))
                self.assertTrue(ctx["evidence"])

                hs = await client.history_search("alpha", "Falcon")
                self.assertTrue(hs["hits"])
                hshow = await client.history_show("alpha", v1["version_id"])
                self.assertEqual(hshow["version_id"], v1["version_id"])
                hdiff = await client.history_diff("alpha", v1["version_id"], v2["version_id"])
                self.assertIn("Falcon second", hdiff["diff"])

                ds = await client.docs_status("alpha")
                self.assertIn("manifests", ds)

                # Negative control: cross-workspace request rejected.
                wrong_ws = await client.session.call_tool("workspace_status", {"workspace_id": "other"})
                self.assertTrue(wrong_ws.isError)
                self.assertEqual(wrong_ws.structuredContent["code"], "DENIED")

                # Negative control: mutating tool not exposed.
                missing_tool = await client.session.call_tool("docs_publish", {"workspace_id": "demo"})
                self.assertTrue(missing_tool.isError)
                self.assertEqual(missing_tool.structuredContent["code"], "DENIED")

        asyncio.run(verify())

        # Revoke beta grant and confirm MCP rejects beta lookups/context/history.
        app.grant_project("alpha", "default", scope="read")
        grant = app.grant_project("beta", "default", scope="read")
        app.revoke_project_grant(grant["grant_id"], reason="revoke beta")

        async def verify_revoked():
            async with connect("demo") as client:
                with self.assertRaises(Error) as caught:
                    await client.lookup("osprey", project="beta")
                self.assertEqual(caught.exception.code, "DENIED")
                allowed = await client.session.call_tool("lookup", {
                    "workspace_id": "demo", "query": "alpha/guide.md", "mode": "exact",
                    "budget": 2048, "meter": "bytes",
                })
                self.assertFalse(allowed.isError, allowed)
                self.assertIn("alpha/guide.md", {hit["path"] for hit in allowed.structuredContent["hits"]})
                serialized = packed(allowed.model_dump(mode="json", by_alias=True, exclude_none=True))
                self.assertLessEqual(len(serialized.encode()), 2048)
                self.assertNotIn("beta/", serialized)
                safe_miss = await client.lookup("osprey", mode="reuse")
                self.assertFalse(safe_miss["hits"])
                self.assertNotIn("beta/", packed(safe_miss))

        asyncio.run(verify_revoked())


if __name__ == "__main__":
    unittest.main()
