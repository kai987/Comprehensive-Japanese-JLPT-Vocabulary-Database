"""Offline projection must retain exact public records and their sense scopes."""
import gzip
import json
from pathlib import Path
import tempfile
import unittest

from ci import offline_levels as packs


class LevelTests(unittest.TestCase):
    def test_shared_term_keeps_only_the_selected_postings_in_order(self):
        members = {1: {'N5'}, 2: {'N1'}, 3: {'N1', 'N3'}}
        rows = [['即使', [[1, 1, 1], [2, 2, 3], [3, 0, 4]]], ['其他', [[4, 2, 0]]]]
        projected = packs.project('zh-search/terms/1.json', rows, members)
        self.assertEqual(projected['N1'], [['即使', [[2, 2, 3], [3, 0, 4]]]])
        self.assertEqual(projected['N3'], [['即使', [[3, 0, 4]]]])
        self.assertEqual(projected['N2'], [])
        self.assertEqual(len(rows[0][1]), 3)
        for path, row in [('search/0.json', ['猫', 1, '猫', 'ねこ', 'ねこ', 'N5']),
                          ('en-search/terms/2.json', [1, 2, 0, 'cat']),
                          ('japanese/entries/1.json', {'id': 1, 'definitions': []})]:
            self.assertEqual(packs.project(path, [row], members)['N5'], [row])

    def fixture(self, root):
        version = 'a'*20
        files = {}

        def put(key, obj):
            path = root / key
            path.parent.mkdir(parents=True, exist_ok=True)
            raw = packs.encode(obj)
            path.write_bytes(raw)
            files[key] = packs.proof(raw)

        put('manifest.json', dict(mode='public', version=version, snapshot='b'*64,
            posCounts={'all': 5}, kanaCounts={'あ': 5}, chineseSearchRevisions=1, browseIndex=1))
        data = {}
        for name in packs.SIDECARS + packs.CREDITS:
            data[name] = []
        data.update({'pos/all.json': [], 'kana/12354.json': [], 'zh-search/revisions.json': [],
                     'private/records.json': [{'id': 7, 'secret': 'never package'}]})
        for n in range(256):
            data[f'japanese/entries/{n}.json'] = []
        for i, level in enumerate(packs.LEVELS, 1):
            data[f'levels/{level}.json'] = [[i, '赤', 'あか']]
            data['pos/all.json'].append([i, '赤', 'あか', level])
            data['kana/12354.json'].append([i, '赤', 'あか', level])
            data[f'entries/{i}.json'] = [{'id': i, 'levels': [{'level': level}]}]
            data[f'japanese/entries/{i}.json'] = [{'id': i, 'definitions': [
                {'status': 'supplement', 'reviewStatus': 'unreviewed'}]}]
        for name, rows in data.items():
            put(version+'/'+name, rows)
        put('catalog-integrity.json', dict(schema=1, producer='c'*64, files=dict(files)))
        return version

    def test_packs_are_sealed_scoped_and_reconstructible(self):
        with tempfile.TemporaryDirectory() as folder:
            root, output = Path(folder)/'source', Path(folder)/'downloads'
            self.fixture(root)
            source = packs.digest((root/'catalog-integrity.json').read_bytes())
            report = packs.build(root, output)
            self.assertEqual(len(report), 5)
            for i, row in enumerate(report, 1):
                dest = output/source/row['level']
                inv = json.loads((dest/'catalog-integrity.json').read_bytes())
                manifest = json.loads((dest/'manifest.json').read_bytes())
                self.assertEqual(manifest['sourceInventory'], source)
                self.assertEqual(manifest['offlineLevel'], row['level'])
                self.assertEqual(manifest['japaneseDefinitionCount'], 1)
                self.assertNotIn('browseIndex', manifest)
                self.assertNotIn('chineseSearchRevisions', manifest)
                self.assertEqual(row['bytes'], sum(f.stat().st_size for f in dest.rglob('*') if f.is_file()))
                observed = {}
                for name, proof in inv['files'].items():
                    if name == 'manifest.json':
                        self.assertEqual(packs.proof((dest/name).read_bytes()), proof)
                        continue
                    packed = (dest/(name+'.bin')).read_bytes()
                    raw = gzip.decompress(packed)
                    self.assertEqual({**packs.proof(raw), 'packedBytes': len(packed)}, proof)
                    for path, rows in json.loads(raw).items():
                        self.assertEqual(inv['groups'][path], int(Path(name).stem))
                        self.assertNotIn(path, observed)
                        observed[path] = rows
                self.assertEqual(observed.keys(), inv['groups'].keys())
                self.assertNotIn('private/records.json', observed)
                self.assertEqual([r['id'] for k in observed if k.startswith('entries/') for r in observed[k]], [i])
                self.assertEqual(observed['japanese/index.json'][i], [i, 1, 1])

    def test_tampering_rejected_before_publication(self):
        with tempfile.TemporaryDirectory() as folder:
            root, output = Path(folder)/'source', Path(folder)/'downloads'
            version = self.fixture(root)
            (root/version/'entries/2.json').write_bytes(b'[]')
            with self.assertRaisesRegex(ValueError, 'checksum'):
                packs.build(root, output)
            self.assertFalse(output.exists())
