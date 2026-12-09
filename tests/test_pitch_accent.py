import copy
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import pitch_accent as pitch
from benchmarks import pitch_accent_audit as auditor
from tests import test_japanese_learning_integration as learning_fixture

comparison = learning_fixture.comparison


def entry():
    return {'id': 999, 'forms': ['引っ掛ける'], 'readings': ['ひっかける'],
            'pairs': [{'form': '引っ掛ける', 'reading': 'ひっかける'}, {'form': 'ひっかける', 'reading': 'ひっかける'}],
            'levels': [{'source': 'fixture', 'level': 'N2'}],
            'senses': [{'id': 1, 'pos': ['v1', 'vt'], 'glosses': [{'lang': 'eng', 'text': 'to hook'}], 'restrictions': [], 'notes': []},
                       {'id': 2, 'pos': [], 'glosses': [{'lang': 'eng', 'text': 'to catch'}], 'restrictions': [], 'notes': []},
                       {'id': 3, 'pos': [], 'glosses': [{'lang': 'eng', 'text': 'restricted fixture'}], 'restrictions': [{'type': 'stagr', 'value': 'かける'}], 'notes': []},
                       {'id': 4, 'pos': ['v5r'], 'glosses': [{'lang': 'eng', 'text': 'incompatible verb class'}], 'restrictions': [], 'notes': []}]}


class PitchAccentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lock, cls.index = pitch.load_source()

    def test_real_source_exact_spelling_reading_inherited_pos_and_restrictions(self):
        result = pitch.match_entry(entry(), self.index)
        self.assertEqual(len(result['patterns']), 1)
        pattern = result['patterns'][0]
        self.assertEqual(pattern['accentTypes'], [4])
        self.assertEqual(pattern['morae'], ['ヒ', 'ッ', 'カ', 'ケ', 'ル'])
        self.assertEqual(pattern['senseIds'], [1, 2])
        self.assertEqual(pattern['form'], '引っ掛ける')
        self.assertEqual(pattern['sourceRows'][0]['line'], 783403)
        for change in ({'forms': ['引っかける'], 'pairs': [{'form': '引っ掛ける', 'reading': 'ひっかける'}]},
                       {'pairs': [{'form': '引っ掛ける', 'reading': 'ひかける'}]},
                       {'levels': []}):
            self.assertIsNone(pitch.match_entry({**entry(), **change}, self.index))

    def test_mora_boundaries_and_invalid_pronunciation(self):
        self.assertEqual(pitch.morae('キャット'), ['キャ', 'ッ', 'ト'])
        self.assertEqual(pitch.morae('シンユー'), ['シ', 'ン', 'ユ', 'ー'])
        self.assertEqual(pitch.morae('ティー'), ['ティ', 'ー'])
        self.assertEqual(pitch.morae('ヶ'), ['ヶ'])
        for bad in ('', 'ァ', 'ッャ', 'キャュ', 'かな', 'カ・ナ'):
            with self.assertRaises(ValueError):
                pitch.morae(bad)

    def test_each_jlpt_level_matches_and_unlabelled_entries_stay_outside(self):
        expected = pitch.match_entry(entry(), self.index)['patterns']
        for level in ('N1', 'N2', 'N3', 'N4', 'N5'):
            candidate = {**entry(), 'levels': [{'source': 'fixture', 'level': level}]}
            with self.subTest(level=level):
                self.assertEqual(pitch.match_entry(candidate, self.index)['patterns'], expected)
        self.assertIsNone(pitch.match_entry({**entry(), 'levels': []}, self.index))

    def test_nonbase_forms_names_unknown_and_out_of_bounds_accents_are_excluded(self):
        raw = next(row for row in pitch.read(pitch.DATA) if row['line'] == 783403)
        for column, value in ((9, '連用形-一般'), (30, 'M1@1'), (5, '固有名詞'),
                              (28, '*'), (28, '9'), (28, '1,1'), (18, '促音化'), (24, 'カケル')):
            fields = next(csv.reader([raw['csv']]))
            fields[column] = value
            stream = io.StringIO(); csv.writer(stream, lineterminator='').writerow(fields)
            self.assertIsNone(pitch.source_record({**raw, 'csv': stream.getvalue()}))

    def test_missing_accent_is_not_zero_and_source_preference_order_is_preserved(self):
        sources = copy.deepcopy(self.index)
        sources['引っ掛ける', 'ヒッカケル'][0]['accentTypes'] = [4, 0]
        result = pitch.match_entry(entry(), sources)
        self.assertEqual(result['patterns'][0]['accentTypes'], [4, 0])
        self.assertIsNone(pitch.match_entry(entry(), {}))

    def test_source_pin_and_capability_cannot_be_silently_changed(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'excerpt.json'; path.write_bytes(pitch.DATA.read_bytes() + b' ')
            with patch.object(pitch, 'DATA', path), self.assertRaisesRegex(ValueError, 'fingerprint'):
                pitch.load_source()
        for metadata in ({'pitchAccent': 1}, {'entries': 1, 'pitchAccent': True, 'pitchAccentEntryCount': 1, 'pitchAccentPatternCount': 1, 'pitchAccentTargetCount': 1}):
            with self.assertRaises(ValueError):
                pitch.validate_capability(metadata)

    def test_independent_audit_rejects_resealed_changed_source_accent_missing_rows_and_license(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); version = 'a' * 20; target = root / version
            (target / 'entries').mkdir(parents=True)
            (target / 'entries/999.json').write_bytes(pitch.canonical([entry()]) + b'\n')
            manifest = {'version': version, 'entries': 1, **pitch.write_layer(target)}
            def files():
                return {p.relative_to(root).as_posix(): auditor.file_info(p) for p in root.rglob('*.json')}
            self.assertEqual(auditor.audit(root, manifest, files())['counts'], {'entry': 1, 'pattern': 1, 'target': 1})
            for filename in pitch.FILES:
                path = target / filename; original = path.read_bytes(); rows = json.loads(original)
                if filename == pitch.FILES[0]:
                    rows[0]['patterns'][0]['accentTypes'] = [0]
                else:
                    rows[0]['licenseText'] = 'removed attribution'
                path.write_bytes(pitch.canonical(rows) + b'\n')
                with self.assertRaises(ValueError):
                    auditor.audit(root, manifest, files())
                path.write_bytes(original)
            (target / pitch.FILES[0]).write_bytes(b'[]\n')
            with self.assertRaises(ValueError):
                auditor.audit(root, {**manifest, 'pitchAccentEntryCount': 0, 'pitchAccentPatternCount': 0}, files())


class PitchComparisonTests(unittest.TestCase):
    def pair(self):
        old, new = learning_fixture.JapaneseLearningComparisonTests().pair()
        paths = ['new/' + name for name in pitch.FILES]
        for path in paths:
            new['public_files'][path] = {'bytes': 120, 'sha256': 'e' * 64}
        new['public_manifest'].update(pitchAccent=1, pitchAccentEntryCount=1,
                                     pitchAccentPatternCount=2, pitchAccentTargetCount=2)
        new['pitch_accent_verification'] = {'files': paths, 'file_count': 2,
            'files_sha256': auditor.digest({path: new['public_files'][path] for path in paths}),
            'counts': {'entry': 1, 'pattern': 2, 'target': 2}}
        return old, new

    def test_only_two_proved_files_and_four_fields_are_excluded(self):
        old, new = self.pair(); original = copy.deepcopy(new)
        left, right, scope = comparison.comparison_pair(old, new)
        self.assertEqual(left, right); self.assertEqual(original, new)
        self.assertIn('ordered accent types', scope)
        for change in ('unproved', 'extra', 'core'):
            old, new = self.pair()
            if change == 'unproved': new.pop('pitch_accent_verification')
            elif change == 'extra': new['public_files']['new/pitch-extra.json'] = {'bytes': 1, 'sha256': 'a' * 64}
            else: new['public_files']['new/entries/1.json']['sha256'] = 'a' * 64
            left, right, _ = comparison.comparison_pair(old, new)
            self.assertNotEqual(left, right)

    def test_changed_proof_cannot_hide_another_file_or_stale_counts(self):
        for change in ('file', 'hash', 'count', 'boolean'):
            old, new = self.pair()
            if change == 'file': new['pitch_accent_verification']['files'] = ['new/entries/1.json']
            elif change == 'hash': new['public_files']['new/pitch-accent.json']['sha256'] = 'a' * 64
            elif change == 'count': new['public_manifest']['pitchAccentPatternCount'] = 3
            else: new['public_manifest']['pitchAccent'] = True
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, 'Pitch accent comparison'):
                comparison.comparison_pair(old, new)


if __name__ == '__main__':
    unittest.main()
