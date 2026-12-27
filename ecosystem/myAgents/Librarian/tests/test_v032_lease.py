"""0.3.2 C: a publication that outlasts the lease still completes, since it holds the write lock."""
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest
from unittest import mock

from librarian import jobs, store
from librarian.api import Librarian
from librarian.config import policy_for


class V032Lease(unittest.TestCase):
    def test_slow_publication_is_not_discarded(self):
        tmp = Path(tempfile.mkdtemp(prefix="nl-v032-lease-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, True)
        root = tmp / "src"
        root.mkdir(mode=0o700)
        (root / "a.md").write_text("# A\nwords\n")
        with mock.patch.dict(os.environ, {"LIBRARIAN_HOME": str(tmp / "home")}):
            store.init(root, "w", policy_for())
            real = jobs.finish

            def slow(db, job, data):
                with mock.patch.object(jobs.time, "time", return_value=time.time() + jobs.LEASE + 60):
                    real(db, job, data)

            with mock.patch.object(jobs, "finish", slow):
                Librarian("w").scan(True)
            self.assertTrue(Librarian("w").search("words")["hits"])


if __name__ == "__main__":
    unittest.main()
