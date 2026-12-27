"""Synthetic-only approval and crash injection harness."""
from pathlib import Path
import os
import sys
import time

from librarian.moves import Approval, ExclusiveRename, execute
from librarian.store import Workspace


def authorize(report):
    return Approval(operator="disposable-fixture", binding=report["binding"],
                    workspace=report["workspace"], policy_hash=report["policy_hash"],
                    plan_hash=report["plan_hash"], generation=report["generation"], count=report["count"],
                    expiry=min(time.time() + 300, report["expiry"]) if report["direction"] == "apply"
                    else time.time() + 300, direction=report["direction"])


if __name__ == "__main__":
    identifier, library, direction, boundary = sys.argv[1:]
    # Disposable harness for the dormant engine: the release-level filing gate is tested elsewhere.
    import librarian.moves as _moves
    _moves.assert_filing_disabled = lambda ws: None

    def inject(point, sequence):
        if point == boundary and (point == "before-catalog-publication" or sequence == 1):
            os._exit(91)

    execute(Workspace("demo"), identifier, ExclusiveRename(Path(library)), authorize, direction, inject)
