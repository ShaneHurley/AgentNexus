"""Read-only inspection of immutable side-by-side runtime installations."""
from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import sys

from .errors import require
from .resources import resource_hash, manifest as current_manifest
from .util import confined, digest

LAUNCH = 'import sys;sys.path.insert(0,sys.argv.pop(1));from mark2.cli import main;raise SystemExit(main())'


def inspect_installation(location, *, historical=False, executable=None):
    base = Path(location).resolve()
    package = base/'src/mark2' if (base/'src/mark2').is_dir() else base/'mark2' if (base/'mark2').is_dir() else base
    require(package.name == 'mark2' and package.is_dir() and not package.is_symlink(), 'INSTALLATION_PATH', 'Select a standalone kit or installed mark2 package')
    manifest_path = confined(package, 'resources/manifest.json', private=True)
    manifest = json.loads(manifest_path.read_text())
    require(manifest.get('schema') == 'manifest/v1' and isinstance(manifest.get('assets'), dict) and len(manifest['assets']) <= 512, 'INSTALLATION_MANIFEST', 'Unsupported installation manifest')
    # Upgrade candidates need the caller's current resources. A read-only pin
    # lookup instead verifies the old installation against its own declaration;
    # adding a contract must not make an unchanged old task's launcher disappear.
    required = ({'runtime-integrity.json','state-compatibility.json','schemas/manifest.v1.json',
                 'schemas/runtime-integrity.v1.json'}
                if historical else set(current_manifest()['assets']))
    require(required <= set(manifest['assets']), 'INSTALLATION_MANIFEST', 'Candidate omits runtime-required declared resources; a reviewed compatibility migration is required')
    for name, expected in manifest['assets'].items():
        path = confined(package, 'resources/'+name, private=True)
        require(path.is_file() and path.stat().st_size <= 1_000_000 and digest(path.read_bytes()) == expected, 'INSTALLATION_HASH', 'Candidate resource does not match its manifest')
    def offline_schema(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key in {'$ref', '$dynamicRef', '$recursiveRef'}:
                    require(isinstance(child, str) and child.startswith('#'), 'INSTALLATION_SCHEMA', 'Candidate schemas may use only local fragment references; external retrieval is disabled')
                offline_schema(child)
        elif isinstance(value, list):
            for child in value:
                offline_schema(child)
    for name in manifest['assets']:
        if name.startswith('schemas/') and name.endswith('.json'):
            offline_schema(json.loads(confined(package, 'resources/'+name, private=True).read_text()))
    declaration = json.loads(confined(package, 'resources/runtime-integrity.json', private=True).read_text())
    actual = {}
    for path in package.rglob('*'):
        if '__pycache__' not in path.parts:
            require(not path.is_symlink(), 'INSTALLATION_PATH', 'Installation entries cannot be symlinks')
    for path in sorted(package.rglob('*.py')):
        relative = path.relative_to(package).as_posix()
        if 'resources' in path.relative_to(package).parts or '__pycache__' in path.parts:
            continue
        confined(package, relative, private=True)
        require(len(actual) < 256 and path.stat().st_size <= 1_000_000, 'INSTALLATION_BOUND', 'Candidate implementation exceeds installation limits')
        actual[relative] = digest(path.read_bytes())
    require(declaration.get('schema') == 'runtime-integrity/v1' and actual == declaration.get('files'), 'INSTALLATION_HASH', 'Candidate implementation does not match its declaration')
    versions = [node.value.value for node in ast.parse(confined(package, '__init__.py', private=True).read_text()).body
                if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == '__version__' for target in node.targets) and isinstance(node.value, ast.Constant)]
    require(versions == [manifest['package_version']] and declaration['runtime_version'] == versions[0], 'INSTALLATION_VERSION', 'Package and resource versions differ')
    compatibility = json.loads(confined(package, 'resources/state-compatibility.json', private=True).read_text())
    require(compatibility == {'schema':'state-compatibility/v1','read_versions':[1],'write_version':1,'migrations':['identity-v1']}, 'STATE_VERSION', 'Only the reviewed schema-1 identity migration is supported; preserve newer state and use its compatible reader')
    launcher = executable if historical and executable is not None else sys.executable
    require(isinstance(launcher,str) and Path(launcher).is_absolute() and Path(launcher).is_file() and os.access(launcher,os.X_OK),
            'INSTALLATION_LAUNCHER','Preserved Python launcher is missing or unavailable; restore its original interpreter')
    return {'schema':'installation/v1', 'package':str(package), 'package_version':versions[0], 'resource_hash':digest(manifest),
            'runtime_hash':digest(declaration), 'state_compatibility':compatibility,
            'launch_argv':[launcher,'-I','-c',LAUNCH,str(package.parent)]}


def current_installation():
    from . import __file__ as package_file
    value = inspect_installation(Path(package_file).parent)
    require(value['resource_hash'] == resource_hash(), 'INSTALLATION_HASH', 'Loaded runtime differs from its inspected installation')
    return value


def selected_installation(store, task_id=None):
    if task_id:
        body = json.loads(store.task(task_id)['body'])
        ref = body.get('installation_ref')
        require(ref, 'INSTALLATION_UNKNOWN', 'Historical task has no preserved launcher; locate its exact resource hash manually')
    else:
        from .project import binding
        ref = binding(store.root).get('installation_ref')
        if not ref:
            current = current_installation()
            require(binding(store.root)['resource_hash'] == current['resource_hash'], 'INSTALLATION_UNKNOWN', 'Locate the original installation matching the binding resource hash; this caller is not the selected runtime')
            return current
    value = json.loads(store.read_artifact(ref))
    require(isinstance(value.get('launch_argv'),list) and len(value['launch_argv'])==5,
            'INSTALLATION_CHANGED','Pinned installation launcher has an unsupported shape')
    require(inspect_installation(value['package'],historical=True,executable=value['launch_argv'][0]) == value,
            'INSTALLATION_CHANGED', 'Pinned installation was changed or removed; restore its exact bytes')
    return {**value, 'installation_ref':ref}


def require_task_installation(store, body):
    ref = body.get('installation_ref')
    if ref:
        pinned = json.loads(store.read_artifact(ref))
        package = pinned.get('package', 'unknown')
        task_id = body.get('task_id', '')
        launch_argv = pinned.get('launch_argv', [])
        launcher_str = ' '.join(launch_argv) if isinstance(launch_argv, list) else ''
        require(
            pinned['resource_hash'] == resource_hash(),
            'TASK_INSTALLATION',
            f"Task {task_id} requires original installation '{package}' (resource_hash: {pinned.get('resource_hash')}). Use 'mark2 installation --task {task_id}' or run: {launcher_str}".strip(),
            evidence_refs=[ref],
            installation=pinned,
        )
