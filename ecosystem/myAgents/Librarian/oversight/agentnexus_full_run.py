"""Complete 10-stage read-only audit and verification run against AgentNexus."""
from __future__ import annotations
import argparse
import html
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree

LIB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LIB_ROOT))

def digest(data):
    return sha256(data).hexdigest()


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "--no-optional-locks", "-C", str(repo), *args],
        text=True,
    )


def _cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(LIB_ROOT / "agents"), *args],
        cwd=LIB_ROOT,
        capture_output=True,
        text=True,
    )


def _cli_json(*args: str):
    proc = _cli(*args)
    if proc.returncode != 0:
        raise RuntimeError(f"CLI failed ({proc.returncode}): {' '.join(args)}\n{proc.stderr[-1200:]}")
    return json.loads(proc.stdout)


def _sample_spans(db: Catalog, total: int = 250) -> list[dict]:
    prefixes = [
        "core/%", "orchestrations/%", "agents/ide/%", "agents/shared/%",
        "agents/coding/%", "agents/research/%", "gui/%",
    ]
    picked = []
    seen = set()
    per_prefix = max(1, total // (len(prefixes) + 1))
    for pat in prefixes:
        rows = db.db.execute(
            """SELECT path, sha AS sha256, title, symbol, start, end, body
               FROM spans WHERE path LIKE ? ORDER BY path, start LIMIT ?""",
            (pat, per_prefix),
        ).fetchall()
        for r in rows:
            key = (r["path"], r["start"], r["end"])
            if key not in seen:
                seen.add(key)
                picked.append(dict(r))
    if len(picked) < total:
        extra = db.db.execute(
            """SELECT path, sha AS sha256, title, symbol, start, end, body
               FROM spans WHERE path NOT LIKE '%/%' OR path LIKE 'docs/%'
               ORDER BY path, start LIMIT ?""",
            (total - len(picked) + 40,),
        ).fetchall()
        for r in extra:
            if len(picked) >= total:
                break
            key = (r["path"], r["start"], r["end"])
            if key not in seen:
                seen.add(key)
                picked.append(dict(r))
    return picked[:total]


def _render_dashboard(out_dir: Path, report: dict) -> None:
    esc = html.escape
    stage_rows = []
    for st in report["stages"]:
        badge = "PASS" if st["passed"] else "FAIL"
        color = "#086256" if st["passed"] else "#a61c1c"
        stage_rows.append(
            f"<tr><td>{esc(st['name'])}</td>"
            f"<td style='color:{color};font-weight:600'>{badge}</td>"
            f"<td>{esc(st['summary'])}</td></tr>"
        )
    matrix_rows = []
    for row in report["benchmark"]:
        sel = row["selection"]
        matrix_rows.append(
            f"<tr><td>{esc(sel['rank'])} + {esc(sel['compress'])}</td>"
            f"<td>{row['top1']}/{row['cases']}</td>"
            f"<td>{row['top5']}/{row['cases']}</td>"
            f"<td>{row['omissions']}</td>"
            f"<td>{row['answer_tokens']:,}</td>"
            f"<td>{row['original_tokens']:,}</td>"
            f"<td>{row['total_ms']} ms</td></tr>"
        )
    guide_links = []
    for g in report["guides"]:
        link = f"guides/{esc(g['folder_name'])}/index.html"
        label = esc(f"{g['symbol']} ({g['source']})")
        mode = esc(g["writer"])
        guide_links.append(f"<li><a href='{link}'>{label}</a> — {mode} · myVoice {esc(g['myVoice'])}</li>")
    excl_rows = "".join(
        f"<tr><td>{esc(reason)}</td><td>{count}</td></tr>"
        for reason, count in report["inventory"]["exclusion_groups"]
    )
    doc = (
        "<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<meta http-equiv='Content-Security-Policy' content=\"default-src 'none'; style-src 'unsafe-inline'\">"
        "<title>AgentNexus Full Audit Report</title><style>"
        "body{font:16px/1.55 system-ui;color:#183741;background:#fffefa;margin:3% auto;max-width:1120px;padding:0 20px}"
        "h1,h2{font-family:Georgia,serif;font-weight:400}h1{font-size:38px;margin:0 0 8px}"
        ".meta{font:600 12px/1.5 ui-monospace,monospace;letter-spacing:.06em;text-transform:uppercase;color:#086256;border-bottom:1px solid #aac1bb;padding-bottom:12px;margin-bottom:24px}"
        "table{width:100%;border-collapse:collapse;margin:14px 0 28px}th,td{text-align:left;padding:8px 10px;border-bottom:1px solid #d5e2de;vertical-align:top}"
        "th{background:#f1f6f4;font-size:13px;text-transform:uppercase;letter-spacing:.04em}"
        "a{color:#086256}li{margin:6px 0}"
        "</style>"
        f"<h1>AgentNexus Full System Audit</h1>"
        f"<div class='meta'>Generated {esc(report['generated_at'])} · Overall: {'PASS' if report['passed'] else 'FAIL'} · "
        f"Files: {report['inventory']['files']:,} · Spans: {report['inventory']['sections']:,} · "
        f"AgentNexus untouched: {report['immutability']['unchanged']}</div>"
        "<h2>Stage Verdicts (10 Checks)</h2>"
        f"<table><thead><tr><th>Stage</th><th>Status</th><th>Summary</th></tr></thead><tbody>{''.join(stage_rows)}</tbody></table>"
        "<h2>36-Question Full-Monorepo Matrix (Ranker × Compressor)</h2>"
        "<table><thead><tr><th>Selection</th><th>Top-1</th><th>Top-5</th><th>Omissions</th><th>Answer Tokens</th><th>Raw Tokens</th><th>Time</th></tr></thead>"
        f"<tbody>{''.join(matrix_rows)}</tbody></table>"
        "<h2>Rendered Human Documenter Guides</h2>"
        f"<ul>{''.join(guide_links)}</ul>"
        "<h2>Exclusion Breakdown</h2>"
        f"<table><thead><tr><th>Reason</th><th>Count</th></tr></thead><tbody>{excl_rows}</tbody></table>"
    )
    (out_dir / "index.html").write_text(doc, encoding="utf-8")


def main(argv=None):
    # Choose an empty runtime before importing any module that binds HOME.
    # All CLI subprocesses inherit the same disposable state.
    if "engine.runtime" in sys.modules or not __debug__:
        raise RuntimeError("Run this check as a standalone script with assertions enabled")
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="myagents-audit-") as scratch:
        os.environ["MYAGENTS_HOME"] = scratch
        return audit(argv)


def audit(argv):
    from engine.catalog import Catalog
    from engine.inspectors import evaluate
    from engine.nexus_bridge import augment
    from engine.runtime import Run, location, save
    from engine.source import copy_plan, preview
    from engine.writing import guide, status

    ap = argparse.ArgumentParser(description="Run full 10-stage myAgents audit on AgentNexus")
    ap.add_argument("--writer", default="sonnet", help="Nexus model for 1 live myVoice guide")
    ap.add_argument("--offline", action="store_true", help="Skip the live Nexus writer call")
    args = ap.parse_args(argv)

    nexus_root = location("nexus")
    audit_root = LIB_ROOT / "workspace" / "audits"
    audit_root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-")
    out_dir = Path(tempfile.mkdtemp(prefix=stamp, dir=audit_root))
    guides_out = out_dir / "guides"
    guides_out.mkdir(parents=True)

    stages = []
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "target": str(nexus_root),
        "passed": False,
        "stages": stages,
        "inventory": {},
        "preview": {},
        "benchmark": [],
        "stress": {},
        "review_lifecycle": {},
        "drift_test": {},
        "guides": [],
        "nexus_bridge": {},
        "immutability": {},
    }

    def record(name: str, ok: bool, summary: str):
        stages.append({"name": name, "passed": bool(ok), "summary": summary})
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {summary}", flush=True)
        if not ok:
            raise RuntimeError(f"Stage failed: {name} ({summary})")

    # Snapshot AgentNexus git state BEFORE anything touches it.
    pre_head = _git(nexus_root, "rev-parse", "HEAD").strip()
    pre_status = _git(nexus_root, "status", "--porcelain")

    # 1. Pre-flight, Registry & Lock Check
    doc = _cli_json("doctor")
    resolved = {t: _cli_json("resolve", t) for t in ("librarian", "ai_documenter", "human_documenter", "myVoice")}
    verify_proc = subprocess.run(
        [sys.executable, "-IB", str(LIB_ROOT / "oversight/helium.py"), "--verify-only"],
        cwd=LIB_ROOT, capture_output=True, text=True, check=True,
    )
    verify_data = json.loads(verify_proc.stdout)
    lock_path = out_dir / "campaign.lock.json"
    lock_data = _cli_json("lock")
    save(lock_path, lock_data)
    replayed = _cli_json("--lock", str(lock_path), "doctor")
    tampered = json.loads(json.dumps(lock_data))
    tampered["parts"]["ai"]["sha256"] = "0" * 64
    tampered_path = out_dir / "tampered.lock.json"
    save(tampered_path, tampered)
    tamper_proc = _cli("--lock", str(tampered_path), "doctor")
    assert tamper_proc.returncode != 0
    assert replayed["lock"] == lock_data
    assert verify_data["passed"] is True
    assert resolved["myVoice"] == lock_data["packages"]["myVoice"]
    report["registry"] = resolved
    report["lock"] = lock_data
    report["contract_checks"] = verify_data["results"]
    verified_count = len(verify_data["verified"])
    record(
        "1. Pre-flight, registry & lock",
        True,
        f"doctor=ok, myVoice={resolved['myVoice']['release']}, contracts passed={verified_count}, lock_replay=ok, tamper_rejected=True",
    )

    # 2. Full-Monorepo CLI Indexing & Exclusion Audit
    t0 = time.perf_counter()
    idx_cold = _cli_json("index", str(nexus_root))
    cold_s = round(time.perf_counter() - t0, 2)
    t1 = time.perf_counter()
    idx_warm = _cli_json("index", str(nexus_root))
    warm_s = round(time.perf_counter() - t1, 2)
    excl_groups = Counter(idx_cold["excluded_paths"].values()).most_common()
    assert idx_cold["changed"] == idx_cold["files"] > 0 and idx_warm["changed"] == 0
    assert ".env" in idx_cold["excluded_paths"]
    assert ".git" in idx_cold["excluded_paths"]
    assert ".venv" in idx_cold["excluded_paths"]
    run = Run()
    with Catalog(nexus_root, run) as db:
        ext_counts = Counter(
            Path(r["path"]).suffix.lower() or "<none>"
            for r in db.db.execute("SELECT path FROM spans")
        )
        sym_count = db.db.execute("SELECT count(*) FROM spans WHERE symbol <> ''").fetchone()[0]
    report["inventory"] = {
        "files": idx_cold["files"],
        "sections": idx_cold["sections"],
        "excluded": idx_cold["excluded"],
        "named_symbols": sym_count,
        "cold_seconds": cold_s,
        "cold_changed": idx_cold["changed"],
        "warm_seconds": warm_s,
        "warm_changed": idx_warm["changed"],
        "spans_by_ext": dict(ext_counts.most_common()),
        "exclusion_groups": excl_groups,
    }
    record(
        "2. Full-monorepo CLI index & exclusions",
        True,
        f"files={idx_cold['files']}, spans={idx_cold['sections']}, symbols={sym_count}, "
        f"excluded={idx_cold['excluded']}, cold={cold_s}s, warm={warm_s}s (changed={idx_warm['changed']}), json_clean=True",
    )

    # 3. Full-Monorepo Organization Preview & Verified Disposable Slice Copy
    prev = _cli_json("preview", str(nexus_root))
    cats = Counter(r["category"] for r in prev["files"])
    dups = sum(1 for r in prev["files"] if r["duplicate_of"])
    vgroups = len({r["version_group"] for r in prev["files"] if r["version_group"]})
    with tempfile.TemporaryDirectory(prefix="anx-slice-") as tmp:
        src = Path(tmp) / "src"
        dest = Path(tmp) / "organized"
        src.mkdir()
        slice_files = ["core/nexus.py", "core/callers.py", "core/tool.py", "AGENTS.md",
                       "orchestrations/README.md", "orchestrations/models.toml",
                       "orchestrations/librarian-1-1.toml", "orchestrations/librarian-test.toml",
                       "README.md", "QUICKSTART.md", "TECHNICAL_REFERENCE.md"]
        for rel in slice_files:
            d = src / rel
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(nexus_root / rel, d)
        (src / "spec-v1.9.md").write_text("# Spec 1.9\n")
        (src / "spec-v1.10.md").write_text("# Spec 1.10\n")
        (src / "spec-v2.0-rc1.md").write_text("# Spec 2.0 rc1\n")
        (src / "docs").mkdir()
        (src / "docs/readme.md").write_text("# lowercase copy\n")
        shutil.copyfile(nexus_root / "AGENTS.md", src / "docs/AGENTS-copy.md")
        slice_plan = preview(run, src)
        bad_rejected = False
        try:
            copy_plan(run, src, "0" * 64, dest)
        except ValueError:
            bad_rejected = True
        assert bad_rejected and not dest.exists()
        copied = copy_plan(run, src, slice_plan["approval"], dest)
        for item in slice_plan["files"]:
            assert digest((dest / item["target"]).read_bytes()) == item["sha256"]
        assert copied["verified"] == len(slice_plan["files"]) == 16
        assert any(r["path"] == "spec-v1.10.md" and r["recommended"] for r in slice_plan["files"])
        assert any(r["path"] == "spec-v2.0-rc1.md" and not r["recommended"] for r in slice_plan["files"])
        assert any(r["path"] == "docs/AGENTS-copy.md" and r["duplicate_of"] == "AGENTS.md" for r in slice_plan["files"])
    report["preview"] = {
        "files": len(prev["files"]),
        "categories": dict(cats),
        "duplicates": dups,
        "version_groups": vgroups,
        "slice_verified": 16,
    }
    record(
        "3. Full preview & disposable slice copy",
        True,
        f"preview_files={len(prev['files'])}, categories={dict(cats)}, dups={dups}, "
        f"version_groups={vgroups}, slice_copy=16/16 sha256 verified, bad_approval_rejected=True",
    )

    # 4. 36-Question Full-Monorepo Matrix Evaluation (Ranker x Compressor)
    suite_path = LIB_ROOT / "oversight/agentnexus_suite.json"
    matrix = [
        ("plain", "verbatim"),
        ("lexical", "verbatim"),
        ("weighted", "verbatim"),
        ("weighted", "structured"),
        ("weighted", "compact"),
    ]
    bench_results = []
    for rank_name, comp_name in matrix:
        r_run = Run(defaults={"rank": rank_name, "compress": comp_name})
        res = evaluate(nexus_root, r_run, suite_path)
        bench_results.append(res)
        print(
            f"   matrix {rank_name}+{comp_name}: top1={res['top1']}/{res['cases']} "
            f"top5={res['top5']}/{res['cases']} omissions={res['omissions']} "
            f"tokens={res['answer_tokens']:,} ({res['total_ms']}ms)",
            flush=True,
        )
        assert res["omissions"] == 0, f"Omissions found for {rank_name}+{comp_name}"
    report["benchmark"] = bench_results
    w_compact = bench_results[-1]
    w_verb = bench_results[2]
    w_struct = bench_results[3]
    assert w_compact["top5"] >= 33, "Default retrieval missed the 90 percent top-five target"
    assert w_compact["answer_tokens"] < w_verb["answer_tokens"] < w_struct["answer_tokens"]
    record(
        "4. 36-question full-monorepo matrix",
        True,
        f"weighted+compact top1={w_compact['top1']}/36 top5={w_compact['top5']}/36 omissions=0 "
        f"tokens={w_compact['answer_tokens']:,} vs verbatim={w_verb['answer_tokens']:,} vs structured={w_struct['answer_tokens']:,}",
    )

    # 5. 250-Span Real AgentNexus Stress Test (AI + 3 Compressors + Human)
    voice_synth = {"instructions": "VOICE_MARKER_INSTR_99", "technical": "VOICE_MARKER_TECH_99"}
    r_verb = Run(defaults={"compress": "verbatim"})
    r_struct = Run(defaults={"compress": "structured"})
    r_comp = Run(defaults={"compress": "compact"})
    t_stress = time.perf_counter()
    with Catalog(nexus_root, r_comp) as db:
        sample = _sample_spans(db, 250)
    verb_chars = struct_chars = comp_chars = 0
    for s in sample:
        note = r_comp["ai"](dict(s))
        shifted = dict(s, start=s["start"] + 100, end=s["end"] + 100)
        assert r_comp["ai"](shifted)["key"] == note["key"]
        v_txt = r_verb["compress"](dict(note), dict(s))
        st_txt = r_struct["compress"](dict(note), dict(s))
        c_txt = r_comp["compress"](dict(note), dict(s))
        assert len(c_txt) <= len(s["body"].strip()) or s["body"] == c_txt
        verb_chars += len(v_txt)
        struct_chars += len(st_txt)
        comp_chars += len(c_txt)
        rendered = r_comp["human"](dict(s), voice_synth, "stress-test audience")
        assert rendered["diagram"].startswith("flowchart TD")
        assert "```" not in rendered["diagram"]
        for field in ("markdown", "diagram", "comment"):
            assert "VOICE_MARKER_INSTR_99" not in rendered[field]
            assert "VOICE_MARKER_TECH_99" not in rendered[field]
    stress_s = round(time.perf_counter() - t_stress, 2)
    report["stress"] = {
        "spans": len(sample),
        "seconds": stress_s,
        "verbatim_chars": verb_chars,
        "structured_chars": struct_chars,
        "compact_chars": comp_chars,
    }
    record(
        "5. 250-span AI + Human stress test",
        True,
        f"spans={len(sample)}, time={stress_s}s, key_shift_invariant=True, no_voice_leak=True, "
        f"chars compact={comp_chars:,} vs verbatim={verb_chars:,} vs structured={struct_chars:,}",
    )

    # 6. Editorial Review Lifecycle & Token-Budgeted Lookup on AgentNexus
    with Catalog(nexus_root, r_comp) as db:
        targets = [
            ("Run.build_one", "core/nexus.py:207-237"),
            ("Run.review", "core/nexus.py:239-250"),
            ("Callers.think", "core/callers.py:165-182"),
            ("Callers.ask", "core/callers.py:135-159"),
            ("room", "core/tool.py:87-90"),
            ("AGENTS.md:9-20", "AGENTS.md:9-20"),
        ]
        drafts = {}
        for label, span_ref in targets:
            d = db.draft(db.select(span_ref))
            drafts[label] = d
        # Reject room -> lookup must return raw excerpt, never accepted answer
        if drafts["room"]["state"] == "draft":
            assert db.decide(drafts["room"]["id"], False) == "rejected"
        else:
            assert drafts["room"]["state"] == "rejected"
        room_hit = db.lookup("core/tool.py:87-90", budget=800)
        assert room_hit and "excerpt" in room_hit[0] and "answer" not in room_hit[0]
        # Accept the other 5
        for q in ("Run.build_one", "Run.review", "Callers.think", "Callers.ask", "AGENTS.md:9-20"):
            if drafts[q]["state"] == "draft":
                assert db.decide(drafts[q]["id"], True) == "accepted"
            else:
                assert drafts[q]["state"] == "accepted"
        key_hit = db.lookup(drafts["Callers.think"]["note"]["key"], budget=800)
        alias_hit = db.lookup("Callers.think", budget=800)
        fts_hit = db.lookup("MISSING A FACT LOOK UP ThreadPoolExecutor", budget=800)
        assert key_hit and "answer" in key_hit[0]
        assert alias_hit and "answer" in alias_hit[0]
        assert fts_hit and any("answer" in row and row.get("key") == drafts["Callers.think"]["note"]["key"] for row in fts_hit)
        tight_hit = db.lookup("Callers.think", budget=110)
        assert tight_hit and tight_hit[0].get("omitted") is True
        assert db.lookup("Callers.think", budget=3) is None
    with Catalog(nexus_root, r_verb) as db_v:
        assert "excerpt" in db_v.lookup("Callers.think", budget=800)[0]
    report["review_lifecycle"] = {
        "drafted": 6, "accepted": 5, "rejected": 1,
        "key_lookup": True, "alias_lookup": True, "fts_accepted_lookup": True,
        "tight_budget_110": tight_hit,
        "tiny_budget_3_none": True,
        "compressor_scoped_isolation": True,
    }
    record(
        "6. Review lifecycle & budgeted lookup",
        True,
        "6 test drafts in an isolated catalog, 5 accepted and 1 rejected. Key, alias and full-text lookups passed. A 110-token budget returned only a citation. At 3 tokens nothing fit.",
    )

    # 7. Version History, Drift Refusal, Deletion & Recovery Simulation (Disposable Copy)
    with tempfile.TemporaryDirectory(prefix="anx-drift-") as tmp:
        droot = Path(tmp) / "proj"
        droot.mkdir()
        for rel in ("core/nexus.py", "core/callers.py", "core/tool.py", "AGENTS.md"):
            dst = droot / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(nexus_root / rel, dst)
        callers_orig = (droot / "core/callers.py").read_bytes()
        tool_orig = (droot / "core/tool.py").read_bytes()
        with Catalog(droot, r_comp, memory=True) as ddb:
            d = ddb.draft(ddb.select("Callers.think"))
            ddb.decide(d["id"], True)
            g = guide(ddb, ddb.select("Callers.think"), "maintainers")
            assert status(ddb)[0]["source_current"] is True
            # Edit without refresh -> immediate lookup MUST fail closed
            (droot / "core/callers.py").write_bytes(callers_orig + b"\n# drift\n")
            drift_blocked = False
            try:
                ddb.lookup("Callers.think")
            except ValueError:
                drift_blocked = True
            assert drift_blocked
            ddb.refresh()
            assert ddb.db.execute("SELECT state FROM notes WHERE id=?", (d["id"],)).fetchone()[0] == "stale"
            assert status(ddb)[0]["source_current"] is False
            # Delete tool.py -> history records None sha and search returns empty
            (droot / "core/tool.py").unlink()
            ddb.refresh()
            assert not ddb.search("core/tool.py:25-26")
            assert all(h["path"] != "core/tool.py" for h in ddb.search("Refused"))
            assert any(h["path"] == "core/tool.py" and h["sha"] is None for h in ddb.history())
            # Restore both
            (droot / "core/callers.py").write_bytes(callers_orig)
            (droot / "core/tool.py").write_bytes(tool_orig)
            ddb.refresh()
            hist_len = len(ddb.history())
            assert hist_len >= 6
            report["drift_test"] = {
                "pre_refresh_drift_blocked": True,
                "stale_note_flagged": True,
                "guide_stale_detected": True,
                "deletion_recorded": True,
                "history_events": hist_len,
            }
            # Clean up synthetic temp guide so workspace/guides stays tidy
            shutil.rmtree(g["folder"], ignore_errors=True)
    record(
        "7. Drift, deletion & history recovery",
        True,
        f"pre_refresh_blocked=True, stale_detected=True, deletion_recorded=True, history_events={report['drift_test']['history_events']}",
    )

    # 8. Human Documenter Walkthrough Pack (5 Offline + 1 Live myVoice Draft)
    guide_specs = [
        ("Run.build_one", "core/nexus.py:207-237"),
        ("Callers.think", "core/callers.py:165-182"),
        ("Callers.ask", "core/callers.py:135-159"),
        ("room", "core/tool.py:87-90"),
        ("Queue.check", "agents/ide/scripts/mark3_queue.py:156-194"),
    ]
    with Catalog(nexus_root, r_comp) as db:
        for symbol, span_ref in guide_specs:
            sec = db.select(span_ref)
            g = guide(db, sec, "AgentNexus maintainers")
            src_folder = Path(g["folder"])
            dst_folder = guides_out / src_folder.name
            export_guide(src_folder, dst_folder)
            html_txt = (dst_folder / "index.html").read_text(encoding="utf-8")
            svg_txt = (dst_folder / "flow.svg").read_text(encoding="utf-8")
            md = (dst_folder / "guide.md").read_text(encoding="utf-8")
            assert f"File SHA-256: `{sec['sha256']}`" in md
            assert g["source"] in md and "Partial static analysis" in md
            for marker in {
                "Run.build_one": ["Line 211:", "Line 222:"],
                "Callers.think": ["Line 168:", "offer =", "turn < 2"],
                "Callers.ask": ["Line 141:", "Line 149:"],
                "room": ["per_day", "at_once"],
                "Queue.check": ["Line 193:"],
            }[symbol]:
                assert marker in md, f"Missing guard {marker} in {symbol}"
            assert "<script>" not in html_txt and "@import" not in svg_txt
            ElementTree.fromstring(svg_txt)
            report["guides"].append({
                "symbol": symbol,
                "source": g["source"],
                "writer": g["writer"],
                "myVoice": g["myVoice"],
                "folder_name": src_folder.name,
                "html": True,
            })

    if not args.offline:
        live_proc = _cli(
            "human", str(nexus_root), "core/callers.py:165-182",
            "--audience", "AgentNexus maintainers",
            "--writer", args.writer,
        )
        if live_proc.returncode != 0:
            raise RuntimeError(f"Live guide failed ({args.writer}): {live_proc.stderr[-1200:]}")
        g_live = json.loads(live_proc.stdout)
        src_folder = Path(g_live["folder"])
        dst_folder = guides_out / src_folder.name
        export_guide(src_folder, dst_folder)
        html_txt = (dst_folder / "index.html").read_text(encoding="utf-8")
        svg_txt = (dst_folder / "flow.svg").read_text(encoding="utf-8")
        md_txt = (dst_folder / "guide.md").read_text(encoding="utf-8")
        assert g_live["source"] in md_txt
        assert "<script>" not in html_txt and "@import" not in svg_txt
        ElementTree.fromstring(svg_txt)
        report["guides"].append({
            "symbol": "Callers.think (live)",
            "source": g_live["source"],
            "writer": g_live["writer"],
            "myVoice": g_live["myVoice"],
            "folder_name": src_folder.name,
            "html": True,
        })
        guide_note = f"5 offline + 1 live ({g_live['writer']}) guides rendered & SVG/CSP checked"
    else:
        guide_note = "5 offline guides rendered & SVG/CSP checked (live skipped)"
    record("8. Human Documenter walkthrough pack", True, guide_note)

    # 9. Agent Nexus Helper Bridge Verification
    base_prompt = "Answer strictly from local evidence.\nQUESTION\nCallers.think"
    aug_ok = augment(r_comp, base_prompt, nexus_root, "plan/look-1", budget=600)
    aug_skip_node = augment(r_comp, base_prompt, nexus_root, "build/job", budget=600)
    aug_skip_budget = augment(r_comp, base_prompt, nexus_root, "plan/look-2", budget=1)
    assert "LOCAL EXCERPTS" in aug_ok and "core/callers.py:165-182" in aug_ok
    assert aug_skip_node == base_prompt
    assert aug_skip_budget == base_prompt
    models_proc = _cli("nexus", "models")
    assert models_proc.returncode == 0
    report["nexus_bridge"] = {
        "implementation": "Librarian/engine/nexus_bridge.py",
        "augment_appended": True,
        "non_helper_unchanged": True,
        "tiny_budget_unchanged": True,
        "nexus_models_rc": models_proc.returncode,
    }
    record(
        "9. Agent Nexus helper bridge",
        True,
        "augment_appended=True, non_helper_skip=True, budget=1 skip=True, nexus models rc=0",
    )

    # 10. Post-Flight AgentNexus Immutability Verification
    post_head = _git(nexus_root, "rev-parse", "HEAD").strip()
    post_status = _git(nexus_root, "status", "--porcelain")
    unchanged = (pre_head == post_head) and (pre_status == post_status)
    report["immutability"] = {
        "head": pre_head,
        "unchanged": unchanged,
    }
    assert _cli_json("lock") == lock_data, "Selected components changed during the audit"
    assert unchanged, "AgentNexus git state changed during audit!"
    record(
        "10. AgentNexus immutability check",
        unchanged,
        f"HEAD={post_head[:10]}, status_identical={unchanged}",
    )

    report["passed"] = all(s["passed"] for s in stages)
    save(out_dir / "report.json", report)
    _render_dashboard(out_dir, report)
    save(audit_root / "latest.json", {"run": out_dir.name})
    print(f"REPORT: {out_dir / 'report.json'}")
    print(f"DASHBOARD: {out_dir / 'index.html'}")
    return 0


def export_guide(src, dest):
    """Never copy private writer prompts, provider transcripts or call folders."""
    dest.mkdir()
    for name in ("guide.md", "comment.txt", "flow.mmd", "flow.svg", "index.html", "review.json", "run.lock.json"):
        shutil.copyfile(src / name, dest / name)


if __name__ == "__main__":
    sys.exit(main())
