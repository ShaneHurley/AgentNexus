from pathlib import Path
import json,hashlib,difflib
root=Path('/Users/shurley/Documents/AgentNexus');out=root/'docs/research/mark2-review-2026-11-04/m0-maintenance-2026-11-05';base=out/'baseline-files'
files=[root/'.github/workflows/mark2.yml',root/'mark 2/pyproject.toml']
for directory in ['src','tests','scripts','docs']:
 files += [p for p in (root/'mark 2'/directory).rglob('*') if p.is_file() and not p.is_symlink() and '__pycache__' not in p.parts and not p.name.endswith('.pyc') and '.pytest_cache' not in p.parts and not any(part.endswith('.egg-info') for part in p.parts)]
changes=[];patch=[]
for p in sorted(files):
 rel=p.relative_to(root);old=base/rel;a=old.read_bytes() if old.exists() else b'';b=p.read_bytes()
 if a==b:continue
 changes.append({'path':str(rel),'before':hashlib.sha256(a).hexdigest() if old.exists() else None,'after':hashlib.sha256(b).hexdigest()})
 patch.extend(difflib.unified_diff(a.decode().splitlines(True),b.decode().splitlines(True),fromfile='baseline/'+str(rel),tofile='candidate/'+str(rel)))
(out/'actual-m0.diff').write_text(''.join(patch));(out/'changed-files.json').write_text(json.dumps(changes,indent=2))
print(json.dumps({'changed':len(changes),'diff_bytes':(out/'actual-m0.diff').stat().st_size,'files':[c['path'] for c in changes]}))
