"""Reviewed publication and project isolation regressions on synthetic fixtures."""
from pathlib import Path
import unittest
import test_wave4_docs
from librarian import docs_publish, onboard, api
from librarian.common import Error

class DocsReviewTests(unittest.TestCase):
    setUp = test_wave4_docs.DocsWave4Tests.setUp
    tearDown = test_wave4_docs.DocsWave4Tests.tearDown
    _put = test_wave4_docs.DocsWave4Tests._put
    _open_scanned = test_wave4_docs.DocsWave4Tests._open_scanned
    def test_preview_required_replay_and_destination_identity(self):
        app = self._open_scanned({'a.md': '# A\n'})
        with self.assertRaises(Error): docs_publish.publish_docs(app.ws, publish=True)
        with app.ws.database() as db:
            preview = docs_publish.preview_docs_publish(db, app.ws, publish=True)
        docs_publish.publish_docs(app.ws, publish=True, preview_id=preview['preview_id'])
        with self.assertRaises(Error): docs_publish.publish_docs(app.ws, publish=True, preview_id=preview['preview_id'])
        with app.ws.database() as db:
            preview = docs_publish.preview_docs_publish(db, app.ws, publish=True)
        old = self.root / 'docs'
        old.rename(self.root / 'old-docs')
        old.mkdir()
        with self.assertRaises(Error): docs_publish.publish_docs(app.ws, publish=True, preview_id=preview['preview_id'])

    def test_multi_project_private_isolation(self):
        for name in ('alpha', 'beta'):
            self._put(f'{name}/pyproject.toml', f'[project]\nname="{name}"\nversion="1"\n')
            self._put(f'{name}/src/main.py', f'# {name}\n')
            self._put(f'{name}/unique_{name}.bin', 'unsupported')
        preview = onboard.preview_onboarding(self.root, 'multi')
        onboard.confirm_onboarding(self.root, 'multi', preview=preview, mode='multi')
        app = api.Librarian('multi'); app.scan(True)
        a = docs_publish.publish_docs(app.ws, project_id='alpha')
        aroot = Path(a['docs_root']); before = (aroot / 'INDEX.md').read_bytes()
        b = docs_publish.publish_docs(app.ws, project_id='beta')
        self.assertNotEqual(a['docs_root'], b['docs_root'])
        self.assertEqual((aroot / 'INDEX.md').read_bytes(), before)
        text = '\n'.join(p.read_text() for p in aroot.rglob('*.md'))
        self.assertNotIn('unique_beta.bin', text)
        with app.ws.database() as db:
            self.assertEqual(docs_publish.docs_status(db, app.ws, project_id='alpha')['manifests']['private']['home_path'], a['home_path'])
