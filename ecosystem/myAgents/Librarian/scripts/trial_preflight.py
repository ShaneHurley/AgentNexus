#!/usr/bin/env python3
"""Disposable, offline operator preflight; no source project is accepted."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--kit', type=Path, default=Path(__file__).resolve().parents[1], help='installed kit containing librarian.sh')
p.add_argument('--report', type=Path, help='write JSON scorecard to a new file')
a = p.parse_args()
launcher = a.kit.resolve() / 'librarian.sh'
if not launcher.is_file():
    p.error('kit has no librarian.sh')
if a.report and a.report.exists():
    p.error('report path already exists')
results = []
def run(args, env):
    start = time.monotonic()
    try:
        proc = subprocess.run([str(launcher), *args, '--json'], env=env, capture_output=True, text=True, timeout=60)
        try: data = json.loads(proc.stdout)
        except json.JSONDecodeError: data = None
        return {'args': args, 'exit': proc.returncode, 'seconds': round(time.monotonic()-start, 3), 'data': data, 'stderr': proc.stderr[-1000:]}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {'args': args, 'exit': None, 'seconds': round(time.monotonic()-start, 3), 'error': str(exc)}
def check(name, passed, detail):
    results.append({'check': name, 'pass': bool(passed), 'detail': detail})
def digest(data): return hashlib.sha256(data).hexdigest()
with tempfile.TemporaryDirectory(prefix='librarian-preflight-') as tmp:
    root = Path(tmp).resolve() / 'project'; (root / 'docs').mkdir(parents=True); (root / 'src').mkdir()
    files = {'README.md': b'# Project Maple\nWorking copy: src/score.py.\n', 'docs/decision.md': b'# Maple decision\nUse 70 percent quality and 30 percent speed.\n', 'docs/handoff.md': b'# Maple handoff\nBlocker: calibration data unavailable. Unknown: delivery date. Reuse src/score.py.\n', 'src/score.py': b'def score(quality, speed):\n    return 0.7 * quality + 0.3 * speed\n'}
    for name, content in files.items(): (root / name).write_bytes(content)
    initial = {name: digest(content) for name, content in files.items()}
    env = dict(os.environ, LIBRARIAN_HOME=str(Path(tmp).resolve() / 'home'))
    calls = []
    def call(*args):
        out = run(list(args), env); calls.append(out); return out
    setup = call('onboard', str(root), '--workspace', 'trial', '--mode', 'single', '--confirm', '--retain-mib', '1')
    refresh = call('refresh', '--workspace', 'trial')
    check('onboard and refresh', setup['exit'] == 0 and refresh['exit'] == 0, 'isolated temporary home and project')
    decision = call('lookup', 'Maple decision quality speed', '--workspace', 'trial', '--mode', 'auto', '--limit', '3')
    reuse = call('lookup', 'where is score implementation', '--workspace', 'trial', '--mode', 'reuse', '--limit', '3')
    resume = call('lookup', 'resume Maple blocker unknown', '--workspace', 'trial', '--mode', 'resume', '--limit', '3')
    def hits(out): return ((out.get('data') or {}).get('data') or {}).get('hits', [])
    def has(out, path): return any(h.get('path') == path for h in hits(out))
    check('decision source in top three', has(decision, 'docs/decision.md'), 'complete expected source set: docs/decision.md')
    check('implementation source in top three', has(reuse, 'src/score.py'), 'complete expected source set: src/score.py')
    check('unstructured handoff resume smoke', has(resume, 'docs/handoff.md'), 'regression: ordinary documents are not registered task records')
    handoff_file = Path(tmp).resolve() / 'handoff.json'
    handoff_file.write_text(json.dumps({'project': 'trial', 'goal': 'Complete Maple calibration', 'done': 'Prepared scoring', 'decision': 'Use 70 percent quality', 'blocker': 'calibration data unavailable', 'next': 'Obtain calibration data', 'refs': ['docs/handoff.md'], 'status': 'blocked'}), encoding='utf-8')
    recorded = call('handoff', '--file', str(handoff_file), '--key', 'maple-session', '--workspace', 'trial')
    blocked = call('lookup', 'resume Maple calibration', '--workspace', 'trial', '--mode', 'resume', '--limit', '3')
    check('recorded blocker visible on resume', recorded['exit'] == 0 and 'calibration data unavailable' in json.dumps(blocked.get('data', {})).lower(), 'explicit blocked task recorded by handoff')
    check('source bytes unchanged by reads', all(digest((root/n).read_bytes()) == h for n,h in initial.items()), initial)
    def capture():
        preview = call('history', 'import', 'trial', '--workspace', 'trial', '--preview')
        payload = (preview.get('data') or {}).get('data') or {}
        preview_id = payload.get('preview_id')
        if not preview_id:
            return preview, None
        return preview, call('history', 'import', 'trial', '--workspace', 'trial', '--preview-id', preview_id)
    first_preview, first_import = capture()
    check('initial history import', first_preview['exit'] == 0 and first_import is not None and first_import['exit'] == 0, 'preview then confirm')
    target = root / 'docs/decision.md'
    try:
        target.write_bytes(b'# Maple decision\nUse 60 percent quality and 40 percent speed.\n')
        stale = call('lookup', 'Maple decision quality speed', '--workspace', 'trial', '--mode', 'auto')
        refreshed = call('refresh', '--workspace', 'trial')
        updated = call('lookup', 'Maple decision quality speed', '--workspace', 'trial', '--mode', 'auto')
        check('changed source detected or updated', stale['exit'] == 5 or any('60 percent' in h.get('quote','') for h in hits(stale)), 'fresh process before refresh')
        check('updated decision after refresh', refreshed['exit'] == 0 and any('60 percent' in h.get('quote','') for h in hits(updated)), 'fresh process after refresh')
        second_preview, second_import = capture()
        check('updated history import', second_preview['exit'] == 0 and second_import is not None and second_import['exit'] == 0, 'preview then confirm after edit')
        listed = call('history', 'list', 'trial', '--workspace', 'trial')
        versions = ((listed.get('data') or {}).get('data') or {}).get('versions', [])
        candidates = [v for v in versions if v.get('rel_path') == 'docs/decision.md' and v.get('version_id')]
        exports = []
        for i, v in enumerate(candidates):
            output = Path(tmp).resolve() / ('export-%d.md' % i)
            result = call('history', 'export', 'trial', v['version_id'], '--workspace', 'trial', '--output', str(output))
            if result['exit'] == 0 and output.exists():
                exports.append(output.read_bytes())
        changed_bytes = target.read_bytes()
        check('history export exact original and edited bytes', listed['exit'] == 0 and files['docs/decision.md'] in exports and changed_bytes in exports, 'list versions and compare exported bytes and SHA-256; expected ' + digest(files['docs/decision.md']) + ' and ' + digest(changed_bytes))
    finally:
        target.write_bytes(files['docs/decision.md'])
    check('original bytes restored', all((root/n).read_bytes() == b for n,b in files.items()), initial)
report = {'schema': 1, 'kit': str(launcher.parent), 'checks': results, 'calls': calls, 'passed': sum(x['pass'] for x in results), 'total': len(results)}
text = json.dumps(report, indent=2) + '\n'
if a.report:
    with a.report.open('x', encoding='utf-8') as f: f.write(text)
print(text, end='')
raise SystemExit(0 if all(x['pass'] for x in results) else 1)
