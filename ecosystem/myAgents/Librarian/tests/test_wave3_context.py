"""Scoped Wave 3 verification tests for Q02 (budgets, distractors, meters, cache) and Q03 (citations, expand)."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import librarian
from librarian import context, meter
from librarian.api import Librarian
from librarian.common import Error, digest, fingerprint, packed, uid, utc
from librarian.config import policy_for
from librarian.records import handoff
from librarian.store import advance_policy_epoch, current, init, transaction


CAND_LIB = Path(__file__).resolve().parents[1] / "librarian"


class Wave3BaseTest(unittest.TestCase):
    def setUp(self):
        tmp_root = "/private/tmp" if Path("/private/tmp").is_dir() else "/tmp"
        self.temp = tempfile.TemporaryDirectory(prefix="nexus-w3-ctx-", dir=tmp_root)
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "root"
        self.root.mkdir()
        self.home = self.base / "state"
        self.env = patch.dict(os.environ, {"LIBRARIAN_HOME": str(self.home)})
        self.env.start()
        self.addCleanup(self.env.stop)

    def put(self, rel: str, body: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        return path

    def open_app(self, files: dict[str, str], name="demo", **policy) -> Librarian:
        target_root = self.root if name == "demo" else self.base / f"root-{name}"
        target_root.mkdir(parents=True, exist_ok=True)
        for rel, body in files.items():
            path = target_root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")
        init(target_root, name, policy_for(**policy))
        app = Librarian(name)
        app.scan(True)
        return app

    def hit(self, app: Librarian, query: str, path: str | None = None) -> dict:
        return next(h for h in app.search(query)["hits"] if path in (None, h["path"]))


class RuntimeAndMeterTests(Wave3BaseTest):
    def test_librarian_resolves_inside_candidate_and_token_meter_rejects_missing_or_corrupt_vocab(self):
        resolved = Path(librarian.__file__).resolve()
        self.assertTrue(resolved.is_relative_to(CAND_LIB.resolve()), str(resolved))

        app = self.open_app({"p/a.md": "harrier alpha text"})
        # Missing vocabulary MUST raise UNAVAILABLE and never substitute bytes.
        with patch.dict(os.environ, {"TIKTOKEN_CACHE_DIR": str(self.base / "missing-tiktoken")}), \
                patch("librarian.meter.urlopen", side_effect=AssertionError("no network")):
            with self.assertRaises(Error) as err:
                app.context("harrier", "current_state", 4096, meter="tokens", project="p")
            self.assertEqual(err.exception.code, "UNAVAILABLE")

        # Corrupt vocabulary MUST raise UNAVAILABLE and never substitute bytes.
        bad_dir = self.base / "bad-tiktoken"
        bad_dir.mkdir(parents=True, mode=0o700)
        (bad_dir / meter.EXPECTED).write_bytes(b"corrupted tokenizer data")
        with patch.dict(os.environ, {"TIKTOKEN_CACHE_DIR": str(bad_dir)}):
            with self.assertRaises(Error) as err2:
                meter.meter_for("tokens")
            self.assertEqual(err2.exception.code, "UNAVAILABLE")


class Q02BudgetsDistractorsAndCacheTests(Wave3BaseTest):
    def test_1000_distractors_across_small_medium_large_budgets_and_meters(self):
        files = {
            f"p/distractors/d_{i:04d}.md": (
                f"# Distractor {i}\nharrier filler paragraph {i} with repeated harrier keywords "
                f"and harmless documentation text number {i}."
            )
            for i in range(1000)
        }
        files["p/gov_a.md"] = "# Policy A\nharrier service proposes 3 workers.\n\nDetails for A."
        files["p/gov_b.md"] = "# Policy B\nharrier service proposes 7 workers.\n\nDetails for B."
        files["p/tests/test_core.py"] = "# harrier core test\ndef test_core(): pass\n"
        app = self.open_app(files)

        ga = self.hit(app, "proposes 3", "p/gov_a.md")
        gb = self.hit(app, "proposes 7", "p/gov_b.md")
        ht = self.hit(app, "core test", "p/tests/test_core.py")
        app.review(ga["document_id"], ga["revision_id"], "approved", "approved gov a")
        app.review(gb["document_id"], gb["revision_id"], "approved", "approved gov b")
        app.relate(ga["revision_id"], gb["revision_id"], "contradicts", "worker counts conflict")

        now = datetime.now(timezone.utc).isoformat()
        fail_log = self.base / "fail.log"
        fail_log.write_text("1 failed", encoding="utf-8")
        app.observe(
            ht["document_id"], ht["revision_id"], "pytest", "local", "1 failed",
            report={
                "outcome": "failed", "exit_code": 1, "runner": "pytest", "argv": ["pytest"],
                "started": now, "ended": now, "collected": 1, "executed": 1,
                "passed": 0, "failed": 1, "errors": 0, "skipped": 0,
                "suite": "core-suite", "attested": True,
            },
            log=str(fail_log),
        )
        handoff(app.ws, {
            "project": "p", "task_id": "t-dist", "goal": "harrier service",
            "next": "ship service", "refs": ["p/gov_a.md", "p/gov_b.md"],
            "governed_by": ["p/gov_a.md", "p/gov_b.md"],
        }, "k-dist")

        enc = meter.encoding(meter.vocabulary_path().read_bytes())

        # At 1024 bytes with simultaneous task + risks + disputes + handoff_freshness,
        # mandatory evidence cannot fit -> structured insufficient_budget error (never silently drops blockers!).
        with self.assertRaises(Error) as too_small:
            app.context("resume t-dist harrier", "continuation", 1024, meter="bytes", project="p")
        self.assertEqual(too_small.exception.code, "INVALID")
        self.assertEqual(too_small.exception.details.get("reason"), "insufficient_budget")
        self.assertGreater(too_small.exception.details.get("minimum_required", 0), 1024)

        for meter_name, budgets in (("bytes", (1536, 4096, 16384)), ("tokens", (1024, 4096, 16384))):
            prev_ev_count = 0
            for budget in budgets:
                pkt = app.context("resume t-dist harrier", "continuation", budget, meter=meter_name, project="p")
                raw_json = packed(pkt)
                measured = (len(raw_json.encode("utf-8")) if meter_name == "bytes"
                            else len(enc.encode_ordinary(raw_json)))
                self.assertLessEqual(measured, budget, f"{meter_name} budget={budget} exceeded ({measured})")

                # Required top-level fields & mandatory blockers/conflicts/failures preserved outside shortlist.
                self.assertEqual(pkt["authorization"], "not_evaluated")
                self.assertIn("omissions", pkt)
                self.assertIn("expansion_handle", pkt)
                eh = pkt["expansion_handle"]
                self.assertEqual(eh["packet_id"] if isinstance(eh, dict) else eh, pkt["packet_id"])
                self.assertTrue(pkt.get("risks"), f"missing risks at {meter_name}/{budget}")
                self.assertTrue(pkt.get("disputes"), f"missing disputes at {meter_name}/{budget}")
                self.assertIn("conflicting_claims", pkt["gaps"])
                self.assertIn("failing_test_result", pkt["gaps"])
                self.assertGreaterEqual(len(pkt["evidence"]), prev_ev_count)
                prev_ev_count = len(pkt["evidence"])

                # Every delivered file citation has exact quote_sha256 matching quote.
                for item in pkt["evidence"]:
                    if item["source_type"] == "file":
                        self.assertEqual(digest(item["quote"].encode("utf-8")), item["quote_sha256"])

    def test_insufficient_budget_and_deterministic_span_trimming(self):
        long_text = "harrier " + ("alpha beta gamma delta " * 30)
        app = self.open_app({"p/long.md": long_text})
        handoff(app.ws, {
            "project": "p", "task_id": "t-blk", "goal": "harrier task",
            "next": "run step", "refs": ["p/long.md"],
            "status": "blocked", "blocker": "B" * 600,
        }, "k-blk")

        # Insufficient budget (too small for mandatory blocker + handle + omissions) raises structured INVALID.
        for small_budget in (256, 700):
            with self.assertRaises(Error) as err:
                app.context("resume t-blk", "continuation", small_budget, project="p")
            self.assertEqual(err.exception.code, "INVALID")
            self.assertEqual(err.exception.details.get("reason"), "insufficient_budget")
            self.assertGreater(err.exception.details.get("minimum_required", 0), small_budget)

        # Positive control: at 1280 bytes on a non-blocked long file (~1100B hit + ~524B meta > 1280),
        # verbatim excerpt is trimmed deterministically to fit <= 1280 bytes.
        app2 = self.open_app({"p/long.md": long_text}, name="trim_ws")
        pkt = app2.context("harrier", "current_state", 1280, project="p")
        self.assertLessEqual(len(packed(pkt).encode("utf-8")), 1280)
        file_ev = [e for e in pkt["evidence"] if e["source_type"] == "file"]
        self.assertEqual(len(file_ev), 1)
        self.assertTrue(file_ev[0].get("trimmed"))
        self.assertTrue(long_text.startswith(file_ev[0]["quote"]))
        self.assertEqual(digest(file_ev[0]["quote"].encode("utf-8")), file_ev[0]["quote_sha256"])
        with app2.ws.database() as db:
            self.assertTrue(context.verify_citation(db, app2.ws, file_ev[0])["valid"])

    def test_packet_cache_key_and_rechecks_on_cache_hit(self):
        app = self.open_app({"p/a.md": "harrier cached doc"})
        pkt1 = app.context("harrier", "current_state", 4096, project="p")
        pkt2 = app.context("harrier", "current_state", 4096, project="p")
        self.assertEqual(pkt1["packet_id"], pkt2["packet_id"])

        with app.ws.database() as db:
            sealed = json.loads(db.execute(
                "SELECT body FROM packet_scope WHERE id=?", (pkt1["packet_id"],)
            ).fetchone()["body"])
            for field in ("workspace", "project", "generation", "policy", "policy_epoch",
                          "recipe", "budget", "meter", "parser_version", "renderer_version", "cache_key"):
                self.assertIn(field, sealed)

        # Different budget produces a distinct cache key and packet.
        pkt_big = app.context("harrier", "current_state", 8192, project="p")
        self.assertNotEqual(pkt_big["packet_id"], pkt1["packet_id"])

        # Advancing policy_epoch invalidates cache hit cleanly.
        with app.ws.writer(), app.ws.database() as db, transaction(db, write=True):
            advance_policy_epoch(db, app.ws, "test-epoch-bump")
        pkt3 = app.context("harrier", "current_state", 4096, project="p")
        self.assertNotEqual(pkt3["packet_id"], pkt1["packet_id"])

        # Revoking project_grants denies access even on an existing cache entry.
        with app.ws.writer(), app.ws.database() as db, transaction(db, write=True):
            g = current(db)
            db.execute(
                """INSERT OR IGNORE INTO projects(project_id,canonical_name,kind,status,created_g,updated_g,policy_epoch,metadata)
                   VALUES(?,?,?,?,?,?,?,?)""",
                ("p", "p", "single", "active", g, g, 1, "{}"),
            )
            db.execute(
                """INSERT INTO project_grants(grant_id,project_id,grantee,scope,policy_epoch,
                                              granted_g,revoked_g,reason,actor,created)
                   VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (uid(), "p", "default", "read", 1, g, g, "revoked in test", "tester", utc()),
            )
        with self.assertRaises(Error) as denied:
            app.context("harrier", "current_state", 4096, project="p")
        self.assertEqual(denied.exception.code, "DENIED")


class Q03CitationAndExpansionTests(Wave3BaseTest):
    def test_citation_verification_positive_and_corruption_negative_controls(self):
        app = self.open_app({"p/doc.md": "# Sec 1\nharrier first.\n\n# Sec 2\nharrier second."})
        pkt = app.context("harrier", "reuse", 8192, project="p")
        cit = next(e for e in pkt["evidence"] if e["source_type"] == "file")

        with app.ws.database() as db:
            # Positive control: clean citation verifies.
            ok = context.verify_citation(db, app.ws, cit)
            self.assertEqual(ok["status"], "verified")
            self.assertTrue(ok["valid"])

            # Deliberate corruption of sha256, quote_sha256, quote, and path all fail explicitly.
            for field, bad_val in (
                ("sha256", "0" * 64),
                ("quote_sha256", "f" * 64),
                ("quote", "tampered text"),
                ("path", "p/other.md"),
            ):
                bad = dict(cit, **{field: bad_val})
                res = context.verify_citation(db, app.ws, bad)
                self.assertFalse(res["valid"], field)
                self.assertEqual(res["status"], "changed", field)

        # Source modification on disk -> status="changed".
        self.put("p/doc.md", "# Sec 1\nharrier mutated.\n")
        with app.ws.database() as db:
            mod = context.verify_citation(db, app.ws, cit)
            self.assertFalse(mod["valid"])
            self.assertEqual(mod["status"], "changed")

        # Missing source file -> status="unavailable" / "changed".
        (self.root / "p/doc.md").unlink()
        with app.ws.database() as db:
            miss = context.verify_citation(db, app.ws, cit)
            self.assertFalse(miss["valid"])
            self.assertIn(miss["status"], ("changed", "unavailable"))

    def test_expand_preserves_scope_deduplicates_lineage_and_rejects_corrupt_or_revoked_ancestors(self):
        app = self.open_app({
            "alpha/doc.md": "# A1\nharrier alpha one.\n\n# A2\nharrier alpha two.",
            "beta/secret.md": "# B1\nharrier beta secret.",
        })
        pkt1 = app.context("harrier", "reuse", 8192, project="alpha")
        ev1 = [e for e in pkt1["evidence"] if e["source_type"] == "file"]
        self.assertEqual(len(ev1), 1)

        # Positive control: clean expansion delivers distinct 2nd chunk with zero duplicate lineage.
        # Even if focus mentions "beta", alpha scope MUST NOT escalate to beta!
        pkt2 = app.expand(pkt1["packet_id"], "harrier beta", 8192)
        ev2 = [e for e in pkt2["evidence"] if e["source_type"] == "file"]
        self.assertEqual(len(ev2), 1)
        self.assertNotEqual(ev2[0]["chunk_id"], ev1[0]["chunk_id"])
        self.assertEqual(ev2[0]["path"], "alpha/doc.md")
        self.assertNotIn("beta/secret.md", [e.get("path") for e in pkt2["evidence"]])
        with app.ws.database() as db:
            self.assertTrue(context.verify_citation(db, app.ws, ev2[0])["valid"])

        # Attempting to widen scope explicitly on build(..., parent_id=...) is DENIED.
        with self.assertRaises(Error) as esc:
            context.build(app.ws, "harrier", "reuse", 8192, project="beta", parent_id=pkt1["packet_id"])
        self.assertEqual(esc.exception.code, "DENIED")

        # 3rd expansion exhausts alpha without repeating chunks 1 or 2.
        pkt3 = app.expand(pkt2["packet_id"], "harrier", 8192)
        self.assertEqual(pkt3["evidence"], [])
        self.assertIn("evidence_exhausted", pkt3["gaps"])

        # Deliberate citation corruption inside stored parent packet fails expand explicitly.
        tampered = json.loads(packed(pkt1))
        tampered["evidence"][0]["quote_sha256"] = "0" * 64
        tampered_json = packed(tampered)
        tampered_sha = fingerprint(tampered)
        with app.ws.writer(), app.ws.database() as db, transaction(db, write=True):
            sealed = json.loads(db.execute(
                "SELECT body FROM packet_scope WHERE id=?", (pkt1["packet_id"],)
            ).fetchone()["body"])
            sealed["packet_digest"] = tampered_sha
            db.execute("UPDATE packets SET data=?, sha256=? WHERE id=?",
                       (tampered_json, tampered_sha, pkt1["packet_id"]))
            db.execute("UPDATE packet_scope SET body=?, digest=? WHERE id=?",
                       (packed(sealed), fingerprint(sealed), pkt1["packet_id"]))
        with self.assertRaises(Error) as corrupt_err:
            app.expand(pkt1["packet_id"], "harrier", 8192)
        self.assertEqual(corrupt_err.exception.code, "INTERNAL")

        # Revoked grant on alpha rejects expansion of pkt2.
        with app.ws.writer(), app.ws.database() as db, transaction(db, write=True):
            g = current(db)
            db.execute(
                """INSERT OR IGNORE INTO projects(project_id,canonical_name,kind,status,created_g,updated_g,policy_epoch,metadata)
                   VALUES(?,?,?,?,?,?,?,?)""",
                ("alpha", "alpha", "single", "active", g, g, 1, "{}"),
            )
            db.execute(
                """INSERT INTO project_grants(grant_id,project_id,grantee,scope,policy_epoch,
                                              granted_g,revoked_g,reason,actor,created)
                   VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (uid(), "alpha", "default", "read", 1, g, g, "revoked", "tester", utc()),
            )
        with self.assertRaises(Error) as rev_err:
            app.expand(pkt2["packet_id"], "harrier", 8192)
        self.assertEqual(rev_err.exception.code, "DENIED")


if __name__ == "__main__":
    unittest.main()
