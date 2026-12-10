"""Resealed tampering must fail the independent Japanese source proof."""

import copy
import hashlib
import json
import math
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from benchmarks import japanese_catalog_audit as ja


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode()).hexdigest()


class JapaneseCatalogAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.root = self.work / 'public'
        self.version = 'a' * 20
        self.base = self.root / self.version
        self.source_dir = self.work / 'raw'
        self.source_dir.mkdir()
        self.registry = self.work / 'editorial.json'
        self.registry.write_text('[]')
        self.entry = {
            'id': 1, 'forms': ['開ける', '空ける'], 'readings': ['あける'],
            'pairs': [{'form': '空ける', 'reading': 'あける'},
                      {'form': '開ける', 'reading': 'あける'}],
            'senses': [
                {'id': 1, 'glosses': [{'lang': 'eng', 'text': 'open'}], 'pos': ['v1'],
                 'restrictions': [{'type': 'stagk', 'value': '開ける'}], 'notes': []},
                {'id': 2, 'glosses': [{'lang': 'eng', 'text': 'empty'}], 'pos': [],
                 'restrictions': [{'type': 'stagk', 'value': '空ける'}], 'notes': []},
            ],
        }
        self.other = {'id': 2, 'forms': ['木'], 'readings': ['き'],
                      'pairs': [{'form': '木', 'reading': 'き'}],
                      'senses': [{'id': 1, 'glosses': [{'lang': 'eng', 'text': 'tree'}],
                                  'pos': ['n'], 'restrictions': [], 'notes': []}]}
        self.sources = [self.source('wordnet', 'w1', '1', '開ける', ['v'], ['open']),
                        self.source('verb_handbook', 'h1', '1', '空ける', ['v'], []),
                        self.source('wordnet', 'wrong-pos', '1', '開ける', ['n'], ['open'])]
        self.credits = [{
            'id': identity, 'name': identity, 'version': '1',
            'url': 'https://example.org/source', 'license': 'original license',
            'licenseUrl': 'https://example.org/license',
            'licenseText': identity + ' COMPLETE ORIGINAL LICENSE',
            'attribution': identity + ' ORIGINAL ATTRIBUTION',
            'modifications': 'explicitly recorded extraction',
        } for identity in ('wordnet', 'wordnet_english', 'verb_handbook')]
        self.lock = {'files': []}
        for identity in ('wordnet', 'wordnet_english', 'verb_handbook'):
            path = self.source_dir / (identity + '.bin')
            path.write_bytes((identity + ' pinned original input').encode())
            self.lock['files'].append({'id': identity, 'version': '1', 'filename': path.name,
                                       'url': 'https://example.org/' + path.name,
                                       'bytes': path.stat().st_size,
                                       'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
        for target, value in [('EDITORIAL', self.registry),
                              ('load_sources', lambda directory: (copy.deepcopy(self.sources),
                                                                 copy.deepcopy(self.credits))),
                              ('load_lock', lambda: copy.deepcopy(self.lock))]:
            patcher = patch.object(ja, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.manifest = {
            'version': self.version, 'entries': 2, 'japaneseIndex': 1,
            'japaneseBucketCount': 256,
        }
        self.write('entries/1.json', [self.entry])
        self.write('entries/2.json', [self.other])
        self.definitions = [self.reference(self.sources[0]), self.reference(self.sources[1])]
        self.publish(self.definitions)

    def source(self, source, entry, sense, form, pos, english):
        row = {'source': source, 'sourceEntry': entry, 'sourceSense': sense,
               'text': '元の日本語定義。', 'examples': ['元の教学例文。'],
               'pairs': [{'form': form, 'reading': 'あける'}], 'pos': pos,
               'englishGlosses': english, 'englishDefinitions': []}
        row['sourceHash'] = fingerprint(row)
        return row

    def target_hash(self, number):
        sense = copy.deepcopy(self.entry['senses'][number - 1])
        sense['pos'] = ['v1']  # The second sense inherits the first sense's POS.
        sense['glosses'] = [{'lang': gloss['lang'], 'text': gloss['text'], 'kind': None}
                            for gloss in sense['glosses']]
        return fingerprint({'id': self.entry['id'], 'forms': self.entry['forms'],
                            'readings': self.entry['readings'], 'pairs': self.entry['pairs'],
                            'sense': sense})

    def reference(self, source):
        row = {key: copy.deepcopy(source[key]) for key in (
            'source', 'sourceEntry', 'sourceSense', 'sourceHash', 'text', 'examples', 'pairs')}
        row.update(key=f'{source["source"]}:{source["sourceEntry"]}:{source["sourceSense"]}',
                   status='reference', method='exact_pair_pos', reviewStatus='unreviewed')
        if source['sourceEntry'] == 'w1':
            row.update(status='candidate', method='english_gloss_overlap',
                       candidates=[{'sense': 1, 'sharedGlosses': ['open'],
                                    'targetHash': self.target_hash(1)}])
        return row

    def write(self, name, value):
        path = self.base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')

    def publish(self, definitions):
        definitions = sorted(copy.deepcopy(definitions), key=lambda row: row['key'])
        index = []
        for bucket in range(256):
            rows = [{'id': 1, 'definitions': definitions}] if bucket == 1 and definitions else []
            self.write(f'japanese/entries/{bucket}.json', rows)
            index.append([bucket, len(rows), len(definitions) if rows else 0])
        self.write('japanese/index.json', index)
        self.write('japanese/sources.json', sorted(
            [*self.credits, dict(ja.PROJECT_CREDIT)], key=lambda row: row['id']))
        self.manifest.update(japaneseEntryCount=int(bool(definitions)),
                             japaneseDefinitionCount=len(definitions),
                             japaneseCandidateCount=sum(row['status'] == 'candidate' for row in definitions),
                             japaneseSupplementCount=sum(row['status'] == 'supplement' for row in definitions),
                             japaneseReviewedCount=sum(row['reviewStatus'] == 'reviewed' for row in definitions))

    def inventory(self):
        return {path.relative_to(self.root).as_posix(): {
            'bytes': path.stat().st_size, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
            for path in self.base.rglob('*.json')}

    def audit(self, *, profile=None):
        return ja.audit(self.root, self.manifest, self.inventory(), self.source_dir,
                        **({'profile': profile} if profile is not None else {}))

    def normalized_editorial_fixture(self):
        """Published expectations are authored here, not by the production matcher."""
        self.entry['senses'][0]['glosses'][0]['text'] = '  Ｏｐｅｎ\t'
        self.entry['senses'][1]['glosses'][0]['text'] = '\nempty  '
        self.write('entries/1.json', [self.entry])
        original = self.sources[0]
        original['pairs'] = [{'form': ' 開ける ', 'reading': 'ｱｹﾙ'}]
        original['englishGlosses'] = [' ＯＰＥＮ ', 'open', '\topen\n']
        original['sourceHash'] = fingerprint({key: value for key, value in original.items()
                                              if key != 'sourceHash'})
        candidate = self.reference(original)
        candidate['pairs'] = [{'form': '開ける', 'reading': 'あける'}]
        reviewed_source = self.source('wordnet', 'w2', '1', '空ける', ['v'], [' ＥＭＰＴＹ '])
        reviewed_source['pairs'][0]['reading'] = 'アケル'
        reviewed_source['sourceHash'] = fingerprint({key: value for key, value in reviewed_source.items()
                                                     if key != 'sourceHash'})
        self.sources.append(reviewed_source)
        reviewed = self.reference(reviewed_source)
        reviewed.update(pairs=[{'form': '空ける', 'reading': 'あける'}], status='reviewed',
                        method='human', reviewStatus='reviewed', sense=2,
                        targetHash=self.target_hash(2), reviewer='Reviewer', reviewDate='2026-12-09')
        editorial = {'id': 1, 'key': reviewed['key'], 'sourceHash': reviewed['sourceHash'],
                     'sense': 2, 'targetHash': self.target_hash(2), 'method': 'human',
                     'reviewStatus': 'reviewed', 'reviewer': 'Reviewer', 'reviewDate': '2026-12-09'}
        self.registry.write_text(json.dumps([editorial]), encoding='utf-8')
        self.publish([candidate, self.definitions[1], reviewed])

    def test_complete_source_and_core_proof_has_version_prefixed_files(self):
        proof = self.audit()
        self.assertEqual(proof['file_count'], 258)
        self.assertEqual(proof['core_entries_checked'], 2)
        self.assertEqual(proof['source_records_checked'], 3)
        self.assertEqual(proof['counts'], {'entry': 1, 'definition': 2, 'candidate': 1,
                                          'supplement': 0, 'reviewed': 0})
        self.assertTrue(all(path.startswith(self.version + '/japanese/') for path in proof['files']))
        self.assertEqual(len(proof['raw_source_provenance_sha256']), 64)

    def test_target_hash_is_computed_once_only_for_used_senses(self):
        extra = self.source('wordnet', 'w2', '1', '開ける', ['v'], ['open'])
        self.sources.append(extra)
        reference = self.reference(extra)
        reference.update(status='candidate', method='english_gloss_overlap',
                         candidates=copy.deepcopy(self.definitions[0]['candidates']))
        self.publish([*self.definitions, reference])
        original = ja.digest
        observed = []

        def record(value):
            if isinstance(value, dict) and set(value) == {'id', 'forms', 'readings', 'pairs', 'sense'}:
                observed.append((value['id'], value['sense']['id']))
            return original(value)

        with patch.object(ja, 'digest', record):
            proof = self.audit()
        self.assertEqual(proof['core_entries_checked'], 2)
        self.assertEqual(proof['counts']['candidate'], 2)
        self.assertEqual(observed, [(1, 1)])

    def test_deferred_hash_retains_each_senses_pos_and_pair_restrictions(self):
        entry = copy.deepcopy(self.entry)
        entry['senses'].append({'id': 3, 'glosses': [{'lang': 'eng', 'text': 'opening'}],
                                'pos': ['n'], 'restrictions': [], 'notes': []})
        actual, contexts = ja._contexts(entry)
        self.assertEqual(contexts[1]['pos'], {'v'})
        self.assertEqual(contexts[2]['pos'], {'v'})
        self.assertEqual(contexts[3]['pos'], {'n'})
        self.assertEqual(contexts[1]['pairs'], {('開ける', 'あける')})
        self.assertEqual(contexts[2]['pairs'], {('空ける', 'あける')})
        self.assertEqual(contexts[3]['pairs'], actual)
        self.assertEqual(ja._target_hash(contexts[1]), self.target_hash(1))
        self.assertEqual(ja._target_hash(contexts[2]), self.target_hash(2))
        sense = {**entry['senses'][2], 'glosses': [{'lang': 'eng', 'text': 'opening', 'kind': None}]}
        self.assertEqual(ja._target_hash(contexts[3]), fingerprint({
            'id': entry['id'], 'forms': entry['forms'], 'readings': entry['readings'],
            'pairs': entry['pairs'], 'sense': sense}))

    def test_unused_core_senses_still_reject_required_field_and_scope_errors(self):
        invalid = [
            ('missing glosses', lambda sense: sense.pop('glosses')),
            ('null glosses', lambda sense: sense.update(glosses=None)),
            ('non-object gloss', lambda sense: sense.update(glosses=[None])),
            ('missing language', lambda sense: sense.update(glosses=[{'text': 'tree'}])),
            ('missing non-English text', lambda sense: sense.update(glosses=[{'lang': 'deu'}])),
            ('null English text', lambda sense: sense.update(glosses=[{'lang': 'eng', 'text': None}])),
            ('numeric English text', lambda sense: sense.update(glosses=[{'lang': 'eng', 'text': 7}])),
            ('non-iterable POS', lambda sense: sense.update(pos=7)),
            ('invalid inherited POS tag', lambda sense: sense.update(pos=['n', None])),
            ('non-array restrictions', lambda sense: sense.update(restrictions={'stagk': '木'})),
            ('missing restriction field', lambda sense: sense.update(restrictions=[{'type': 'stagk'}])),
            ('unsupported restriction', lambda sense: sense.update(restrictions=[{'type': 'unknown', 'value': '木'}])),
            ('empty restriction', lambda sense: sense.update(restrictions=[{'type': 'stagr', 'value': ''}])),
        ]
        for label, mutate in invalid:
            with self.subTest(case=label):
                other = copy.deepcopy(self.other)
                mutate(other['senses'][0])
                # Entry 2 has no Japanese source match. Exercise the independent
                # context contract directly as well as the complete audit path.
                with self.assertRaises((ValueError, KeyError, TypeError, AttributeError)):
                    ja._contexts(other)
                self.write('entries/2.json', [other])
                with self.assertRaises((ValueError, KeyError, TypeError, AttributeError)):
                    self.audit()

    def test_unused_non_english_text_and_notes_keep_the_prior_finite_json_domain(self):
        values = [None, True, 7, 1.25, [], {'original': ['木', '\U0001f600', r'\ud800', False]}]
        for text in values:
            with self.subTest(text=text):
                other = copy.deepcopy(self.other)
                other['senses'][0]['glosses'] = [{'lang': 'deu', 'text': text}]
                other['senses'][0]['notes'] = {'original': [None, 3.5, '\U0001f600', r'\udfff']}
                before = copy.deepcopy(other)
                _, contexts = ja._contexts(other)
                expected = {'id': 2, 'forms': ['木'], 'readings': ['き'],
                            'pairs': [{'form': '木', 'reading': 'き'}],
                            'sense': {**other['senses'][0],
                                      'glosses': [{'lang': 'deu', 'text': text, 'kind': None}]}}
                self.assertEqual(ja._target_hash(contexts[1]), fingerprint(expected))
                self.assertEqual(other, before)
                self.write('entries/2.json', [other])
                self.assertEqual(self.audit()['core_entries_checked'], 2)

    def test_nfkc_whitespace_inheritance_and_editorial_proof_matches_frozen_baseline(self):
        self.normalized_editorial_fixture()
        proof = self.audit()
        self.assertEqual(proof['counts'], {'entry': 1, 'definition': 3, 'candidate': 1,
                                          'supplement': 0, 'reviewed': 1})
        # Frozen from the unchanged a106132 audit and this exact authored fixture.
        self.assertEqual(fingerprint(proof),
                         'bb07210c2f3235fd48208ce61eb8f982a0835fd4d515f7d3bfb46fb050b30cae')

    def test_same_length_same_mtime_tampering_is_rejected_after_a_successful_audit(self):
        for relative, before_text, after_text in (
            ('entries/2.json', b'tree', b'reed'),
            ('japanese/entries/1.json', '元'.encode('utf-8'), '別'.encode('utf-8')),
        ):
            with self.subTest(path=relative):
                path = self.base / relative
                raw, metadata = path.read_bytes(), path.stat()
                inventory = self.inventory()
                ja.audit(self.root, self.manifest, inventory, self.source_dir)
                changed = raw.replace(before_text, after_text, 1)
                self.assertNotEqual(changed, raw)
                self.assertEqual(len(changed), len(raw))
                try:
                    path.write_bytes(changed)
                    os.utime(path, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))
                    self.assertEqual(path.stat().st_mtime_ns, metadata.st_mtime_ns)
                    with self.assertRaisesRegex(ValueError, 'sealed inventory'):
                        ja.audit(self.root, self.manifest, inventory, self.source_dir)
                finally:
                    path.write_bytes(raw)
                    os.utime(path, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))

    def test_raw_source_tampering_is_not_cached_between_successive_audits(self):
        self.audit()
        path = self.source_dir / self.lock['files'][0]['filename']
        raw, metadata = path.read_bytes(), path.stat()
        changed = raw.replace(b'pinned', b'edited')
        self.assertEqual(len(changed), len(raw))
        self.assertNotEqual(changed, raw)
        path.write_bytes(changed)
        os.utime(path, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))
        with self.assertRaisesRegex(ValueError, 'raw source provenance changed'):
            self.audit()

    def test_source_derivations_are_local_to_each_audit_and_do_not_mutate_inputs(self):
        source_path = self.source_dir / self.lock['files'][0]['filename']
        source_raw, source_stat = source_path.read_bytes(), source_path.stat()
        original_lock = copy.deepcopy(self.lock)
        for field, value in (
            ('englishGlosses', ['unfasten']),
            ('pos', ['n']),
            ('pairs', [{'form': '木', 'reading': 'き'}]),
        ):
            with self.subTest(field=field):
                self.lock = copy.deepcopy(original_lock)
                source_path.write_bytes(source_raw)
                self.publish(self.definitions)
                records, credits = copy.deepcopy(self.sources), copy.deepcopy(self.credits)
                original_records, original_credits = copy.deepcopy(records), copy.deepcopy(credits)
                raw_files = {p.name: p.read_bytes() for p in self.source_dir.iterdir()}
                with patch.object(ja, 'load_sources', return_value=(records, credits)) as loader:
                    first = self.audit()
                    self.assertEqual(records, original_records)
                    self.assertEqual(credits, original_credits)
                    self.assertEqual({p.name: p.read_bytes() for p in self.source_dir.iterdir()}, raw_files)
                    records[0][field] = copy.deepcopy(value)
                    records[0]['sourceHash'] = fingerprint({key: item for key, item in records[0].items()
                                                          if key != 'sourceHash'})
                    source_path.write_bytes(source_raw.replace(b'pinned', b'edited'))
                    os.utime(source_path, ns=(source_stat.st_atime_ns, source_stat.st_mtime_ns))
                    self.lock['files'][0]['sha256'] = hashlib.sha256(source_path.read_bytes()).hexdigest()
                    if field == 'englishGlosses':
                        rows = copy.deepcopy(self.definitions)
                        rows[0].pop('candidates')
                        rows[0].update(sourceHash=records[0]['sourceHash'], status='reference', method='exact_pair_pos')
                    else:
                        rows = [self.definitions[1]]
                    self.publish(rows)
                    changed_records = copy.deepcopy(records)
                    changed_files = {p.name: p.read_bytes() for p in self.source_dir.iterdir()}
                    second = self.audit()
                    self.assertEqual(loader.call_count, 2)
                    self.assertEqual(records, changed_records)
                    self.assertEqual(credits, original_credits)
                    self.assertEqual({p.name: p.read_bytes() for p in self.source_dir.iterdir()}, changed_files)
                self.assertEqual(first['counts']['candidate'], 1)
                self.assertEqual(second['counts']['candidate'], 0)
                self.assertNotEqual(second['source_records_sha256'], first['source_records_sha256'])
                self.assertNotEqual(second['raw_source_provenance_sha256'], first['raw_source_provenance_sha256'])

    def test_shared_source_derivations_preserve_per_entry_candidate_scope(self):
        second_entry = copy.deepcopy(self.entry)
        second_entry['id'] = 2
        second_entry['senses'][0]['glosses'][0]['text'] = 'unfasten'
        self.write('entries/2.json', [second_entry])
        second_definitions = copy.deepcopy(self.definitions)
        second_definitions[0].pop('candidates')
        second_definitions[0].update(status='reference', method='exact_pair_pos')
        self.write('japanese/entries/2.json', [{'id': 2, 'definitions':
                                               sorted(second_definitions, key=lambda row: row['key'])}])
        index = json.loads((self.base / 'japanese/index.json').read_text())
        index[2] = [2, 1, 2]
        self.write('japanese/index.json', index)
        self.manifest.update(japaneseEntryCount=2, japaneseDefinitionCount=4)
        original = copy.deepcopy(self.sources)
        with patch.object(ja, 'load_sources', return_value=(self.sources, self.credits)):
            proof = self.audit()
        self.assertEqual(proof['counts'], {'entry': 2, 'definition': 4, 'candidate': 1,
                                          'supplement': 0, 'reviewed': 0})
        self.assertEqual(self.sources, original)

    def test_profile_is_separate_from_proof_and_has_disjoint_finite_phase_timings(self):
        with patch.object(ja.time, 'perf_counter', side_effect=AssertionError('unexpected diagnostic clock')):
            plain = self.audit()
        profile = {'stale': 'prior diagnostic'}
        profiled = self.audit(profile=profile)
        self.assertEqual(ja.encode(profiled), ja.encode(plain))
        self.assertEqual(set(profile), {'schema', 'phases_seconds', 'counters', 'total_seconds'})
        self.assertEqual(profile['schema'], 1)
        self.assertEqual(set(profile['phases_seconds']), set(ja.PROFILE_PHASES))
        self.assertEqual(set(profile['counters']), set(ja.PROFILE_COUNTERS))
        self.assertTrue(all(type(value) is float and math.isfinite(value) and value >= 0
                            for value in profile['phases_seconds'].values()))
        self.assertTrue(all(type(value) is int and value >= 0 for value in profile['counters'].values()))
        self.assertTrue(math.isfinite(profile['total_seconds']) and profile['total_seconds'] > 0)
        self.assertAlmostEqual(sum(profile['phases_seconds'].values()), profile['total_seconds'], places=8)
        counters = profile['counters']
        self.assertEqual({key: counters[key] for key in ('core_entries', 'core_senses', 'source_records',
                                                        'core_files_read', 'japanese_buckets')},
                         {'core_entries': 2, 'core_senses': 3, 'source_records': 3,
                          'core_files_read': 2, 'japanese_buckets': 256})
        self.assertEqual(counters['target_projection_computations'], 1)
        self.assertLessEqual(counters['source_pos_computations'], 3)
        self.assertLessEqual(counters['source_english_computations'], 3)
        self.assertLessEqual(counters['target_english_computations'], 2)

    def test_failed_audit_clears_a_previously_successful_profile(self):
        profile = {}
        self.audit(profile=profile)
        self.assertIn('total_seconds', profile)
        path = self.source_dir / self.lock['files'][0]['filename']
        path.write_bytes(b'x' * path.stat().st_size)
        with self.assertRaisesRegex(ValueError, 'raw source provenance changed'):
            self.audit(profile=profile)
        self.assertEqual(profile, {})

    def test_legacy_no_extension_profile_has_no_source_or_reconstruction_work(self):
        root = self.work / 'legacy'
        (root / self.version).mkdir(parents=True)
        manifest = {'version': self.version, 'entries': 2}
        profile = {}
        proof = ja.audit(root, manifest, {}, self.source_dir, profile=profile)
        self.assertEqual(proof, {'files': [], 'file_count': 0, 'counts': {},
                                 'raw_source_provenance_sha256': None})
        self.assertEqual(set(profile['counters']), set(ja.PROFILE_COUNTERS))
        self.assertTrue(all(value == 0 for value in profile['counters'].values()))
        self.assertTrue(all(value == 0 for key, value in profile['phases_seconds'].items()
                            if key not in {'input_file_proof', 'orchestration'}))
        self.assertAlmostEqual(sum(profile['phases_seconds'].values()), profile['total_seconds'], places=8)

    def test_nonfinite_json_in_an_unused_core_sense_is_rejected(self):
        other = copy.deepcopy(self.other)
        other['senses'][0]['notes'] = ['NUMBER_PLACEHOLDER']
        raw = json.dumps([other], ensure_ascii=False)
        for token in ('NaN', 'Infinity', '-Infinity', '1e999', '-1e999'):
            with self.subTest(token=token):
                (self.base / 'entries/2.json').write_text(
                    raw.replace('"NUMBER_PLACEHOLDER"', token), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'non-finite JSON number'):
                    self.audit()

    def test_lone_surrogate_in_unused_core_keys_and_values_is_rejected(self):
        for notes in (['\ud800'], ['\udfff'], [{'\ud800': 'value'}], [{'\udfff': 'value'}]):
            with self.subTest(notes=repr(notes)):
                other = copy.deepcopy(self.other)
                other['senses'][0]['notes'] = notes
                (self.base / 'entries/2.json').write_text(
                    json.dumps([other], ensure_ascii=True), encoding='utf-8')
                with self.assertRaises(UnicodeEncodeError):
                    self.audit()

    def test_valid_surrogate_pairs_and_literal_backslash_u_remain_valid(self):
        other = copy.deepcopy(self.other)
        other['senses'][0]['notes'] = ['\U0001f600', r'\ud800', {'\U0001f600': r'\udfff'}]
        path = self.base / 'entries/2.json'
        path.write_text(json.dumps([other], ensure_ascii=True), encoding='utf-8')
        self.assertEqual(ja.read(path), [other])
        self.assertEqual(self.audit()['core_entries_checked'], 2)

    def test_verified_read_preserves_strict_json_and_unicode_behavior(self):
        path = self.work / 'reader.json'
        valid = [b'[\r\n1,\rtrue,\n1.0]',
                 '["木", "😀", "\\\\ud800"]'.encode('utf-8'),
                 b'["\\ud83d\\ude00", {"\\ud83d\\ude00":"\\\\udfff"}]']
        invalid = [b'\xef\xbb\xbf[]', b'["\xff"]', b'[\r\n1,\r]',
                   b'[NaN]', b'[Infinity]', b'[-Infinity]', b'[1e999]', b'[-1e999]',
                   b'["\\ud800"]', b'[{"\\udfff":"value"}]']
        for raw in valid + invalid:
            with self.subTest(raw=raw):
                path.write_bytes(raw)
                proof = {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
                if raw in valid:
                    self.assertEqual(ja.read(path, expected=proof), ja.read(path))
                else:
                    try:
                        ja.read(path)
                    except (ValueError, UnicodeError) as original:
                        with self.assertRaises(type(original)) as observed:
                            ja.read(path, expected=proof)
                        self.assertEqual(observed.exception.args, original.args)
                    else:
                        self.fail('malformed input unexpectedly passed the strict reader')

    def test_verified_read_rechecks_changed_bytes_types_and_symlinks(self):
        path = self.work / 'reader.json'
        raw = b'[1]'
        path.write_bytes(raw)
        proof = {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
        self.assertEqual(ja.read(path, expected=proof), [1])
        path.write_bytes(b'[2]')
        with self.assertRaisesRegex(ValueError, 'sealed inventory'):
            ja.read(path, expected=proof)
        path.write_bytes(raw)
        with self.assertRaisesRegex(ValueError, 'sealed inventory'):
            ja.read(path, expected={**proof, 'bytes': float(len(raw))})
        target = self.work / 'same-bytes.json'
        target.write_bytes(raw)
        path.unlink()
        path.symlink_to(target)
        with self.assertRaisesRegex(ValueError, 'invalid audit input file'):
            ja.read(path, expected=proof)

    def test_null_core_inventory_proof_cannot_bypass_reverification(self):
        self.assertEqual(self.audit()['core_entries_checked'], 2)
        inventory = self.inventory()
        inventory[self.version + '/entries/2.json'] = None
        with self.assertRaisesRegex(ValueError, 'core bytes differ from sealed inventory'):
            ja.audit(self.root, self.manifest, inventory, self.source_dir)

    def test_canonical_comparison_preserves_json_types_and_rejects_nonfinite_values(self):
        self.assertFalse(ja.same({'value': True}, {'value': 1}))
        self.assertFalse(ja.same({'value': 1}, {'value': 1.0}))
        self.assertTrue(ja.same({'値': '木', 'number': -0.0}, {'number': -0.0, '値': '木'}))
        for value in (float('nan'), float('inf'), -float('inf')):
            with self.subTest(value=value), self.assertRaises(ValueError):
                ja.encode({'value': value})

    def test_resealed_source_text_examples_and_hash_changes_are_rejected(self):
        for field, value in [('text', '伪造的定义。'), ('examples', ['伪造的例句。']),
                             ('sourceHash', 'f' * 64)]:
            with self.subTest(field=field):
                rows = copy.deepcopy(self.definitions)
                rows[0][field] = value
                self.publish(rows)
                with self.assertRaisesRegex(ValueError, 'source text, examples, scope or candidate'):
                    self.audit()

    def test_resealed_omitted_source_or_entire_entry_cannot_pass_counts(self):
        for rows in ([self.definitions[0]], []):
            with self.subTest(definitions=len(rows)):
                self.publish(rows)
                with self.assertRaisesRegex(ValueError, 'coverage missing or extra'):
                    self.audit()

    def test_reference_scope_cannot_move_to_another_actual_target_pair(self):
        rows = copy.deepcopy(self.definitions)
        rows[1]['pairs'] = [{'form': '開ける', 'reading': 'あける'}]
        self.publish(rows)
        # The forged pair is a real core pair allowed by a different sense;
        # generic structural validation cannot prove the original source scope.
        with self.assertRaisesRegex(ValueError, 'source text, examples, scope or candidate'):
            self.audit()

    def test_extra_source_with_incompatible_pos_is_rejected(self):
        extra = self.reference(self.sources[2])
        self.publish([*self.definitions, extra])
        with self.assertRaisesRegex(ValueError, 'coverage missing or extra'):
            self.audit()

    def test_english_definition_does_not_authorize_whole_lemma_candidate(self):
        self.sources[0]['englishGlosses'] = ['unfasten']
        self.sources[0]['englishDefinitions'] = ['open']
        self.sources[0]['sourceHash'] = fingerprint({key: value for key, value in self.sources[0].items()
                                                   if key != 'sourceHash'})
        rows = copy.deepcopy(self.definitions)
        rows[0]['sourceHash'] = self.sources[0]['sourceHash']
        self.publish(rows)
        with self.assertRaisesRegex(ValueError, 'source text, examples, scope or candidate'):
            self.audit()

    def test_resealed_complete_license_or_attribution_change_is_rejected(self):
        for field in ('licenseText', 'attribution'):
            self.publish(self.definitions)
            credits = json.loads((self.base / 'japanese/sources.json').read_text())
            credits[0][field] = 'Different but structurally valid content'
            self.write('japanese/sources.json', credits)
            with self.assertRaisesRegex(ValueError, 'credits or complete license'):
                self.audit()

    def test_reviewed_source_requires_the_repository_editorial_record(self):
        rows = copy.deepcopy(self.definitions)
        rows[0].pop('candidates')
        rows[0].update(status='reviewed', method='human', reviewStatus='reviewed',
                       reviewer='Reviewer', reviewDate='2026-12-09', sense=1,
                       targetHash=self.target_hash(1))
        self.publish(rows)
        with self.assertRaisesRegex(ValueError, 'source text, examples, scope or candidate'):
            self.audit()
        editorial = {'id': 1, 'key': rows[0]['key'], 'sourceHash': rows[0]['sourceHash'],
                     'sense': 1, 'targetHash': self.target_hash(1), 'method': 'human',
                     'reviewStatus': 'reviewed', 'reviewer': 'Reviewer', 'reviewDate': '2026-12-09'}
        self.registry.write_text(json.dumps([editorial]))
        self.assertEqual(self.audit()['counts']['reviewed'], 1)
        editorial['sourceHash'] = 'c' * 64
        self.registry.write_text(json.dumps([editorial]))
        with self.assertRaisesRegex(ValueError, 'fingerprint changed'):
            self.audit()

    def test_supplement_requires_exact_committed_text_and_target_fingerprint(self):
        edit = {'id': 1, 'sense': 2, 'targetHash': self.target_hash(2),
                'text': '独自に書いた説明。', 'examples': [],
                'method': 'ai_assisted', 'reviewStatus': 'unreviewed'}
        source = {'source': 'jmdict_ja_supplement', 'sourceEntry': '1', 'sourceSense': '2',
                  'targetHash': edit['targetHash'], 'text': edit['text'],
                  'examples': [], 'method': edit['method']}
        row = {**source, 'key': 'jmdict_ja_supplement:1:2', 'sourceHash': fingerprint(source),
               'pairs': [{'form': '空ける', 'reading': 'あける'}], 'status': 'supplement',
               'sense': 2, 'reviewStatus': 'unreviewed'}
        self.publish([*self.definitions, row])
        with self.assertRaisesRegex(ValueError, 'coverage missing or extra'):
            self.audit()
        self.registry.write_text(json.dumps([edit]))
        self.assertEqual(self.audit()['counts']['supplement'], 1)
        edit['text'] = '登録内容を変えた。'
        self.registry.write_text(json.dumps([edit]))
        with self.assertRaisesRegex(ValueError, 'source text, examples, scope or candidate'):
            self.audit()
        edit['targetHash'] = 'e' * 64
        self.registry.write_text(json.dumps([edit]))
        with self.assertRaisesRegex(ValueError, 'target fingerprint changed'):
            self.audit()

    def test_missing_and_extra_files_and_unregistered_extension_are_rejected(self):
        inventory = self.inventory()
        inventory.pop(self.version + '/japanese/entries/255.json')
        with self.assertRaisesRegex(ValueError, 'missing or extra Japanese files'):
            ja.audit(self.root, self.manifest, inventory, self.source_dir)
        self.write('japanese/unknown.json', [])
        with self.assertRaisesRegex(ValueError, 'missing or extra Japanese files'):
            self.audit()
        legacy = {'version': self.version, 'entries': 2}
        with self.assertRaisesRegex(ValueError, 'unregistered'):
            ja.audit(self.root, legacy, self.inventory(), self.source_dir)

    def test_raw_provenance_and_inventory_json_types_cannot_be_substituted(self):
        path = self.source_dir / self.lock['files'][0]['filename']
        path.write_bytes(b'x' * path.stat().st_size)
        with self.assertRaisesRegex(ValueError, 'raw source provenance changed'):
            self.audit()
        inventory = self.inventory()
        name = self.version + '/japanese/index.json'
        inventory[name]['bytes'] = float(inventory[name]['bytes'])
        with self.assertRaisesRegex(ValueError, 'sealed inventory'):
            ja.audit(self.root, self.manifest, inventory, self.source_dir)

    def test_core_target_hash_and_complete_core_coverage_are_checked(self):
        rows = copy.deepcopy(self.definitions)
        rows[0]['candidates'][0]['targetHash'] = 'd' * 64
        self.publish(rows)
        with self.assertRaisesRegex(ValueError, 'target fingerprint'):
            self.audit()
        self.publish(self.definitions)
        self.manifest['entries'] = 3
        with self.assertRaisesRegex(ValueError, 'complete public core'):
            self.audit()


if __name__ == '__main__':
    unittest.main()
