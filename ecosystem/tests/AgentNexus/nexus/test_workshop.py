"""Run with no Docker socket, login or paid provider."""
from datetime import datetime, timezone
from pathlib import Path
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3] / "AgentNexus"
sys.path.insert(0, str(ROOT / "core"))
sys.path.insert(1, str(ROOT.parent / "workshop"))
import nexus
import nexus_lookup
import workshop
import service


class Workshop(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        db = patch.object(service, "DB", self.root/"jobs.sqlite")
        db.start()
        self.addCleanup(db.stop)
        service.setup()
        self.db = service.connect()
        self.addCleanup(self.db.close)

    def test_calendar_day_restart_and_timezone(self):
        row = dict(name="health", at="09:00", zone="America/New_York", job=dict(agent="doctor"))
        service.schedule(self.db, row)
        for hour in [12,13,14,15,16]:
            service.tick(self.db, datetime(2026,1,3,hour,tzinfo=timezone.utc))
            self.assertEqual(self.db.execute("SELECT count(*) FROM jobs").fetchone()[0], int(hour >= 14))
        job = service.claim(self.db, "local")
        self.assertEqual(service.claim(self.db, "local"), {})
        service.setup()
        self.assertEqual(service.route(self.db, "GET", "/jobs/"+job["id"], {})["state"], "interrupted")
        service.tick(self.db, datetime(2026,1,4,15,tzinfo=timezone.utc))
        self.assertTrue(service.claim(self.db, "local"))

    def test_bad_job_and_schedule_refused(self):
        for job in ({"agent":"sh"}, {"agent":"doctor","cmd":"echo hi"},
                    {"agent":"researcher","query":"Q","skill":"../../other"}, {"agent":"ai"}):
            with self.assertRaises(ValueError):
                service.enqueue(self.db, job)
        with self.assertRaises(ValueError):
            service.schedule(self.db, dict(name="x", at="24:02", zone="UTC",job={"agent":"doctor"}))

    def test_stale_host_job_and_claim_ownership(self):
        spec = dict(agent="researcher", query="pricing")
        service.enqueue(self.db, spec)
        self.db.execute("UPDATE jobs SET created=0")
        self.assertFalse(service.claim(self.db,"host"))
        service.enqueue(self.db, spec)
        self.assertFalse(service.claim(self.db,"local"))
        item = service.claim(self.db, "host")
        with self.assertRaises(ValueError):
            service.finish(self.db, item["id"], "wrong", "host", True, {})
        service.finish(self.db, item["id"], item["lease"], "host", True, {"ok":1})
        with self.assertRaises(ValueError):
            service.finish(self.db, item["id"], item["lease"], "host", True, {})

    def test_one_host_call_and_skill(self):
        with patch.object(service, "SOURCE", self.root):
            folder = self.root / "skills/claim-auditor"
            folder.mkdir(parents=True)
            (folder/"SKILL.md").touch()
            service.enqueue(self.db, dict(agent="researcher", query="show files", skill="claim-auditor"))
            service.enqueue(self.db, dict(agent="researcher", query="later"))
        def local(path, data):
            return service.route(self.db, "POST", path, data)
        with patch.object(workshop, "request", local), patch.object(nexus.Callers, "ask", return_value=("OK","sonnet")) as mock:
            workshop.worker("sonnet", 1, False)
            mock.assert_called_once()
            self.assertEqual(mock.call_args.args[0], ["sonnet"])
            self.assertIn("SHARED SKILL", mock.call_args.args[1])
        self.assertEqual([x["state"] for x in service.route(self.db, "GET", "/jobs", {})], ["queued","done"])

    def test_helper_only_and_no_duplicate_context(self):
        q = "test\nQUESTION\nWhere?"
        node = "build/look-1"
        with patch.dict(os.environ, {"NEXUS_LIBRARIAN_CMD":"/test", "NEXUS_NO_LIBRARIAN":"0"}), patch("nexus_lookup.subprocess.run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = json.dumps([{"source":"docs:1-2","excerpt":"answer"}]).encode()
            self.assertEqual(nexus_lookup.augment(q,self.root,"build"),q)
            result = nexus_lookup.augment(q,self.root,node)
            self.assertIn("docs:1-2",result)
            self.assertEqual(result,nexus_lookup.augment(result,self.root,node))
            self.assertEqual(run.call_count,1)
            run.side_effect = FileNotFoundError()
            self.assertEqual(nexus_lookup.augment(q,self.root,node),q)
            os.environ["NEXUS_NO_LIBRARIAN"] = "1"
            self.assertEqual(nexus_lookup.augment(q,self.root,node),q)
            self.assertEqual(run.call_count,2)

    def test_mixed_lookup_is_answer(self):
        c = nexus.Callers(nexus.BOOK/"models.toml",self.root,nexus.LIMITS,None,None)
        ans = ("Actual findings\nLOOK UP: quoted example", "sonnet")
        with patch.object(c,"ask",return_value=ans) as mock:
            self.assertEqual(c.think(["sonnet"],"go",self.root,"review"), ans)
            mock.assert_called_once()
