"""Materialize and grade trusted toy applications using the Python standard library."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from cases import CASES, additional_scenarios

DEFAULT_SEED = 1207

ENTRY = '''
if __name__ == "__main__":
    import json
    import sys
    print(json.dumps(run(json.load(sys.stdin)), allow_nan=False))
'''


def materialize(case, dest, variant="baseline"):
    dest.mkdir(parents=True, exist_ok=True)
    if any(dest.iterdir()):
        raise ValueError("choose an empty destination directory")
    if case.source.count(case.before) != 1:
        raise ValueError(f"{case.slug}: fixture replacement is ambiguous")
    source = case.source
    if variant != "baseline":
        replacement = case.after if variant == "reference" else case.near_miss
        source = source.replace(case.before, replacement)
    (dest / "app.py").write_text(source.rstrip() + "\n" + ENTRY, encoding="utf-8")
    (dest / "TASK.md").write_text(case.brief + "\n\nRun app.py with one JSON value on stdin. Return one JSON value on stdout.\n", encoding="utf-8")


def grade(case, dest, seed=DEFAULT_SEED):
    app = (dest / "app.py").resolve(strict=True)
    failures = []
    total = 0
    for scenario, sequence in enumerate(case.scenarios + additional_scenarios(case.slug, seed), 1):
        with tempfile.TemporaryDirectory() as state:
            for step, (payload, expected) in enumerate(sequence, 1):
                total += 1
                try:
                    proc = subprocess.run(
                        [sys.executable, "-I", "-B", str(app)], cwd=state,
                        input=json.dumps(payload), capture_output=True, text=True,
                        timeout=5, env={"PYTHONIOENCODING": "utf-8"},
                    )
                    if proc.returncode:
                        raise ValueError(f"child exit {proc.returncode}")
                    actual = json.loads(proc.stdout)
                    # JSON booleans compare equal to integers in Python.
                    if type(expected) in (int, float):
                        matches = type(actual) in (int, float) and actual == expected
                    else:
                        matches = json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True)
                    if not matches:
                        raise ValueError("behavior mismatch")
                except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                    failures.append(f"scenario {scenario} step {step}: {error}")
    return total, failures


def self_check(seed):
    all_ok = True
    for case in CASES:
        results = {}
        for variant in ("baseline", "near_miss", "reference"):
            with tempfile.TemporaryDirectory() as temp:
                dest = Path(temp)
                materialize(case, dest, variant)
                total, failures = grade(case, dest, seed)
                results[variant] = total - len(failures)
        ok = results["reference"] == total and max(results["baseline"], results["near_miss"]) < total
        all_ok &= ok
        print(f"{case.slug:20} observations={total} passes={results} calibration={'pass' if ok else 'fail'}")
    return 0 if all_ok else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    calibration = sub.add_parser("self-check")
    calibration.add_argument("--seed", type=int, default=DEFAULT_SEED)
    for command in ("prepare", "grade"):
        action = sub.add_parser(command)
        action.add_argument("case", choices=[c.slug for c in CASES])
        action.add_argument("directory", type=Path)
        if command == "grade":
            action.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args()
    if args.command == "list":
        for case in CASES:
            print(f"{case.slug}: {case.brief}")
        return 0
    if args.command == "self-check":
        return self_check(args.seed)
    case = next(c for c in CASES if c.slug == args.case)
    if args.command == "prepare":
        materialize(case, args.directory)
        return 0
    total, failures = grade(case, args.directory, args.seed)
    print(f"{total - len(failures)}/{total} observations passed")
    for failure in failures:
        print(failure)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
