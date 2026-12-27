"""Wave 4 @organize tests: A03 (dependency/collision/symlink/dynamic-import blocks, active-edge enforcement, physical filing off, clone simulation)."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest

import librarian
from librarian import moves, plans, store
from librarian.api import Librarian
from librarian.common import Error, digest
from librarian.config import policy_for


class OrganizeWave4Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir="/private/tmp", prefix="nl-w4-org-"))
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
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def test_librarian_resolves_inside_candidate(self):
        cand = Path(__file__).resolve().parents[1] / "librarian"
        self.assertTrue(Path(librarian.__file__).resolve().is_relative_to(cand), librarian.__file__)

    def test_a03_physical_filing_disabled_and_blocking_cases(self):
        self.put("docs/inbox/untitled.md", "# Py Ref Target\nhello\n")
        self.put("src/app.py", 'import importlib\nfrom pathlib import Path\np = Path("docs/inbox/untitled.md")\nmod = importlib.import_module("pkg.sub")\n')
        self.put("docs/inbox/new.md", "# URL Escaped Target\nhello\n")
        self.put("docs/guide.md", "[go](inbox/new.md%20#sec)\n[ext](../../outside.md)\n")
        self.put("docs/inbox/my doc.md", "# My Doc\n")
        self.put("docs/inbox/new_url.md", "# Url Target\n")
        self.put("docs/url_holder.md", "[open](inbox/my%20doc.md)\n")
        self.put("docs/inbox/from/report.md", "# Report\n[chart](chart.png)\n")
        self.put("docs/inbox/from/chart.png", "pngbytes")
        self.put("docs/inbox/dupA.md", "# Dup\n")
        self.put("docs/inbox/dupB.md", "# Dup\n")
        self.put("docs/inbox/safe/untitled.md", "# Clean Safe Note\nno links here\n")
        (self.root / "docs/inbox/link.md").symlink_to("safe/untitled.md")

        store.init(self.root, "orgws", policy_for(filing_rules={"from": "docs/inbox/to"}))
        app = Librarian("orgws")
        app.scan(True)

        # Physical filing disabled across all actions.
        for action in ("approve", "apply", "rollback", "recover"):
            with self.assertRaises(Error) as ctx:
                moves.physical_action(app.ws, action)
            self.assertEqual(ctx.exception.code, "DENIED")

        plan = app.organize("docs/inbox")
        self.assertFalse(plan["execution_enabled"])
        blocked_map = {item["path"]: item["reason"] for item in plan["blocked"]}
        self.assertEqual(blocked_map["docs/inbox/untitled.md"], "known-reference-or-ambiguous-name")
        self.assertEqual(blocked_map["docs/inbox/from/report.md"], "outbound-relative-asset")
        self.assertEqual(blocked_map["docs/inbox/link.md"], "symlink-blocked")
        self.assertTrue(any(d["kind"] == "dynamic_import" for d in plan["dynamic_references"]))
        self.assertTrue(any(u["reason"] == "escapes-workspace" for u in plan["unknown_external_references"]))
        self.assertTrue(any(len(paths) == 2 for paths in plan["duplicate_groups"].values()))

        # Safe target has virtual_location, confidence, and inverse.
        safe_moves = [m for m in plan["moves"] if m["src"] == "docs/inbox/safe/untitled.md"]
        self.assertEqual(len(safe_moves), 1)
        self.assertEqual(safe_moves[0]["dst"], "docs/inbox/safe/clean-safe-note.md")
        self.assertEqual(safe_moves[0]["virtual_location"], "docs/inbox/safe/clean-safe-note.md")
        self.assertEqual(safe_moves[0]["inverse"]["dst"], "docs/inbox/safe/untitled.md")

    def test_a03_active_edge_revocation_and_clone_simulation_round_trip(self):
        self.put("docs/inbox/rel/untitled.md", "# Clean Relocated Note\ncontent\n")
        (self.root / "docs/inbox/dest").mkdir(parents=True)
        self.put("docs/inbox/referrer.md", "referrer body\n")
        store.init(self.root, "simws", policy_for(filing_rules={"rel": "docs/inbox/dest"}))
        app = Librarian("simws")
        app.scan(True)
        h_ref = app.search("referrer")["hits"][0]
        h_tgt = app.search("Clean Relocated")["hits"][0]
        edge = app.relate(h_ref["revision_id"], h_tgt["revision_id"], "references", "active ref")

        # Active reference edge blocks relocation.
        plan_blocked = app.organize("docs/inbox")
        self.assertEqual(plan_blocked["moves"], [])
        self.assertTrue(any(b["path"] == "docs/inbox/rel/untitled.md" for b in plan_blocked["blocked"]))

        # Revoking the link unblocks safe relocation in preview + clone simulation!
        app.revoke_link(edge["relationship_id"], "removed reference")
        before_digest = digest((self.root / "docs/inbox/rel/untitled.md").read_bytes())
        sim = moves.simulate_relocation_on_clone(app.ws, "docs/inbox")
        self.assertTrue(sim["simulated_on_clone"])
        self.assertTrue(sim["originals_untouched"])
        self.assertFalse(sim["execution_enabled"])
        self.assertEqual(sim["applied_count"], 1)
        self.assertEqual(sim["broken_links"], [])
        self.assertTrue(sim["inverse_verified"])
        # Original file untouched.
        self.assertTrue((self.root / "docs/inbox/rel/untitled.md").is_file())
        self.assertEqual(digest((self.root / "docs/inbox/rel/untitled.md").read_bytes()), before_digest)


if __name__ == "__main__":
    unittest.main()
