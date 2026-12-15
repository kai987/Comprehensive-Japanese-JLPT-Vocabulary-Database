"""Release guards for the separately licensed WLSP and dictionary assets."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from tools.wlsp import build


class WlspTests(unittest.TestCase):
    def test_assets_are_pinned_and_separate(self):
        checks = json.loads((build.OUT / 'checks.json').read_bytes())
        self.assertEqual(checks['snapshot'], build.LOCK['snapshot'])
        self.assertEqual(checks['inventory'], build.LOCK['inventory'])
        assets = {}
        for name in ('dictionary', 'meanings', 'wlsp', 'reference'):
            raw = (build.OUT / (name + '.json')).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), checks[name])
            assets[name] = json.loads(raw)
        for name in ('dictionary', 'meanings'):
            self.assertEqual(assets[name]['license'], 'CC BY-SA 4.0')
            self.assertEqual(assets[name]['snapshot'], checks['snapshot'])
            self.assertNotIn('topics', assets[name])
        for name in ('reference', 'wlsp'):
            self.assertEqual(assets[name]['license'], 'CC BY-NC-SA 3.0')
            self.assertIn('credits', assets[name])
            self.assertNotIn('terms', assets[name])
            self.assertNotIn('snapshot', assets[name])
        expected = {f'{entry}/{sense}' for entry, sense, *_ in assets['dictionary']['rows']}
        self.assertEqual(expected, set(assets['meanings']['terms']))
        self.assertTrue(all(assets['meanings']['terms'].values()))
        topics = assets['reference']['topics']
        self.assertEqual(len(topics), 895)
        self.assertEqual(sum(len(t['words']) for t in topics.values()), 98757)
        self.assertEqual(sum(len(t['contrasts']) for t in topics.values()), 5538)
        for rid, form, reading, loc, label, _ in assets['wlsp']['records']:
            topic = topics[loc.split('-')[0]]
            self.assertEqual(topic['label'], label)
            self.assertIn([rid, form, reading], topic['words'])

    def test_spelling_and_restrictions(self):
        self.assertEqual(build.key('友達', 'トモダチ'), build.key('友達', 'ともだち'))
        self.assertNotEqual(build.key('箸', 'はし'), build.key('橋', 'はし'))
        self.assertNotEqual(build.key('コーヒー', 'コーヒー'), build.key('コーヒー', 'こおひい'))
        sense = {'restrictions': [{'type': 'stagk', 'value': '橋'}, {'type': 'stagr', 'value': 'はし'}]}
        self.assertTrue(build.applies(sense, ('橋', 'はし')))
        self.assertFalse(build.applies(sense, ('箸', 'はし')))
        self.assertFalse(build.applies(sense, ('橋', 'ばし')))

    def test_unpinned_source_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'WLSP'
            path.mkdir()
            (path / 'bunruidb.txt').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'Changed input'):
                build.source(Path(tmp), 'WLSP')
