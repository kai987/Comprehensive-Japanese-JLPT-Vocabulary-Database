import gzip
import json
import sqlite3
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from scripts import japanese_layer as ja, japanese_review as review, vocab
from scripts.catalog_common import base_entry


def sense(no=1, text='shared meaning', pos=None, restrictions=None):
    return {'id': no, 'glosses': [{'lang': 'eng', 'text': text, 'kind': None}],
            'pos': ['n'] if pos is None else pos, 'restrictions': restrictions or [], 'notes': []}


def entry():
    return {'id': 1, 'forms': ['甲', '乙'], 'readings': ['こう', 'おつ'],
            'pairs': [{'form': '乙', 'reading': 'おつ'}, {'form': '甲', 'reading': 'こう'}],
            'senses': [sense()]}


def source(**changes):
    row = {'source': 'wordnet', 'sourceEntry': 'wnja-n-test', 'sourceSense': 'wnja-test-synset',
           'text': '説明の例。', 'examples': ['これは出典にある例文です。'],
           'pairs': [{'form': '甲', 'reading': 'こう'}], 'pos': ['n'],
           'englishGlosses': ['shared meaning'], 'englishDefinitions': ['An English source definition.']}
    row.update(changes)
    row['sourceHash'] = ja.digest(row)
    return row


def match(target, rows):
    return ja.match_entry(target, rows, ja._source_records(rows))


def credits():
    return [dict(ja.SUPPLEMENT_CREDIT, id=key, name=key)
            for key in ('wordnet', 'wordnet_english', 'verb_handbook')]


class JapaneseMatchingTests(unittest.TestCase):
    def test_normalized_pair_preserves_actual_pair_and_pos(self):
        target = entry()
        rows = match(target, [source(pairs=[{'form': '甲', 'reading': 'コウ'}])])
        self.assertEqual(rows[0]['pairs'], [{'form': '甲', 'reading': 'こう'}])
        self.assertEqual(rows[0]['status'], 'candidate')
        self.assertEqual(rows[0]['reviewStatus'], 'unreviewed')
        self.assertNotIn('sense', rows[0])
        self.assertEqual(match(target, [source(pos=['v'])]), [])
        self.assertEqual(match(target, [source(pairs=[{'form': '甲', 'reading': 'おつ'}])]), [])
        self.assertEqual(match(target, [source(pairs=[])]), [])

    def test_multiple_target_senses_remain_candidates_in_one_record(self):
        target = entry()
        target['senses'].append(sense(2))
        rows = match(target, [source()])
        self.assertEqual(len(rows), 1)
        self.assertEqual([c['sense'] for c in rows[0]['candidates']], [1, 2])
        self.assertNotIn('targetHash', rows[0])
        ja.validate_definition(rows[0], target)

    def test_english_token_overlap_and_definitions_are_not_evidence(self):
        target = entry()
        for record in (source(englishGlosses=['a shared meaning']),
                       source(englishGlosses=['shared'], englishDefinitions=['shared meaning']),
                       source(englishGlosses=[])):
            with self.subTest(record=record['englishGlosses']):
                row = match(target, [record])[0]
                self.assertEqual(row['status'], 'reference')
                self.assertNotIn('candidates', row)
        row = match(target, [source(englishGlosses=['  SHARED\tMEANING  '])])[0]
        self.assertEqual(row['candidates'][0]['sharedGlosses'], ['shared meaning'])

    def test_stagk_stagr_and_multiple_pair_scope(self):
        target = entry()
        target['senses'] = [sense(1, restrictions=[{'type': 'stagk', 'value': '乙'}])]
        self.assertEqual(match(target, [source()]), [])
        target['senses'] = [sense(1, restrictions=[{'type': 'stagr', 'value': 'おつ'}])]
        self.assertEqual(match(target, [source()]), [])
        target['senses'] = [sense(1, restrictions=[{'type': 'stagk', 'value': '甲'}]),
                            sense(2, 'different', restrictions=[{'type': 'stagk', 'value': '乙'}])]
        row = match(target, [source(pairs=target['pairs'])])[0]
        self.assertEqual(row['status'], 'reference')
        self.assertEqual(row['pairs'], target['pairs'])
        # The one-gloss candidate may not borrow the other spelling's scope.
        row = match(target, [source()])[0]
        self.assertEqual([c['sense'] for c in row['candidates']], [1])
        ja.validate_definition(row, target)

    def test_source_fingerprint_and_identity_fail_closed(self):
        row = source()
        row['text'] = 'changed'
        with self.assertRaisesRegex(ValueError, 'fingerprint'):
            ja._source_records([row])
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            ja._source_records([source(), source()])

    def test_target_hash_covers_exact_context_and_inherited_pos(self):
        target = entry()
        target['senses'].append(sense(2, pos=[]))
        projection = ja.source_projection(target, target['senses'][1])
        self.assertEqual(projection['sense']['pos'], ['n'])
        baseline = ja.source_hash(target, target['senses'][0])
        edits = [lambda e: e['forms'].append('丙'),
                 lambda e: e['readings'].append('へい'),
                 lambda e: e['pairs'].append({'form': '丙', 'reading': 'へい'}),
                 lambda e: e['senses'][0]['glosses'][0].update(text='changed'),
                 lambda e: e['senses'][0]['glosses'][0].update(kind='literal'),
                 lambda e: e['senses'][0].update(pos=['v1']),
                 lambda e: e['senses'][0]['restrictions'].append({'type': 'stagk', 'value': '甲'}),
                 lambda e: e['senses'][0]['notes'].append('changed')]
        for edit in edits:
            changed = deepcopy(target)
            edit(changed)
            self.assertNotEqual(ja.source_hash(changed, changed['senses'][0]), baseline)
        target['translations'] = [{'glosses': ['unrelated']}]
        self.assertEqual(ja.source_hash(target, target['senses'][0]), baseline)
        target['pairs'].reverse()
        self.assertEqual(ja.source_hash(target, target['senses'][0]), baseline)

    def test_candidate_tampering_rejected(self):
        target = entry()
        valid = match(target, [source()])[0]
        changes = [lambda r: r.update(reviewStatus='reviewed'),
                   lambda r: r.update(sense=1),
                   lambda r: r['candidates'][0].update(targetHash='0' * 64),
                   lambda r: r['candidates'][0].update(sharedGlosses=['invented']),
                   lambda r: r['candidates'].append(deepcopy(r['candidates'][0])),
                   lambda r: r.update(pairs=[{'form': '甲', 'reading': 'おつ'}]),
                   lambda r: r.update(key='invented'),
                   lambda r: r.update(unexpected=True)]
        for change in changes:
            row = deepcopy(valid)
            change(row)
            with self.assertRaises(ValueError):
                ja.validate_definition(row, target)
        restricted = deepcopy(target)
        restricted['senses'][0]['restrictions'] = [{'type': 'stagk', 'value': '乙'}]
        valid['candidates'][0]['targetHash'] = ja.source_hash(restricted, restricted['senses'][0])
        with self.assertRaisesRegex(ValueError, 'pairs|restrictions'):
            ja.validate_definition(valid, restricted)

    def test_editorial_defaults_fingerprints_and_real_human_review(self):
        target = entry()
        draft = {'id': 1, 'sense': 1, 'targetHash': ja.source_hash(target, target['senses'][0]), 'text': '新しく書いた説明。'}
        edit = ja.validate_editorial([draft])[0]
        self.assertEqual((edit['method'], edit['reviewStatus']), ('ai_assisted', 'unreviewed'))
        row = ja.apply_editorial(target, [], [edit])[0]
        self.assertEqual(row['status'], 'supplement')
        ja.validate_definition(row, target)
        row['text'] = '改変'
        with self.assertRaisesRegex(ValueError, 'fingerprint'):
            ja.validate_definition(row, target)
        for changes in ({'reviewStatus': 'reviewed'},
                        {'reviewStatus': 'reviewed', 'reviewer': 'Reviewer', 'reviewDate': '2026-02-30'},
                        {'reviewer': 'Reviewer'}, {'targetHash': '0' * 64}):
            with self.assertRaises(ValueError):
                records = ja.validate_editorial([{**draft, **changes}])
                ja.apply_editorial(target, [], records)
        approved = ja.validate_editorial([{**draft, 'reviewStatus': 'reviewed', 'reviewer': 'Human tester', 'reviewDate': '2026-12-09'}])
        row = ja.apply_editorial(target, [], approved)[0]
        self.assertEqual(row['status'], 'supplement')
        ja.validate_definition(row, target)

    def test_human_source_alignment_keeps_source_hash_and_checks_scope(self):
        target = entry()
        definitions = match(target, [source()])
        original = definitions[0]
        edit = {'id': 1, 'key': original['key'], 'sourceHash': original['sourceHash'],
                'sense': 1, 'targetHash': ja.source_hash(target, target['senses'][0]),
                'method': 'human', 'reviewStatus': 'reviewed', 'reviewer': 'Human tester', 'reviewDate': '2026-12-09'}
        row = ja.apply_editorial(target, definitions, ja.validate_editorial([edit]), {original['key']: {'n'}})[0]
        self.assertEqual(row['sourceHash'], original['sourceHash'])
        self.assertEqual(row['status'], 'reviewed')
        self.assertNotIn('candidates', row)
        ja.validate_definition(row, target)
        with self.assertRaisesRegex(ValueError, 'POS'):
            ja.apply_editorial(target, definitions, [edit], {original['key']: {'v'}})
        with self.assertRaisesRegex(ValueError, 'source changed'):
            ja.apply_editorial(target, definitions, [{**edit, 'sourceHash': '0' * 64}])

    def test_matching_reuses_target_work_across_sources_and_editorial(self):
        target = entry()
        target['senses'].append(sense(2, pos=[], restrictions=[{'type': 'stagk', 'value': '甲'}]))
        sources = [source(sourceEntry='first'), source(sourceEntry='second')]
        index = ja._source_records(sources)
        expected_hashes = [ja.source_hash(target, value) for value in target['senses']]
        expected_candidates = [
            {'sense': number, 'sharedGlosses': ['shared meaning'], 'targetHash': value}
            for number, value in enumerate(expected_hashes, 1)]
        edit = ja.validate_editorial([{'id': target['id'], 'sense': 2,
                                      'targetHash': expected_hashes[1], 'text': '追加の説明。'}])
        original_target, original_sources = deepcopy(target), deepcopy(sources)
        context = ja._MatchingContext(target)
        with patch.object(ja, 'source_hash', wraps=ja.source_hash) as hashes, \
                patch.object(ja, 'english_glosses', wraps=ja.english_glosses) as glosses, \
                patch.object(ja, 'sense_pairs', wraps=ja.sense_pairs) as restrictions:
            definitions = ja.match_entry(target, sources, index, _context=context)
            published = ja.apply_editorial(target, definitions, edit, _context=context)
        self.assertEqual([row['candidates'] for row in definitions], [expected_candidates] * 2)
        self.assertEqual((hashes.call_count, glosses.call_count, restrictions.call_count), (2, 2, 2))
        self.assertEqual([row['key'] for row in published], sorted(row['key'] for row in published))
        self.assertEqual(next(row['targetHash'] for row in published if row['status'] == 'supplement'),
                         expected_hashes[1])
        self.assertEqual(target, original_target)
        self.assertEqual(sources, original_sources)
        for row in published:
            ja.validate_definition(row, target)

    def test_matching_context_does_not_escape_a_call_or_reuse_changed_ids(self):
        target = entry()
        source_rows = [source(sourceEntry='first'), source(sourceEntry='second')]
        first = match(target, source_rows)
        target['senses'][0]['notes'].append('changed context')
        changed = match(target, source_rows)
        self.assertNotEqual(first[0]['candidates'][0]['targetHash'], changed[0]['candidates'][0]['targetHash'])
        target['id'] = 2
        changed_id = match(target, source_rows)
        self.assertNotEqual(changed[0]['candidates'][0]['targetHash'], changed_id[0]['candidates'][0]['targetHash'])
        target['senses'][0]['glosses'][0]['text'] = 'different meaning'
        self.assertEqual([row['status'] for row in match(target, source_rows)], ['reference', 'reference'])
        target['senses'][0]['pos'] = ['v1']
        self.assertEqual(match(target, source_rows), [])

    def test_unmatched_sense_restrictions_and_field_failures_remain_eager(self):
        for missing in ('unmatched', 'wrong-pos'):
            with self.subTest(case=missing):
                target = entry()
                target['senses'].append(sense(2, restrictions=[{'type': 'bad', 'value': '甲'}]))
                record = source(pairs=[] if missing == 'unmatched' else [{'form': '甲', 'reading': 'こう'}],
                                pos=['v'] if missing == 'wrong-pos' else ['n'])
                with self.assertRaisesRegex(ValueError, 'target restrictions'):
                    match(target, [record])
        target = entry()
        del target['senses'][0]['id']
        with self.assertRaises(KeyError):
            match(target, [source(pairs=[])])
        target = entry()
        del target['forms']
        with self.assertRaises(KeyError):
            match(target, [source(sourceEntry='first'), source(sourceEntry='second')])

    def test_distinct_sense_objects_are_not_conflated_by_numeric_id(self):
        target = entry()
        target['senses'] = [sense(1, 'alpha'), sense(1, 'beta')]
        record = source(englishGlosses=['alpha', 'beta'])
        candidates = match(target, [record])[0]['candidates']
        self.assertEqual(candidates, [
            {'sense': 1, 'sharedGlosses': [text], 'targetHash': ja.source_hash(target, value)}
            for text, value in zip(('alpha', 'beta'), target['senses'])])
        self.assertNotEqual(candidates[0]['targetHash'], candidates[1]['targetHash'])

    def test_empty_sense_list_keeps_source_fields_unread(self):
        target = entry()
        target['senses'] = []
        self.assertEqual(ja.match_entry(target, [{}], {('甲', 'こう'): [0]}), [])

    def test_context_cannot_be_used_for_another_entry(self):
        target = entry()
        context = ja._MatchingContext(target)
        with self.assertRaisesRegex(ValueError, 'another entry'):
            ja.match_entry(deepcopy(target), [], {}, _context=context)
        with self.assertRaisesRegex(ValueError, 'another entry'):
            ja.apply_editorial(deepcopy(target), [], [], _context=context)

    def test_private_coverage_separates_sources_and_no_reading_upper_bound(self):
        records = [source(), source(source='verb_handbook', sourceEntry='handbook-test', sourceSense='1'),
                   source(sourceEntry='unreadable', sourceSense='2', pairs=[])]
        forms = {f'{r["source"]}:{r["sourceEntry"]}:{r["sourceSense"]}': ['乙'] if r['sourceEntry'] == 'unreadable' else ['甲']
                 for r in records}
        samples = [dict(word_id='private-one', lemma='甲', reading_hiragana='こう', primary_pos='名词', sample_A='1', sample_B='1', sample_C='1'),
                   dict(word_id='private-two', lemma='乙', reading_hiragana='おつ', primary_pos='动词', sample_A='0', sample_B='0', sample_C='1')]
        private = review.source_coverage(records, forms, samples)
        report = review.coverage_aggregates(private, 'source')
        exact = report['groups']['C']['exact_pair']
        upper = report['groups']['C']['form_only_upper_bound']
        self.assertEqual((exact['covered'], exact['both'], exact['missing']), (1, 1, 1))
        self.assertEqual((upper['covered'], upper['onlyWordNet']), (2, 1))
        self.assertEqual(report['groups']['A']['exact_pair']['total'], 1)
        self.assertEqual(report['bySamplePrimaryPos']['C']['动词']['exact_pair']['covered'], 0)
        self.assertNotIn('private-one', json.dumps(report))
        self.assertNotIn('private-two', json.dumps(report))


class JapaneseLayerIntegrationTests(unittest.TestCase):
    XML = '''<JMdict version="1.10" created="2026-12-07"><entry><ent_seq>1</ent_seq><k_ele><keb>甲</keb></k_ele><r_ele><reb>こう</reb></r_ele><sense><pos>n</pos><gloss>shared meaning</gloss></sense><sense><gloss>other meaning</gloss></sense></entry></JMdict>'''

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.catalog = self.path / 'catalog'
        self.root = self.catalog / ('a' * 20)
        (self.root / 'entries').mkdir(parents=True)
        raw, self.master = self.path / 'source.gz', self.path / 'master.sqlite'
        with gzip.open(raw, 'wb') as stream:
            stream.write(self.XML.encode())
        vocab.build(raw, self.master, 1)
        with sqlite3.connect(self.master) as db:
            self.entry = base_entry(db, 1)
        (self.root / 'entries/1.json').write_text(json.dumps([self.entry]), encoding='utf-8')
        self.editorial = self.path / 'editorial.json'
        self.draft = {'id': 1, 'sense': 2, 'targetHash': ja.source_hash(self.entry, self.entry['senses'][1]),
                      'text': '独自に書いた説明。'}
        self.editorial.write_text(json.dumps([self.draft]), encoding='utf-8')
        with patch('scripts.japanese_sources.load_sources', return_value=([source()], credits())):
            self.manifest = {'version': 'a' * 20, 'snapshot': 'f' * 64,
                             **ja.write_layer(self.master, self.root, self.path, editorial_path=self.editorial)}
        (self.catalog / 'manifest.json').write_text(json.dumps(self.manifest), encoding='utf-8')

    def test_full_bucket_contract_and_independent_target_reads(self):
        self.assertEqual(len(ja.FILES), 258)
        self.assertTrue(all((self.root / p).is_file() for p in ja.FILES))
        expected = {'entry': 1, 'definition': 2, 'candidate': 1, 'supplement': 1, 'reviewed': 0}
        self.assertEqual(ja.validate_layer(self.root, self.manifest), expected)
        self.assertEqual(ja.validate_layer(self.root, self.manifest, {1: self.entry}), expected)
        changed = {**self.manifest, 'japaneseIndex': True}
        with self.assertRaises(ValueError):
            ja.validate_layer(self.root, changed)
        changed = {**self.manifest, 'japaneseCandidateCount': 0}
        with self.assertRaisesRegex(ValueError, 'counts'):
            ja.validate_layer(self.root, changed)

    def test_bucket_id_and_counts_cannot_be_forged(self):
        p = self.root / 'japanese/entries/1.json'
        rows = json.loads(p.read_text())
        rows[0]['id'] = 257
        p.write_text(json.dumps(rows), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'target missing'):
            ja.validate_layer(self.root, self.manifest)

    def test_changed_core_context_invalidates_published_candidate(self):
        self.entry['senses'][0]['notes'].append('new usage restriction')
        p = self.root / 'entries/1.json'
        p.write_text(json.dumps([self.entry]), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'fingerprint'):
            ja.validate_layer(self.root, self.manifest)

    def test_scope_reuse_is_local_to_one_pass_and_does_not_mutate_entries(self):
        before = deepcopy(self.entry)
        targets = {1: self.entry}
        ja.validate_layer(self.root, self.manifest, targets)
        self.assertEqual(self.entry, before)
        # Reuse the exact object and ID after changing its inherited POS.
        # A process-level cache keyed by identity would wrongly accept this.
        self.entry['senses'][0]['pos'] = ['v1']
        with self.assertRaisesRegex(ValueError, 'fingerprint'):
            ja.validate_layer(self.root, self.manifest, targets)

    def test_shared_scope_still_checks_each_later_definition(self):
        path = self.root / 'japanese/entries/1.json'
        rows = json.loads(path.read_text())
        candidate = next(row for row in rows[0]['definitions'] if row['status'] == 'candidate')
        second = deepcopy(candidate)
        second['sourceEntry'] = 'zzz-second-source'
        second['key'] = f"{second['source']}:{second['sourceEntry']}:{second['sourceSense']}"
        rows[0]['definitions'].append(second)
        rows[0]['definitions'].sort(key=lambda row: row['key'])
        index_path = self.root / ja.INDEX
        index = json.loads(index_path.read_text())
        index[1][2] += 1
        index_path.write_text(json.dumps(index), encoding='utf-8')
        manifest = {**self.manifest, 'japaneseDefinitionCount': 3, 'japaneseCandidateCount': 2}
        path.write_text(json.dumps(rows), encoding='utf-8')
        self.assertEqual(ja.validate_layer(self.root, manifest)['candidate'], 2)
        for change in (lambda row: row['candidates'][0].update(targetHash='0' * 64),
                       lambda row: row['candidates'][0].update(sharedGlosses=['invented']),
                       lambda row: row.update(pairs=[{'form': '甲', 'reading': 'おつ'}])):
            changed = deepcopy(rows)
            change(changed[0]['definitions'][-1])
            path.write_text(json.dumps(changed), encoding='utf-8')
            with self.assertRaises(ValueError):
                ja.validate_layer(self.root, manifest)

    def test_unused_sense_restrictions_are_still_validated(self):
        changed = deepcopy(self.entry)
        changed['senses'].append(sense(3, 'unmatched', restrictions=[{'type': 'invalid', 'value': '甲'}]))
        with self.assertRaisesRegex(ValueError, 'restrictions'):
            ja.validate_layer(self.root, self.manifest, {1: changed})

    def test_review_queue_does_not_count_candidates_as_aligned(self):
        report = review.queue(self.catalog, kind='all')
        self.assertEqual(report['counts']['candidateDefinitions'], 1)
        self.assertEqual(report['counts']['missingSenses'], 1)
        self.assertEqual(report['counts']['supplementedSenses'], 1)
        self.assertEqual(report['counts']['reviewedAlignedSenses'], 0)
        self.assertEqual(report['items'][0]['kind'], 'candidates')
        self.assertIsNone(report['items'][0]['draft']['sense'])
        self.assertEqual(report['items'][0]['draft']['reviewStatus'], 'unreviewed')
        missing = review.queue(self.catalog, kind='missing')['items'][0]
        self.assertEqual(missing['draft']['method'], 'ai_assisted')
        self.assertEqual(missing['draft']['targetHash'], ja.source_hash(self.entry, self.entry['senses'][0]))

    def test_approve_requires_completed_human_input_and_still_pins_target(self):
        approved = review.approve(self.catalog, [self.draft], 'Human tester', '2026-12-09')
        self.assertEqual(approved[0]['reviewStatus'], 'reviewed')
        self.assertEqual(approved[0]['method'], 'ai_assisted')
        with self.assertRaises(ValueError):
            review.approve(self.catalog, [self.draft], '', '2026-12-09')
        with self.assertRaises(ValueError):
            review.approve(self.catalog, [{**self.draft, 'targetHash': '0' * 64}], 'Human tester', '2026-12-09')
        candidate = review.queue(self.catalog, kind='candidates')['items'][0]['draft']
        with self.assertRaises(ValueError):
            review.approve(self.catalog, [candidate], 'Human tester', '2026-12-09')

    def test_published_coverage_requires_matching_actual_reading(self):
        samples = [{'word_id': 'private', 'lemma': '甲', 'reading_hiragana': 'おつ', 'primary_pos': '名词', 'groups': ['A', 'B', 'C']}]
        result = review.published_coverage(self.catalog, samples)
        self.assertEqual(result['groups']['C']['exact_pair']['covered'], 0)
        self.assertEqual(result['groups']['C']['exact_pair']['withCoreEntry'], 0)
        self.assertEqual(result['groups']['C']['form_only_upper_bound']['covered'], 1)


if __name__ == '__main__':
    unittest.main()
