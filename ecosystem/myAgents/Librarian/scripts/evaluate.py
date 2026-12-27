"""Deterministic retrieval evaluation and local scale measurements."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import platform
import random
import re
import resource
import statistics
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT))
from librarian.api import Librarian
from librarian.common import digest, packed
from librarian.config import policy_for
from librarian.context import build
from librarian.records import handoff
from librarian.store import init
from package_release import tree_sha256
from tests.test_catalog import make_pdf
from docx import Document

SEED = 381
PROJECTS = "atlas brim cedar drift ember forge".split()
KINDS = ("reuse", "continuation", "exact", "contradiction", "revision", "missing")
RECIPES = {"continuation": "continuation", "contradiction": "adversarial_review"}
FORMATS = ("md", "txt", "py", "json", "rs", "js", "ts", "go", "csv", "yml", "rb")


def write(root, name, quote):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(quote + "\n", encoding="utf-8")


def cases():
    result = []
    randomizer = random.Random(SEED)
    for number in range(60):
        project = PROJECTS[number // 10]
        kind = KINDS[number % 6]
        term = f"{project}topic{number}"
        count = randomizer.randrange(2, 30)
        spec = f"specs/{project}/{term}.md"
        draft = f"drafts/{project}/{term}.md"
        if kind == "contradiction":
            sources = {spec: f"{term} proposes {count} retries.",
                       draft: f"{term} proposes {count + 2} retries."}
        elif kind == "missing":
            sources = {}
        else:
            sources = {spec: f"{term} configures {count} retries."}
        expected = dict(sources)
        action = None
        if kind == "continuation":
            action = f"Run the {term} replay"
            expected = {"handoff:next": action}
        question = (f"Resume {term}" if kind == "continuation" else
                    f"{term} retries" if kind != "missing" else f"nonexistent{term}")
        result.append({"id": number, "project": project, "split": "tuning" if number < 20 else "held_out",
                       "term": term, "kind": kind, "query": question, "sources": sources,
                       "target_spans": expected, "next": action,
                       "expected_gap": "no_matching_evidence" if kind == "missing" else
                                       "conflicting_claims" if kind == "contradiction" else None,
                       "recipe": RECIPES.get(kind, "reuse"),
                       "scope": "workspace", "forbidden": [f"{term} configures 81 retries."]
                       if kind == "revision" else []})
    return result


def score(case, evidence, gaps, catalog, librarian=None, generation=None):
    actual = {}
    invalid = 0
    for item in evidence:
        path = item.get("path") or ("handoff:" + item.get("field", ""))
        quote = item["quote"]
        actual.setdefault(path, set()).add(quote)
        if path in catalog:
            source = catalog[path]
            if quote not in source or ("sha256" in item and
                                       item["sha256"] != digest((source + "\n").encode())):
                invalid += 1
            if librarian and item.get("chunk_id"):
                cited = librarian.get(item["document_id"], item["revision_id"], item["chunk_id"], generation)
                if any(cited[key] != item[key] for key in ("path", "quote", "locator", "sha256")):
                    invalid += 1
        elif path.startswith("handoff:"):
            if quote not in {f"Run the {label} replay" for label in case["known_handoffs"]} and path == "handoff:next":
                invalid += 1
        else:
            invalid += 1
    expected = case["target_spans"]
    missing = [path for path, quote in expected.items() if quote not in actual.get(path, ())]
    incorrect = sum(quote in case["forbidden"] for quotes in actual.values() for quote in quotes)
    gap = case["expected_gap"]
    predicted = "conflicting_claims" in gaps
    conflict = gap == "conflicting_claims"
    wrong_projects = sum(item.get("source_type") == "file" and
                         item["path"].split("/")[1] != case["project"] for item in evidence
                         if "/" in item.get("path", ""))
    return {"conflict_tp": int(predicted and conflict), "conflict_fp": int(predicted and not conflict),
            "conflict_fn": int(not predicted and conflict), "conflict_tn": int(not predicted and not conflict),
            "wrong_project_files": wrong_projects, "evidence_bytes": len(packed(evidence).encode()),
            "evidence_items": len(evidence), "required": len(expected), "recovered": len(expected) - len(missing),
            "missing": missing, "invalid_citations": invalid, "incorrect_claims": incorrect,
            "expected_gap": gap, "gap_reported": gap is None or gap in gaps,
            "unresolved_conflict": predicted,
            "abstained": not evidence}


def smoke(base):
    root = base / "source"
    root.mkdir()
    labels = cases()
    frozen_digest = digest(packed(labels).encode())
    catalog = {}
    for case in labels:
        for path, quote in case["sources"].items():
            initial = case["forbidden"][0] if case["forbidden"] else quote
            write(root, path, initial)
            catalog[path] = quote
    init(root, "eval", policy_for())
    librarian = Librarian("eval")
    librarian.scan(True)
    for case in labels:
        if case["forbidden"]:
            for path, quote in case["sources"].items():
                write(root, path, quote)
    librarian.scan(True, True)
    for case in labels:
        if case["next"]:
            handoff(librarian.ws, {"project": case["project"], "goal": case["term"],
                                  "next": case["next"], "refs": list(case["sources"])}, case["term"])
    outcomes = []
    handoff_terms = [label["term"] for label in labels if label["next"]]
    for case in labels:
        case = dict(case, known_handoffs=handoff_terms)
        results = {}
        for strategy in ("plain", "fts5", "recipe"):
            start = perf_counter()
            if strategy == "plain":
                # Literal task terms against filenames and first text line. No catalog ranking.
                terms = re.findall(r"\w+", case["query"].casefold())
                evidence = [{"path": path, "quote": quote}
                            for path, quote in sorted(catalog.items())
                            if any(term in Path(path).name.casefold() or term in quote.casefold()
                                   for term in terms)][:20]
                gaps = []
            elif strategy == "fts5":
                result = librarian.search(case["query"])
                evidence, gaps = result["hits"], result["gaps"]
            else:
                result = librarian.context(case["query"], case["recipe"], 8192)
                evidence, gaps = result["evidence"], result["gaps"]
                assert len(packed(result).encode()) <= 8192
            elapsed = round((perf_counter() - start) * 1000, 3)
            while len(packed(evidence).encode()) > 8192:
                evidence.pop()
            results[strategy] = dict(score(case, evidence, gaps, catalog,
                librarian=librarian if strategy != "plain" else None,
                generation=result["generation"] if strategy != "plain" else None), elapsed_ms=elapsed)
        outcomes.append({"id": case["id"], "split": case["split"], "kind": case["kind"], "results": results})
    summary = {}
    for split in ("tuning", "held_out"):
        summary[split] = {}
        for strategy in ("plain", "fts5", "recipe"):
            values = [entry["results"][strategy] for entry in outcomes if entry["split"] == split]
            summary[split][strategy] = {
                key: sum(row[key] for row in values) for key in
                ("required", "recovered", "invalid_citations", "incorrect_claims", "abstained", "unresolved_conflict",
                 "conflict_tp", "conflict_fp", "conflict_fn", "conflict_tn", "wrong_project_files",
                 "evidence_bytes", "evidence_items")
            }
            totals = summary[split][strategy]
            tp, fp, fn = (totals[key] for key in ("conflict_tp", "conflict_fp", "conflict_fn"))
            totals["conflict_precision"] = tp / (tp + fp) if tp + fp else None
            totals["conflict_recall"] = tp / (tp + fn) if tp + fn else None
            totals["bytes_per_recovered_span"] = totals["evidence_bytes"] / totals["recovered"] if totals["recovered"] else None
            summary[split][strategy]["expected_gaps_detected"] = sum(
                row["expected_gap"] is not None and row["gap_reported"] for row in values)
            summary[split][strategy]["elapsed_p50_ms"] = median([row["elapsed_ms"] for row in values])
    return {"seed": SEED, "frozen_labels_sha256": frozen_digest, "questions": len(labels),
            "scope": "retrieval only", "summary": summary, "cases": outcomes,
            "labels": labels}


def median(values):
    return round(statistics.median(values), 3)


def p95(values):
    return round(statistics.quantiles(values, n=100, method="inclusive")[94], 3)


def scale(base, sizes):
    measurements = []
    for count in sizes:
        root = base / f"source-{count}"
        root.mkdir()
        workspace = f"size-{count}"
        totals = Counter()
        bytes_written = 0
        for index in range(count):
            suffix = FORMATS[index % len(FORMATS)]
            value = f"asset{index:06} synthetic reference replay shard{index % 20} unique result.\n"
            if index >= 4 and index % 997 == 0:
                value += "\n".join(["\n# Project notes\n" + "Example procedures and decisions. " * 35] * 12)
            if index < 2:
                suffix = "pdf"
                path = root / f"group-{index % 100}" / f"{index:06}.{suffix}"
                path.parent.mkdir(parents=True, exist_ok=True)
                make_pdf(path, terms=(f"asset{index:06}", "mixed sample"))
            elif index < 4:
                suffix = "docx"
                path = root / f"group-{index % 100}" / f"{index:06}.{suffix}"
                path.parent.mkdir(parents=True, exist_ok=True)
                document = Document()
                document.add_paragraph(value.rstrip())
                document.save(path)
            else:
                write(root, f"group-{index % 100}/{index:06}.{suffix}", value.rstrip())
                path = root / f"group-{index % 100}" / f"{index:06}.{suffix}"
            totals[suffix] += 1
            bytes_written += path.stat().st_size
        init(root, workspace, policy_for(trusted_office=True))
        librarian = Librarian(workspace)
        start = perf_counter()
        indexed = librarian.scan(True)
        elapsed = perf_counter() - start
        assert indexed["counts"]["indexed"] == count
        cold_start = perf_counter()
        cold = subprocess.run([sys.executable, "-m", "librarian", "search", "asset000000",
                               "--workspace", workspace, "--json"], cwd=KIT, capture_output=True,
                              timeout=60, check=True)
        cold_ms = (perf_counter() - cold_start) * 1000
        assert json.loads(cold.stdout)["data"]["hits"]
        for index in range(5):
            librarian.search(f"asset{index:06}")
            librarian.context(f"asset{index:06}", "reuse", 8192)
        query_random = random.Random(SEED)
        search_ms, packet_ms = [], []
        for index in query_random.sample(range(count), 100):
            target = f"asset{index:06}"
            start = perf_counter()
            hit = librarian.search(target)
            search_ms.append((perf_counter() - start) * 1000)
            assert hit["hits"] and hit["hits"][0]["quote"].startswith(target)
            start = perf_counter()
            packet = librarian.context(target, "reuse", 8192)
            packet_ms.append((perf_counter() - start) * 1000)
            assert packet["evidence"] and len(packed(packet).encode()) <= 8192
        # Common-term samples expose the cost of broad FTS result sets.
        common_ms = []
        for _ in range(5):
            start = perf_counter()
            assert librarian.search("synthetic replay", 20)["hits"]
            common_ms.append((perf_counter() - start) * 1000)
        churn = None
        if count in (1000, 100000):
            first = librarian.search("asset000004", 1)["hits"][0]
            def storage():
                with librarian.ws.database() as db:
                    physical = db.execute("SELECT count(*) FROM members").fetchone()[0]
                    pages = db.execute("PRAGMA page_count").fetchone()[0]
                    page_bytes = db.execute("PRAGMA page_size").fetchone()[0]
                    wal = Path(str(librarian.ws.catalog) + "-wal")
                    return {"physical_rows": physical, "database_pages_bytes": pages * page_bytes,
                            "wal_bytes": wal.stat().st_size if wal.exists() else 0}
            def backup_size(label):
                destination = base / f"{workspace}-{label}"
                librarian.backup(destination)
                return sum(path.stat().st_size for path in destination.rglob("*") if path.is_file())
            baseline = storage()
            baseline["backup_bytes"] = backup_size("before")
            start = perf_counter()
            events = 100 if count == 100000 else 20
            for event in range(events):
                handoff(librarian.ws, {"project": "benchmark", "goal": "track results",
                                      "next": f"Continue item {event}", "refs": [first["path"]]}, str(event))
            librarian.review(first["document_id"], first["revision_id"], "approved", "Scale fixture")
            after = storage()
            after["backup_bytes"] = backup_size("after")
            assert baseline["physical_rows"] == after["physical_rows"] == count
            churn = {"handoffs": events, "reviews": 1, "before": baseline, "after": after,
                     "elapsed_seconds": round(perf_counter() - start, 3)}
        measurements.append({"files": count, "input_bytes": bytes_written, "metadata_churn": churn,
                             "long_documents": (count - 1) // 997, "format_mix": dict(totals),
                             "parser_mix": {"strict_utf8": count - 4, "pdf": 2, "docx": 2}, "scan_seconds": round(elapsed, 3),
                             "search_p95_ms": p95(search_ms), "context_p95_ms": p95(packet_ms),
                             "broad_search_median_ms": median(common_ms),
                             "cold_cli_ms": round(cold_ms, 3), "timed_queries": 100,
                             "peak_process_rss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss *
                             (1 if platform.system() == "Darwin" else 1024),
                             "state_bytes": sum(f.stat().st_size for f in librarian.ws.directory.rglob("*")
                                                if f.is_file())})
        print(json.dumps(measurements[-1]), flush=True)
    return measurements


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=["smoke", "scale"], required=True)
    parser.add_argument("--sizes", nargs="+", type=int, default=[100, 1000, 10000, 100000])
    parser.add_argument("--output", type=Path, default=KIT / "reports/evaluation.json")
    opts = parser.parse_args()
    hardware = platform.processor() or platform.machine()
    if platform.system() == "Darwin":
        hardware = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip()
    with TemporaryDirectory(prefix="librarian-evaluation-") as temp:
        base = Path(temp).resolve()
        os.environ["LIBRARIAN_HOME"] = str(base / "state")
        report = json.loads(opts.output.read_text()) if opts.output.is_file() else {}
        report.update({"platform": platform.platform(), "processor": hardware, "python": platform.python_version()})
        result = smoke(base) if opts.suite == "smoke" else scale(base, opts.sizes)
        report[opts.suite] = result
        report[opts.suite + "_source_sha256"] = tree_sha256()
        opts.output.parent.mkdir(parents=True, exist_ok=True)
        opts.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        if opts.suite == "smoke":
            print(json.dumps(result["summary"], indent=2))


if __name__ == "__main__":
    main()
