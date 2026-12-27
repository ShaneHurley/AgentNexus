"""End-to-end M2-M5 workflow tests covering all 8 consolidated Draft 2 modules:
- M2: families registration & atomic active selection
- M2/M4: owner methods DB coupled to RestrictionLedger epoch
- M3: actual organized working-copy creation with compiled native/exclusive_rename.c,
      D03 secret/.env/path blockers, Markdown link rewriting, and output_journal
- M4: automatic claim drift detection on scan commit (claims/claim_support/claim_queue)
- M4: myVoice dated snapshot export and live return verification
- M4: broker stream protocol with strict validation and live ledger revocation kill
- M5: two-channel recovery freshness witness and scaled performance probe
"""

import io
import json
import os
from pathlib import Path
import tempfile
import time
import unittest

from librarian import api, backup, broker, ledger, scope, store
from librarian.common import Error
from librarian.config import policy_for


class M2M5WorkflowsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name).resolve()
        self.home = self.base / "home"
        self.root = self.base / "root"
        (self.root / "docs").mkdir(parents=True)
        (self.root / "results").mkdir(parents=True)
        (self.root / "docs" / "guide.md").write_text(
            "See [reference](ref.md#limits) and [remote](https://example.com).\nClaim: throughput is 120 req/s.\n",
            encoding="utf-8",
        )
        (self.root / "docs" / "ref.md").write_text("# Limits\n\nMax batch 32.\n", encoding="utf-8")
        (self.root / "results" / "bench.txt").write_text("throughput=120\n", encoding="utf-8")
        self._old_home = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(self.home)
        store.init(self.root, "m25", policy_for())
        self.app = api.Librarian("m25")
        self.app.scan(True)
        self.app.project_root("docs", "docs")
        self.app.project_root("results", "results")
        with self.app.ws.writer(), self.app.ws.database() as db, store.transaction(db, write=True):
            g = store.current(db)
            epoch = store.current_policy_epoch(db)
            for p in ("docs", "results"):
                pid = scope._resolve_project_id(db, p)
                db.execute(
                    "INSERT INTO project_grants VALUES(?,?,?,?,?,?,NULL,?,?,?)",
                    (f"g-{p}", pid, "default", "read", epoch, g, "test", "owner", "2026-12-23T00:00:00Z"),
                )

    def tearDown(self):
        if self._old_home is None:
            os.environ.pop("LIBRARIAN_HOME", None)
        else:
            os.environ["LIBRARIAN_HOME"] = self._old_home
        self._tmp.cleanup()

    def test_m2_families_atomic_selection(self):
        self.app.family_register("fam-ctrl", "docs", "v2", "controller/v2", "a" * 64, state="active")
        self.app.family_register("fam-ctrl", "docs", "v3", "controller/v3", "b" * 64, state="candidate")
        # Direct second active member rejected.
        with self.assertRaises(Error):
            self.app.family_register("fam-ctrl", "docs", "v3", "controller/v3", "b" * 64, state="active")
        sel = self.app.family_select("fam-ctrl", "v3", actor="owner", reason="v3 passed pilot")
        self.assertEqual(sel["active_member"], "v3")
        self.assertEqual(sel["prior_member"], "v2")
        info = self.app.family_list("fam-ctrl")
        self.assertEqual(info["active_member"], "v3")
        states = {m["member_id"]: m["state"] for m in info["members"]}
        self.assertEqual(states["v2"], "superseded")
        self.assertEqual(states["v3"], "active")
        self.assertEqual(len(info["events"]), 1)

    def test_m2_m4_methods_coupled_to_restriction_ledger(self):
        self.app.method_add(
            method_id="m-retry", version=1,
            body="Reset connection only on idempotent ops.",
            counterexample="POST may duplicate writes.",
            test_hint="Run retry suite.",
            collection="net", aliases=["Retry Reset"],
            project_id="docs", span_id="sp-1", approval_id="ap-1",
        )
        grant = self.app.method_grant(
            subject="worker-a", destination="dest-1", collection="net", purpose="debug"
        )
        hit = self.app.method_lookup(
            subject="worker-a", destination="dest-1", purpose="debug", collection="net", query="retry reset"
        )
        self.assertEqual(len(hit["methods"]), 1)
        self.assertNotIn("sp-1", str(hit))
        # Revoking advances RestrictionLedger epoch and immediately hides methods.
        rev = self.app.method_revoke(grant["grant_id"])
        self.assertGreater(rev["policy_epoch"], grant["epoch"])
        after = self.app.method_lookup(
            subject="worker-a", destination="dest-1", purpose="debug", collection="net", query="retry reset"
        )
        self.assertEqual(after["methods"], [])
        out = self.app.method_outcome("dest-1", "m-retry", 1, "accepted", "run-1")
        self.assertEqual(out["state"], "accepted")

    def test_m3_organized_working_copy_publish_and_blockers(self):
        dest = self.base / "published-copy"
        mappings = {
            "docs/guide.md": "guide/index.md",
            "docs/ref.md": "reference/ref.md",
        }
        # Preview creates approval, does NOT write destination.
        preview = self.app.copy_apply("docs", str(dest), mappings=mappings, profile="github-ready")
        self.assertFalse(preview["written"])
        self.assertFalse(dest.exists())
        approval = preview["approval"]

        # Actual publish compiles native/exclusive_rename.c, rewrites links, and keeps originals untouched.
        orig_guide = (self.root / "docs" / "guide.md").read_text(encoding="utf-8")
        pub = self.app.copy_apply("docs", str(dest), mappings=mappings, profile="github-ready", approve=approval)
        self.assertTrue(pub["written"])
        self.assertEqual(pub["files_written"], 2)
        self.assertTrue((dest / "guide" / "index.md").is_file())
        self.assertTrue((dest / "reference" / "ref.md").is_file())
        rewritten = (dest / "guide" / "index.md").read_text(encoding="utf-8")
        self.assertIn("../reference/ref.md#limits", rewritten)
        self.assertIn("https://example.com", rewritten)
        # Original source file is untouched.
        self.assertEqual((self.root / "docs" / "guide.md").read_text(encoding="utf-8"), orig_guide)

        # Journal recorded phase='published'.
        with self.app.ws.database() as db:
            jrow = db.execute("SELECT phase FROM output_journal WHERE op_id=?", (pub["op_id"],)).fetchone()
            self.assertEqual(jrow["phase"], "published")

        # Existing destination refused (never overwritten).
        with self.assertRaises(Error) as ctx:
            self.app.copy_apply("docs", str(dest), mappings=mappings, profile="github-ready")
        self.assertEqual(ctx.exception.code, "CONFLICT")

        # D03 blocker catches home paths and mapping to .env.local in github-ready profile.
        home_prefix = "/" + "Users"
        (self.root / "docs" / "local.md").write_text(f"Path: {home_prefix}/alice/private/data\n", encoding="utf-8")
        self.app.scan(True)
        bad_dest = self.base / "blocked-copy"
        plan = self.app.copy_plan(
            "docs", str(bad_dest),
            mappings={"docs/ref.md": ".env.local"},
            profile="github-ready",
        )
        codes = {c["code"] for c in plan["checks"]}
        self.assertIn("absolute_home_path", codes)
        self.assertIn("secret_path", codes)

    def test_m3_copy_plan_collision_and_stale_approval_rejected(self):
        dest = self.base / "collision-copy"
        # Two files colliding under NFC + casefold.
        with self.assertRaises(Error):
            self.app.copy_apply(
                "docs", str(dest),
                mappings={"docs/guide.md": "README.md", "docs/ref.md": "readme.md"},
            )
        # RestrictionLedger advance invalidates pending copy approval.
        dest2 = self.base / "stale-copy"
        preview = self.app.copy_apply("docs", str(dest2))
        ledger.workspace_ledger(self.app.ws).record_restriction("revoke", "some-item")
        with self.assertRaises(Error) as ctx:
            self.app.copy_apply("docs", str(dest2), approve=preview["approval"])
        self.assertEqual(ctx.exception.code, "STALE")

    def test_m4_automatic_claim_drift_detection_on_scan(self):
        self.app.project_root("docs", "docs")
        # Include results file under docs project for same-project claim support test.
        (self.root / "docs" / "bench.txt").write_text("throughput=120\n", encoding="utf-8")
        self.app.scan(True)
        raw = (self.root / "docs" / "guide.md").read_bytes()
        start = raw.index(b"Claim:")
        end = raw.index(b"\n", start)

        unlocked = self.app.claim_add(
            "docs", "docs/guide.md", start, end,
            predicate="throughput", expected="120", unit="req/s",
            locked=False, support_paths=["docs/bench.txt"],
        )
        locked = self.app.claim_add(
            "docs", "docs/guide.md", start, end,
            predicate="historical_throughput", expected="120", unit="req/s",
            locked=True, support_paths=["docs/bench.txt"],
        )
        self.assertEqual(self.app.claim_queue("docs")["items"], [])

        # Modify support file and scan -> automatic hook populates claim_queue without editing guide.md.
        orig_guide = (self.root / "docs" / "guide.md").read_bytes()
        (self.root / "docs" / "bench.txt").write_text("throughput=240\n", encoding="utf-8")
        self.app.scan(True)
        q = self.app.claim_queue("docs")["items"]
        self.assertEqual(len(q), 1)
        self.assertEqual(q[0]["claim_id"], unlocked["id"])
        self.assertEqual(q[0]["claim_state"], "review_required")
        # guide.md was NOT auto-edited.
        self.assertEqual((self.root / "docs" / "guide.md").read_bytes(), orig_guide)
        # Locked claim remained historical.
        with self.app.ws.database() as db:
            lrow = db.execute("SELECT state FROM claims WHERE id=?", (locked["id"],)).fetchone()
            self.assertEqual(lrow["state"], "historical")

        res = self.app.claim_resolve(unlocked["id"], q[0]["g"], action="acknowledge", reason="reviewed")
        self.assertEqual(res["state"], "acknowledged")
        self.assertEqual(self.app.claim_queue("docs")["items"], [])

    def test_m4_voice_export_and_live_return_verification(self):
        from librarian import briefs
        preview = briefs.run(
            self.app.ws, "remember", "docs",
            source="docs/guide.md", line=2, kind="fact",
            target=None, destination=None, aliases=[], approve=None,
        )
        item = briefs.run(
            self.app.ws, "remember", "docs",
            source="docs/guide.md", line=2, kind="fact",
            target=None, destination=None, aliases=[], approve=preview["approval"],
        )["id"]

        snap_path = self.base / "voice-snap.json"
        exported = self.app.voice_export("docs", "draft-1", "owner", str(snap_path), as_of="2026-12-23")
        self.assertTrue(exported["exported"])
        snap = json.loads(snap_path.read_text(encoding="utf-8"))

        # Valid return accepted.
        ret_ok = self.base / "ret-ok.json"
        ret_ok.write_text(json.dumps({
            "draft_id": "draft-1",
            "snapshot_digest": snap["snapshot_digest"],
            "claims": [{"span": "Throughput is 120 req/s.", "refs": [item]}],
        }), encoding="utf-8")
        ver_ok = self.app.voice_verify(str(snap_path), str(ret_ok))
        self.assertTrue(ver_ok["accepted"])

        # Numeric mismatch rejected.
        ret_bad = self.base / "ret-bad.json"
        ret_bad.write_text(json.dumps({
            "draft_id": "draft-1",
            "snapshot_digest": snap["snapshot_digest"],
            "claims": [{"span": "Throughput is 999 req/s.", "refs": [item]}],
        }), encoding="utf-8")
        ver_bad = self.app.voice_verify(str(snap_path), str(ret_bad))
        self.assertFalse(ver_bad["accepted"])
        self.assertTrue(any(i["code"] == "numeric_mismatch" for i in ver_bad["issues"]))

        # Changing project revision invalidates return against live workspace.
        (self.root / "docs" / "extra.md").write_text("New file.\n", encoding="utf-8")
        self.app.scan(True)
        ver_stale = self.app.voice_verify(str(snap_path), str(ret_ok))
        self.assertFalse(ver_stale["accepted"])
        self.assertTrue(any(i["code"] == "stale_project_revision" for i in ver_stale["issues"]))

    def test_m4_broker_stream_and_live_revocation(self):
        from librarian import briefs
        preview = briefs.run(
            self.app.ws, "remember", "docs",
            source="docs/guide.md", line=2, kind="fact",
            target=None, destination=None, aliases=[], approve=None,
        )
        item = briefs.run(
            self.app.ws, "remember", "docs",
            source="docs/guide.md", line=2, kind="fact",
            target=None, destination=None, aliases=[], approve=preview["approval"],
        )["id"]

        reg = ledger.workspace_ledger(self.app.ws)
        stdin = io.BytesIO(b'{"op":"read","ref":"E1"}\n{"op":"read","ref":"E1","op":"brief"}\n')
        stdout = io.StringIO()
        broker.serve_broker(
            self.app.ws, "docs", ttl=30, ledger_store=reg,
            stdin=stdin, stdout=stdout,
            role="writer", goal="Check claim", items=[item], reuse=None,
        )
        lines = stdout.getvalue().strip().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(json.loads(lines[0])["ref"], "E1")
        self.assertEqual(json.loads(lines[1]), {"error": "unavailable"})

        # Revocation in RestrictionLedger kills live session immediately.
        bs = broker.BrokerSession(
            self.app.ws, "docs", ttl=30, ledger_store=reg,
            role="writer", goal="Check claim", items=[item], reuse=None,
        )
        self.assertEqual(bs.handle_request({"op": "read", "ref": "E1"})["ref"], "E1")
        reg.record_restriction("revoke", "docs")
        with self.assertRaises(Error):
            bs.handle_request({"op": "read", "ref": "E1"})

    def test_m5_two_channel_recovery_witness_and_perf_probe(self):
        reg = ledger.workspace_ledger(self.app.ws)
        backup_dir = self.base / "bk"
        witness_path = self.base / "witness.json"
        binfo = self.app.backup(str(backup_dir), witness_output=str(witness_path))
        self.assertTrue(witness_path.is_file())
        witness = json.loads(witness_path.read_text(encoding="utf-8"))
        local_head = self.app.restriction_head()
        self.assertTrue(ledger.verify_freshness_witness(local_head, witness)["verified"])

        # Tampered witness rejected.
        tampered = dict(witness, restriction_seq=999)
        self.assertFalse(ledger.verify_freshness_witness(local_head, tampered)["verified"])

        # Backup behind witness fails closed.
        reg.record_restriction("revoke", "later-event")
        newer_witness = ledger.export_witness(reg.head())
        stale_check = ledger.verify_freshness_witness(local_head, newer_witness)
        self.assertFalse(stale_check["verified"])
        self.assertEqual(stale_check["reason"], "backup_behind_witness")

        # Restore with matching witness verifies cleanly against backed-up ledger head.
        restore_home = self.base / "restore-home"
        old = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(restore_home)
        try:
            rinfo = backup.restore(str(backup_dir), "m25", self.root, witness=str(witness_path))
            self.assertEqual(rinfo["recovery_mode"], "verified")
            self.assertTrue(rinfo["freshness_check"]["verified"])
            self.assertTrue(rinfo["approvals_invalidated"])
            self.assertEqual(api.Librarian("m25").recovery_status()["recovery_mode"], "verified")
        finally:
            os.environ["LIBRARIAN_HOME"] = old

        # Restore against a newer witness (backup behind witness) enters unverified_freshness_read_only.
        restore_home_stale = self.base / "restore-home-stale"
        newer_witness_path = self.base / "newer-witness.json"
        newer_witness_path.write_text(json.dumps(newer_witness), encoding="utf-8")
        os.environ["LIBRARIAN_HOME"] = str(restore_home_stale)
        try:
            rinfo_stale = backup.restore(str(backup_dir), "m25", self.root, witness=str(newer_witness_path))
            self.assertEqual(rinfo_stale["recovery_mode"], "unverified_freshness_read_only")
            self.assertEqual(rinfo_stale["freshness_check"]["reason"], "backup_behind_witness")
            self.assertEqual(api.Librarian("m25").recovery_status()["recovery_mode"], "unverified_freshness_read_only")
        finally:
            os.environ["LIBRARIAN_HOME"] = old

        # Scaled mini performance probe (200 files) verifying real timings.
        perf_dir = self.root / "perf"
        perf_dir.mkdir()
        for i in range(200):
            (perf_dir / f"doc_{i:03d}.md").write_text(f"# Doc {i}\n\nValue {i}.\n", encoding="utf-8")
        t0 = time.perf_counter()
        self.app.scan(True)
        scan_ms = (time.perf_counter() - t0) * 1000
        self.app.project_root("perf", "perf")
        t1 = time.perf_counter()
        self.app.scan(True)
        inc_ms = (time.perf_counter() - t1) * 1000
        t2 = time.perf_counter()
        self.app.copy_plan("perf", str(self.base / "perf-copy"))
        plan_ms = (time.perf_counter() - t2) * 1000
        self.assertGreater(scan_ms, 0)
        self.assertGreater(inc_ms, 0)
        self.assertGreater(plan_ms, 0)

    def test_adversarial_fixes_round2(self):
        import subprocess
        import sys
        from librarian import briefs, worker

        # 1. Expired method grant must never return methods.
        self.app.method_add(
            method_id="m-exp", version=1, body="Expired.", counterexample="None.", test_hint="t",
            collection="expcol", aliases=["expired trick"], project_id="docs", span_id="s1", approval_id="a1",
        )
        self.app.method_grant(
            subject="w-exp", destination="d-exp", collection="expcol", purpose="p",
            expiry="2020-01-01T00:00:00Z",
        )
        self.assertEqual(
            self.app.method_lookup(
                subject="w-exp", destination="d-exp", purpose="p",
                collection="expcol", query="expired trick",
            )["methods"],
            [],
        )

        # 2. Copy approval is strictly bound to destination, profile, and expiry.
        d1 = self.base / "bind-dest-1"
        d2 = self.base / "bind-dest-2"
        prev = self.app.copy_apply("docs", str(d1), profile="presentation-preview")
        with self.assertRaises(Error) as ctx_dest:
            self.app.copy_apply("docs", str(d2), profile="presentation-preview", approve=prev["approval"])
        self.assertEqual(ctx_dest.exception.code, "STALE")
        with self.assertRaises(Error) as ctx_prof:
            self.app.copy_apply("docs", str(d1), profile="github-ready", approve=prev["approval"])
        self.assertEqual(ctx_prof.exception.code, "STALE")

        reg = ledger.workspace_ledger(self.app.ws)
        plan3 = self.app.copy_plan("docs", str(self.base / "bind-dest-3"))
        expired_appr = reg.create_approval(
            subject="owner", action="copy-apply", destination=str(self.base / "bind-dest-3"),
            selection_digest=plan3["inventory_digest"], output_digest=plan3["output_manifest_digest"],
            expires_at="2020-01-01T00:00:00Z",
        )
        with self.assertRaises(Error) as ctx_exp:
            self.app.copy_apply("docs", str(self.base / "bind-dest-3"), approve=expired_appr["approval_id"])
        self.assertEqual(ctx_exp.exception.code, "STALE")

        # 3. Copy plan rejects traversal mappings as Error("INVALID") and blocks project-escaping links.
        with self.assertRaises(Error) as ctx_trav:
            self.app.copy_plan("docs", str(self.base / "trav"), mappings={"docs/guide.md": "../escape.md"})
        self.assertEqual(ctx_trav.exception.code, "INVALID")

        (self.root / "docs" / "esc.md").write_text("Bad [leak](../results/bench.txt).\n", encoding="utf-8")
        self.app.scan(True)
        esc_plan = self.app.copy_plan("docs", str(self.base / "esc-out"))
        self.assertTrue(any(u["code"] == "link_escaped" for u in esc_plan["unresolved"]))
        with self.assertRaises(Error) as ctx_esc:
            self.app.copy_apply("docs", str(self.base / "esc-out"))
        self.assertEqual(ctx_esc.exception.code, "DENIED")
        (self.root / "docs" / "esc.md").unlink()
        self.app.scan(True)

        # 4. CLI rejects duplicate JSON keys in --mappings.
        env = dict(os.environ, LIBRARIAN_HOME=str(self.home))
        proc = subprocess.run(
            [sys.executable, "-m", "librarian", "copy-plan", "--workspace", "m25",
             "--project", "docs", "--destination", str(self.base / "dup-cli"),
             "--mappings", '{"docs/guide.md":"a.md","docs/guide.md":"b.md"}', "--json"],
            env=env, capture_output=True, text=True, check=False,
        )
        self.assertNotEqual(proc.returncode, 0)

        # 5. Claim acknowledge rebaselines support rev so unrelated scan does not re-enqueue.
        (self.root / "docs" / "sup.txt").write_text("v1\n", encoding="utf-8")
        (self.root / "docs" / "other.md").write_text("o1\n", encoding="utf-8")
        self.app.scan(True)
        raw = (self.root / "docs" / "guide.md").read_bytes()
        cl = self.app.claim_add("docs", "docs/guide.md", 0, 10, "p", "v1", support_paths=["docs/sup.txt"])
        (self.root / "docs" / "sup.txt").write_text("v2\n", encoding="utf-8")
        self.app.scan(True)
        q1 = self.app.claim_queue("docs")["items"]
        self.assertEqual(len(q1), 1)
        res = self.app.claim_resolve(cl["id"], q1[0]["g"], action="acknowledge", reason="reviewed")
        self.assertTrue(res["rebaselined"])
        (self.root / "docs" / "other.md").write_text("o2\n", encoding="utf-8")
        self.app.scan(True)
        self.assertEqual(self.app.claim_queue("docs")["items"], [])
        # Changing sup.txt again re-triggers drift detection.
        (self.root / "docs" / "sup.txt").write_text("v3\n", encoding="utf-8")
        self.app.scan(True)
        self.assertEqual(len(self.app.claim_queue("docs")["items"]), 1)

        # 6. Voice verify catches RestrictionLedger revocation and malformed snapshot JSON.
        rem = briefs.run(self.app.ws, "remember", "docs", source="docs/guide.md", line=2, kind="fact",
                         target=None, destination=None, aliases=[], approve=None)
        item = briefs.run(self.app.ws, "remember", "docs", source="docs/guide.md", line=2, kind="fact",
                          target=None, destination=None, aliases=[], approve=rem["approval"])["id"]
        snap_p = self.base / "v-snap.json"
        self.app.voice_export("docs", "d-rev", "owner", str(snap_p), as_of="2026-12-23")
        snap = json.loads(snap_p.read_text(encoding="utf-8"))
        ret_p = self.base / "v-ret.json"
        ret_p.write_text(json.dumps({"draft_id": "d-rev", "snapshot_digest": snap["snapshot_digest"], "claims": []}),
                         encoding="utf-8")
        reg.record_restriction("revoke", "docs")
        ver_revoked = self.app.voice_verify(str(snap_p), str(ret_p))
        self.assertFalse(ver_revoked["accepted"])
        self.assertTrue(any(i["code"] == "stale_policy_epoch" for i in ver_revoked["issues"]))

        bad_snap_p = self.base / "v-bad.json"
        bad_snap_p.write_text('{"draft_id":"x","snapshot_digest":"y","project_id":"docs","facts":"bad"}',
                              encoding="utf-8")
        ver_bad = self.app.voice_verify(str(bad_snap_p), str(ret_p))
        self.assertFalse(ver_bad["accepted"])
        self.assertTrue(any(i["code"] == "malformed_snapshot" for i in ver_bad["issues"]))

        # 7. Read-only worker.session must not create restrictions.sqlite on disk.
        ro_home = self.base / "ro-home"
        ro_root = self.base / "ro-root"
        (ro_root / "p").mkdir(parents=True)
        (ro_root / "p" / "note.md").write_text("Hello world.\n", encoding="utf-8")
        old_home = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(ro_home)
        try:
            store.init(ro_root, "ro", policy_for())
            ro_app = api.Librarian("ro")
            ro_app.scan(True)
            ro_app.project_root("p", "p")
            with ro_app.ws.writer(), ro_app.ws.database() as db, store.transaction(db, write=True):
                g = store.current(db)
                ep = store.current_policy_epoch(db)
                pid = scope._resolve_project_id(db, "p")
                db.execute(
                    "INSERT INTO project_grants VALUES(?,?,?,?,?,?,NULL,?,?,?)",
                    ("g-p", pid, "default", "read", ep, g, "t", "owner", "2026-12-23T00:00:00Z"),
                )
            r0 = briefs.run(ro_app.ws, "remember", "p", source="p/note.md", line=1, kind="fact",
                            target=None, destination=None, aliases=[], approve=None)
            it = briefs.run(ro_app.ws, "remember", "p", source="p/note.md", line=1, kind="fact",
                            target=None, destination=None, aliases=[], approve=r0["approval"])["id"]
            led_file = Path(ro_app.ws.directory) / "restrictions.sqlite"
            self.assertFalse(led_file.exists())
            worker.session(ro_app.ws, "p", ttl=30, role="writer", goal="Read only", items=[it], reuse=None)
            self.assertFalse(led_file.exists())
            # 8. Revoking project grant advances RestrictionLedger.
            seq_before = ro_app.restriction_head()["restriction_seq"]
            ro_app.revoke_project_grant("g-p", "revoke test")
            self.assertGreater(ro_app.restriction_head()["restriction_seq"], seq_before)
        finally:
            os.environ["LIBRARIAN_HOME"] = old_home

        # 9. Backup/restore rejects duplicate-key witness JSON and strips restored method grants.
        self.app.method_grant(subject="w-bk", destination="d-bk", collection="expcol", purpose="p")
        bk_dir = self.base / "bk-r2"
        w_file = self.base / "w-r2.json"
        self.app.backup(str(bk_dir), witness_output=str(w_file))
        bad_w = self.base / "w-dup.json"
        bad_w.write_text('{"restriction_seq":1,"restriction_seq":9999}', encoding="utf-8")
        rh = self.base / "rh-r2"
        old_home = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(rh)
        try:
            with self.assertRaises(Error) as ctx_w:
                backup.restore(str(bk_dir), "m25", self.root, witness=str(bad_w))
            self.assertEqual(ctx_w.exception.code, "INVALID")
            backup.restore(str(bk_dir), "m25", self.root, witness=str(w_file))
            restored_app = api.Librarian("m25")
            self.assertEqual(
                restored_app.method_lookup(
                    subject="w-bk", destination="d-bk", purpose="p",
                    collection="expcol", query="expired trick",
                )["methods"],
                [],
            )
        finally:
            os.environ["LIBRARIAN_HOME"] = old_home

    def test_cli_dispatch_new_commands(self):
        import subprocess
        import sys
        env = dict(os.environ, LIBRARIAN_HOME=str(self.home))
        for args in (
            ["family-list", "--workspace", "m25", "--family", "fam-none", "--json"],
            ["claim-queue", "--workspace", "m25", "--project", "docs", "--json"],
            ["restriction-head", "--workspace", "m25", "--json"],
            ["copy-plan", "--workspace", "m25", "--project", "docs",
             "--destination", str(self.base / "cli-copy-dest"), "--json"],
        ):
            proc = subprocess.run(
                [sys.executable, "-m", "librarian", *args],
                env=env, capture_output=True, text=True, check=True,
            )
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["status"], "ok")


if __name__ == "__main__":
    unittest.main()
