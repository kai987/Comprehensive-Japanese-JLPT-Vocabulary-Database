import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from benchmarks.paged_catalog_audit import audit


class PagedCatalogAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.version = 'a' * 20
        self.base = self.root / self.version
        self.manifest = {'version': self.version, 'browseIndex': 1, 'browseBlockSize': 960,
                         'posCounts': {'all': 2, 'noun': 1}, 'kanaCounts': {'あ': 2},
                         'chineseIndex': 1, 'chineseBucketCount': 64}

    def write(self, path, value):
        target = self.base / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(value, ensure_ascii=False))

    def inventory(self):
        return {path.relative_to(self.root).as_posix():
                {'bytes': path.stat().st_size, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
                for path in self.base.rglob('*.json')}

    def fixture(self, count=2):
        rows = [[i + 1, '表記' + str(i), 'あ' + str(i), 'N1'] for i in range(count)]
        positions = {'all': rows, 'noun': rows[::2]}
        self.manifest['posCounts'] = {key: len(value) for key, value in positions.items()}
        self.manifest['kanaCounts'] = {'あ': count}
        for key, values in positions.items():
            self.write('pos/' + key + '.json', values)
        self.write('kana/12354.json', rows)
        for scope in ('all', '12354'):
            for level in ('all', 'N1', 'N2', 'N3', 'N4', 'N5'):
                table = []
                for position, values in positions.items():
                    selected = values if level in ('all', 'N1') else []
                    if len(selected) <= 960:
                        table.append([position, len(selected), selected])
                    else:
                        table.append([position, len(selected)])
                        for offset in range(0, len(selected), 960):
                            self.write(f'browse/{scope}-{level}-{position}-{offset // 960}.json', selected[offset:offset + 960])
                self.write(f'browse/{scope}-{level}.json', table)
        reference = {'id': 1, 'references': [{'sourceSense': 0, 'glosses': ['参考'], 'status': 'unmatched'}]}
        supplement = {'id': 2, 'sense': 1, 'glosses': ['补充'], 'sourceHash': 'b' * 64}
        self.write('chinese-references.json', [reference])
        self.write('chinese-supplements.json', [supplement])
        index = []
        for bucket in range(64):
            refs = [reference] if bucket == 1 else []
            supplements = [supplement] if bucket == 2 else []
            self.write(f'chinese/references/{bucket}.json', refs)
            self.write(f'chinese/supplements/{bucket}.json', supplements)
            index.append([bucket, len(refs), len(supplements), len(supplements)])
        self.write('chinese/index.json', index)

    def test_complete_inline_and_external_page_proofs(self):
        self.fixture(961)
        proof = audit(self.root, self.manifest, self.inventory())
        self.assertEqual(proof['combinations'], 24)
        self.assertEqual(proof['chinese_buckets'], 64)
        self.assertGreater(proof['file_count'], 140)
        self.assertEqual(len(proof['files']), len(set(proof['files'])))

    def test_lookup_proof_rebuilds_legacy_membership_and_learning_order(self):
        self.fixture(3)
        notes = [{'id': 1, 'sense': 1}, {'id': 1, 'sense': 2}, {'id': 128, 'sense': 1}]
        self.manifest.update(posIndex=True, posMembershipIndex=1, japaneseLearning=1, learningIndex=1,
                             learningCounts=[[2, 3] if i == 1 else [0, 0] for i in range(127)])
        self.write('pos-ids/noun.json', [1, 2])
        self.write('japanese-learning.json', notes)
        for i in range(127):
            self.write(f'learning/{i}.json', notes if i == 1 else [])
        proof = audit(self.root, self.manifest, self.inventory())
        self.assertIn(self.version + '/learning/1.json', proof['files'])
        for path, invalid in [('learning/1.json', notes[::-1]), ('pos-ids/noun.json', [1, 3]),
                              ('pos-ids/noun.json', [True, 2])]:
            with self.subTest(path=path):
                original = (self.base / path).read_bytes()
                self.write(path, invalid)
                with self.assertRaises(ValueError):
                    audit(self.root, self.manifest, self.inventory())
                (self.base / path).write_bytes(original)

    def test_resealed_wrong_display_pair_or_order_is_rejected(self):
        self.fixture(961)
        path = self.base / 'browse/all-N1-all-0.json'
        rows = json.loads(path.read_text())
        rows[0], rows[1] = rows[1], rows[0]
        path.write_text(json.dumps(rows))
        with self.assertRaisesRegex(ValueError, 'legacy order/display pairs'):
            audit(self.root, self.manifest, self.inventory())

    def test_wrong_totals_extra_files_and_changed_chinese_cannot_be_ignored(self):
        self.fixture()
        table = self.base / 'browse/all-N1.json'
        original = table.read_text()
        rows = json.loads(original)
        rows[0][1] += 1
        table.write_text(json.dumps(rows))
        with self.assertRaisesRegex(ValueError, 'total differs'):
            audit(self.root, self.manifest, self.inventory())
        table.write_text(original)
        extra = self.base / 'browse/all-N1-all-999.json'
        extra.write_text('[]')
        with self.assertRaisesRegex(ValueError, 'extra paging files'):
            audit(self.root, self.manifest, self.inventory())
        extra.unlink()
        self.write('chinese/references/1.json', [])
        with self.assertRaisesRegex(ValueError, 'complete legacy records'):
            audit(self.root, self.manifest, self.inventory())

    def test_legacy_catalog_cannot_hide_undeclared_extensions(self):
        self.fixture()
        legacy = {key: value for key, value in self.manifest.items()
                  if key not in ('browseIndex', 'browseBlockSize', 'chineseIndex', 'chineseBucketCount')}
        with self.assertRaisesRegex(ValueError, 'unregistered'):
            audit(self.root, legacy, self.inventory())

    def test_resealed_boolean_and_float_substitutions_are_not_equal_json(self):
        self.fixture(961)
        targets = [('browse/all-N1.json', [1, 2, 0, 0]),
                   ('browse/all-N1-all-0.json', [0, 0]),
                   ('chinese/references/1.json', [0, 'id']),
                   ('chinese/index.json', [1, 0])]
        for name, keys in targets:
            path = self.base / name
            original = path.read_text()
            for changed in (True, 1.0):
                with self.subTest(file=name, changed=changed):
                    value = json.loads(original)
                    parent = value
                    for key in keys[:-1]:
                        parent = parent[key]
                    self.assertIs(type(parent[keys[-1]]), int)
                    self.assertEqual(parent[keys[-1]], 1)
                    parent[keys[-1]] = changed
                    path.write_text(json.dumps(value))
                    # Rehash the altered file, so only independent semantic
                    # comparison can detect the wrong JSON scalar type.
                    with self.assertRaises(ValueError):
                        audit(self.root, self.manifest, self.inventory())
                    path.write_text(original)

    def test_inventory_size_must_keep_its_json_integer_type(self):
        self.fixture()
        inventory = self.inventory()
        path = self.version + '/browse/all-N1.json'
        inventory[path]['bytes'] = float(inventory[path]['bytes'])
        with self.assertRaisesRegex(ValueError, 'sealed inventory'):
            audit(self.root, self.manifest, inventory)


if __name__ == '__main__':
    unittest.main()
