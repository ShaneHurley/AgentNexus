"""Shared harness for the Round 5 reviewer gates. Each case gets its own disposable root and state."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

Error = None
KIT = None


def load():
    """Put the candidate named on the command line first on sys.path."""
    global Error, KIT
    if KIT is None:
        parser = argparse.ArgumentParser()
        parser.add_argument("candidate", type=Path)
        parser.add_argument("--output", type=Path)
        parser.add_argument("--only", nargs="*")
        args = parser.parse_args()
        KIT = args.candidate.resolve()
        load.args = args
        sys.path.insert(0, str(KIT))
        import librarian
        assert Path(librarian.__file__).resolve().is_relative_to(KIT), librarian.__file__
        from librarian.common import Error as error_class
        Error = error_class
        # run_cases and the gate modules import this name after load()
        sys.modules[__name__].Error = error_class


def file_paths(packet):
    return [e["path"] for e in packet["evidence"] if e["source_type"] == "file"]


class Box:
    def __init__(self, base):
        self.base = base
        self.root = base / "root"
        self.root.mkdir()
        os.environ["LIBRARIAN_HOME"] = str(base / "state")

    def put(self, path, text):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
        return file

    def open(self, **policy):
        from librarian.api import Librarian
        from librarian.config import policy_for
        from librarian.store import init
        init(self.root, "demo", policy_for(**policy))
        app = Librarian("demo")
        app.scan(True)
        return app

    def run_kit(self, kit, body):
        """Run code against another extracted kit, sharing this box's root and state."""
        prelude = (f"import sys\nfrom pathlib import Path\nsys.path.insert(0, {str(kit)!r})\n"
                   f"ROOT = Path({str(self.root)!r})\nBASE = Path({str(self.base)!r})\n")
        done = subprocess.run([sys.executable, "-IB", "-c", prelude + body],
                              capture_output=True, text=True, timeout=120)
        if done.returncode:
            raise RuntimeError(done.stderr[-800:])
        return done.stdout

    def cli(self, *args):
        code = (f"import sys; sys.path.insert(0, {str(KIT)!r}); "
                "from librarian.cli import main; sys.argv[0]='librarian'; raise SystemExit(main())")
        return subprocess.run([sys.executable, "-IB", "-c", code, *args],
                              capture_output=True, text=True, timeout=120)


def run_cases(cases):
    args = load.args
    results = []
    saved = os.environ.get("LIBRARIAN_HOME")
    for identifier, name, check in cases:
        if args.only and identifier not in args.only:
            continue
        with tempfile.TemporaryDirectory(prefix="nexus-r5-") as temp:
            try:
                ok, evidence = check(Box(Path(temp).resolve()))
                status = "PASS" if ok else "FAIL"
            except Exception as error:
                status = "ERROR"
                evidence = {"type": type(error).__name__, "code": getattr(error, "code", None),
                            "message": str(error)[-600:]}
        results.append({"id": identifier, "name": name, "status": status, "evidence": evidence})
        print(identifier, status, name)
        if status != "PASS":
            print("    ", json.dumps(evidence, default=str)[:600])
    if saved is None:
        os.environ.pop("LIBRARIAN_HOME", None)
    else:
        os.environ["LIBRARIAN_HOME"] = saved
    counts = {s: sum(r["status"] == s for r in results) for s in ("PASS", "FAIL", "ERROR")}
    if args.output:
        args.output.write_text(json.dumps({"candidate": str(KIT), "counts": counts, "results": results},
                                          indent=2, default=str) + "\n")
    print(counts)
    raise SystemExit(0 if counts["FAIL"] == counts["ERROR"] == 0 else 1)
