"""Inspect Japanese coverage and prepare fingerprinted human review records.

queue exports contextual drafts; it does not mark anything reviewed.  approve
is an explicit human operation requiring the reviewer's identity and ISO date.
The output is reviewable versioned input for japanese-supplements.json, never
an in-place edit of a published catalog.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

try:
    from . import japanese_layer as layer
except ImportError:
    import japanese_layer as layer

FIXED_SAMPLE_SHA256 = '8167e41358c0ee2b40afb78fb61a845d98ae3118cf770528a100b62558e1c36c'
COVERAGE_MODES = ('exact_pair', 'form_only_upper_bound')


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def catalog_root(path):
    path = Path(path)
    if (path / 'manifest.json').is_file():
        manifest = read_json(path / 'manifest.json')
        version = manifest.get('version')
        layer.require(isinstance(version, str) and len(version) == 20
                      and all(c in '0123456789abcdef' for c in version), 'invalid Japanese catalog version')
        root = path / version
    else:
        manifest = read_json(path.parent / 'manifest.json')
        layer.require(path.name == manifest.get('version'), 'Japanese version directory does not match manifest')
        root = path
    layer.validate_layer(root, manifest)
    return root, manifest


def iter_entries(root):
    """Bound memory to one Japanese bucket plus one corresponding core bucket."""
    for bucket in range(layer.BUCKET_COUNT):
        definitions = {r['id']: r['definitions']
                       for r in read_json(root / 'japanese/entries' / f'{bucket}.json')}
        for core_bucket in range(bucket, 1024, layer.BUCKET_COUNT):
            path = root / 'entries' / f'{core_bucket}.json'
            if path.is_file():
                for entry in read_json(path):
                    yield entry, definitions.get(entry['id'], [])


def supplement_draft(entry, sense, definition=None):
    return {'id': entry['id'], 'sense': sense['id'], 'targetHash': layer.source_hash(entry, sense),
            'text': definition['text'] if definition else '',
            'examples': list(definition['examples']) if definition else [],
            'method': definition['method'] if definition else 'ai_assisted', 'reviewStatus': 'unreviewed'}


def reference_draft(entry, definition):
    return {'id': entry['id'], 'key': definition['key'], 'sourceHash': definition['sourceHash'],
            'sense': None, 'targetHash': None, 'method': 'human', 'reviewStatus': 'unreviewed'}


def queue(catalog, limit=200, kind='all', *, priority=None, prefer_level=None, only_priority=False):
    layer.require(type(limit) is int and 1 <= limit <= 5000, 'Japanese queue limit must be 1..5000')
    layer.require(kind in {'all', 'missing', 'candidates', 'unreviewed'}, 'invalid Japanese queue kind')
    if priority is not None or prefer_level is not None or only_priority:
        if __package__:
            from .japanese_review_priority import PrioritySelection
        else:
            from japanese_review_priority import PrioritySelection
        selection = PrioritySelection(priority, prefer_level, only_priority)
    else:
        selection = None
    root, manifest = catalog_root(catalog)
    counts = Counter(entries=0, visibleSenses=0, nativeJapaneseSenses=0,
                     supplementedSenses=0, reviewedAlignedSenses=0, missingSenses=0,
                     candidateDefinitions=0, candidateTargets=0, unreviewedDefinitions=0,
                     sensesWithoutVisibleGloss=0)
    selected = {'missing': [], 'candidates': [], 'unreviewed': []}

    def offer(category, value):
        if kind not in {'all', category}:
            return
        item = {'kind': category, **value}
        if selection is not None:
            selection.offer(entry, item, limit)
        elif len(selected[category]) < limit:
            selected[category].append(item)

    for entry, definitions in iter_entries(root):
        if selection is not None:
            selection.observe(entry)
        counts['entries'] += 1
        senses = {s['id']: s for s in entry['senses']}
        supplements = {r['sense'] for r in definitions if r['status'] == 'supplement'}
        aligned = {r['sense'] for r in definitions if r['status'] == 'reviewed'}
        identity = {'id': entry['id'], 'forms': entry['forms'], 'readings': entry['readings']}
        for sense in entry['senses']:
            if not any(layer.nonempty(g.get('text')) for g in sense['glosses']):
                counts['sensesWithoutVisibleGloss'] += 1
                continue
            counts['visibleSenses'] += 1
            native = any(g.get('lang') == 'jpn' and layer.nonempty(g.get('text')) for g in sense['glosses'])
            counts['nativeJapaneseSenses'] += native
            counts['supplementedSenses'] += sense['id'] in supplements
            counts['reviewedAlignedSenses'] += sense['id'] in aligned
            if not native and sense['id'] not in supplements | aligned:
                counts['missingSenses'] += 1
                if layer.sense_pairs(entry, sense):
                    offer('missing', {**identity, 'sense': sense['id'],
                                      'target': layer.source_projection(entry, sense),
                                      'draft': supplement_draft(entry, sense)})
        for definition in definitions:
            counts['unreviewedDefinitions'] += definition['reviewStatus'] == 'unreviewed'
            if definition['status'] == 'candidate':
                counts['candidateDefinitions'] += 1
                counts['candidateTargets'] += len(definition['candidates'])
                offer('candidates', {**identity, 'source': definition,
                                    'targets': [{'sense': c['sense'], 'targetHash': c['targetHash'],
                                                 'sharedGlosses': c['sharedGlosses'],
                                                 'context': layer.source_projection(entry, senses[c['sense']])}
                                                for c in definition['candidates']],
                                    'draft': reference_draft(entry, definition)})
                if kind == 'all':
                    continue
            if definition['reviewStatus'] == 'unreviewed':
                if definition['status'] == 'supplement':
                    draft = supplement_draft(entry, senses[definition['sense']], definition)
                    context = layer.source_projection(entry, senses[definition['sense']])
                else:
                    draft = reference_draft(entry, definition)
                    context = {'senses': [layer.source_projection(entry, s)['sense'] for s in entry['senses']]}
                offer('unreviewed', {**identity, 'source': definition, 'target': context, 'draft': draft})
    # Candidate ambiguity is shown before generic missing senses; no winning
    # target is selected automatically, even if there is only one candidate.
    items = selection.items() if selection is not None else [item for category in ('candidates', 'unreviewed', 'missing') for item in selected[category]][:limit]
    report = {'schema': 1, 'version': manifest['version'], 'snapshot': manifest.get('snapshot'),
            'kind': kind, 'counts': dict(counts), 'selected': len(items), 'items': items,
            'note': 'Drafts are not publication records. Fill original text or select a target, keep its exact targetHash, and independently review. Missing and candidate counts are distinct; source references are not verified sense definitions. Human approval requires reviewer and reviewDate.'}
    if selection is not None:
        report['selection'] = selection.metadata()
    return report


def check(catalog, rows):
    root, _ = catalog_root(catalog)
    edits = layer.validate_editorial(rows)
    needed = {r['id'] for r in edits}
    found = {}
    for entry, definitions in iter_entries(root):
        if entry['id'] in needed:
            found[entry['id']] = (entry, definitions)
    layer.require(needed <= found.keys(), 'Japanese editorial entry does not exist in catalog')
    for edit in edits:
        entry, definitions = found[edit['id']]
        result = layer.apply_editorial(entry, definitions, [edit])
        for definition in result:
            layer.validate_definition(definition, entry)
    return edits


def approve(catalog, rows, reviewer, review_date):
    layer.require(layer.nonempty(reviewer) and isinstance(review_date, str), 'human reviewer and review date are required')
    layer.require(isinstance(rows, list) and bool(rows), 'completed Japanese review drafts must be a nonempty array')
    approved = []
    for value in rows:
        layer.require(isinstance(value, dict), 'invalid Japanese review draft')
        row = dict(value)
        row.update(reviewStatus='reviewed', reviewer=reviewer, reviewDate=review_date)
        if 'key' in row:
            row['method'] = 'human'
        approved.append(row)
    return check(catalog, approved)


def file_hash(path):
    value = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(block)
    return value.hexdigest()


def source_coverage(records, forms_by_key, rows):
    """Measure definition availability, without guessing POS or sense links."""
    wanted_forms = {layer.norm(r['lemma']) for r in rows}
    wanted_pairs = {(layer.norm(r['lemma']), layer.norm(r['reading_hiragana'])) for r in rows}
    form_index, pair_index, by_key = defaultdict(set), defaultdict(set), {}
    for record in records:
        key = f'{record["source"]}:{record["sourceEntry"]}:{record["sourceSense"]}'
        layer.require(key not in by_key and key in forms_by_key, 'invalid Japanese coverage source inventory')
        by_key[key] = record
        forms = forms_by_key[key]
        layer.require(isinstance(forms, list) and all(layer.nonempty(f) for f in forms), 'invalid source coverage forms')
        for form in {layer.norm(f) for f in forms} & wanted_forms:
            form_index[form].add(key)
        for pair in record['pairs']:
            normalized = (layer.norm(pair['form']), layer.norm(pair['reading']))
            if normalized in wanted_pairs:
                pair_index[normalized].add(key)
    result = []
    for row in rows:
        form, reading = layer.norm(row['lemma']), layer.norm(row['reading_hiragana'])
        exact, form_only = pair_index[form, reading], form_index[form]
        layer.require(exact <= form_only, 'source pair outside source form coverage')
        measured = {}
        for mode, keys in zip(COVERAGE_MODES, (exact, form_only)):
            matched = [by_key[key] for key in sorted(keys)]
            measured[mode] = {
                'records': sorted(keys),
                'sourceEntries': sorted({r['source'] + ':' + r['sourceEntry'] for r in matched}),
                'sourceIds': sorted({r['source'] for r in matched}),
                'hasExamples': any(r['examples'] for r in matched),
            }
        result.append({'word_id': row['word_id'], 'lemma': row['lemma'],
                       'reading_hiragana': row['reading_hiragana'], 'primary_pos': row['primary_pos'],
                       'groups': [g for g in 'ABC' if row['sample_' + g] == '1'], 'source': measured})
    return result


def _coverage_metrics(rows, scope, mode):
    values = [r[scope][mode] for r in rows]
    out = {'total': len(rows), 'covered': 0, 'wordnet': 0, 'verbHandbook': 0,
           'onlyWordNet': 0, 'onlyVerbHandbook': 0, 'both': 0, 'missing': 0, 'withSourceExamples': 0}
    for value in values:
        present = set(value['sourceIds'])
        wn, handbook = 'wordnet' in present, 'verb_handbook' in present
        out['covered'] += wn or handbook
        out['wordnet'] += wn
        out['verbHandbook'] += handbook
        out['onlyWordNet'] += wn and not handbook
        out['onlyVerbHandbook'] += handbook and not wn
        out['both'] += wn and handbook
        out['missing'] += not (wn or handbook)
        out['withSourceExamples'] += value['hasExamples']
    if scope == 'source':
        out['singleSourceEntry'] = sum(len(v['sourceEntries']) == 1 for v in values)
        out['multipleSourceEntries'] = sum(len(v['sourceEntries']) > 1 for v in values)
    else:
        out['withCoreEntry'] = sum(bool(v['entries']) for v in values)
        out['ambiguousCoreEntry'] = sum(len(v['entries']) > 1 for v in values)
        out['withCandidate'] = sum(bool(v['candidateDefinitions']) for v in values)
        out['withSupplement'] = sum(bool(v['supplementDefinitions']) for v in values)
        out['withReviewedDefinition'] = sum(bool(v['reviewedDefinitions']) for v in values)
    out['percent'] = round(100 * out['covered'] / len(rows), 4) if rows else None
    layer.require(out['onlyWordNet'] + out['onlyVerbHandbook'] + out['both'] == out['covered'], 'coverage source partition failed')
    return out


def coverage_aggregates(rows, scope):
    groups, by_pos = {}, {}
    for group in 'ABC':
        selected = [r for r in rows if group in r['groups']]
        groups[group] = {mode: _coverage_metrics(selected, scope, mode) for mode in COVERAGE_MODES}
        by_pos[group] = {pos: {mode: _coverage_metrics([r for r in selected if r['primary_pos'] == pos], scope, mode)
                              for mode in COVERAGE_MODES} for pos in sorted({r['primary_pos'] for r in selected})}
    return {'groups': groups, 'bySamplePrimaryPos': by_pos}


def published_coverage(catalog, rows):
    root, manifest = catalog_root(catalog)
    wanted_forms, wanted_pairs = defaultdict(list), defaultdict(list)
    for index, row in enumerate(rows):
        form, reading = layer.norm(row['lemma']), layer.norm(row['reading_hiragana'])
        wanted_forms[form].append(index)
        wanted_pairs[form, reading].append(index)
        row['published'] = {mode: {'entries': set(), 'definitions': set(), 'sourceIds': set(),
                                  'candidateDefinitions': set(), 'supplementDefinitions': set(),
                                  'reviewedDefinitions': set(), 'hasExamples': False} for mode in COVERAGE_MODES}
    for entry, definitions in iter_entries(root):
        selections = {mode: defaultdict(set) for mode in COVERAGE_MODES}
        for pair in entry['pairs']:
            form, reading = layer.norm(pair['form']), layer.norm(pair['reading'])
            for index in wanted_pairs.get((form, reading), ()):
                selections['exact_pair'][index].add((pair['form'], pair['reading']))
            for index in wanted_forms.get(form, ()):
                selections['form_only_upper_bound'][index].add((pair['form'], pair['reading']))
        for mode, selected in selections.items():
            for index, actual in selected.items():
                out = rows[index]['published'][mode]
                out['entries'].add(entry['id'])
                for definition in definitions:
                    if not actual & set(layer.pairs(definition['pairs'])):
                        continue
                    key = str(entry['id']) + '/' + definition['key']
                    out['definitions'].add(key)
                    if definition['source'] in {'wordnet', 'verb_handbook'}:
                        out['sourceIds'].add(definition['source'])
                        out['hasExamples'] |= bool(definition['examples'])
                    if definition['status'] == 'candidate':
                        out['candidateDefinitions'].add(key)
                    if definition['status'] == 'supplement':
                        out['supplementDefinitions'].add(key)
                    if definition['reviewStatus'] == 'reviewed':
                        out['reviewedDefinitions'].add(key)
    for row in rows:
        for value in row['published'].values():
            for key in value:
                if isinstance(value[key], set):
                    value[key] = sorted(value[key])
    return {'version': manifest['version'], 'snapshot': manifest.get('snapshot'), **coverage_aggregates(rows, 'published')}


def coverage(source_dir, sample, *, catalog=None, expected_sample_sha256=FIXED_SAMPLE_SHA256):
    """Return public aggregates and separate private per-word evidence.

    No private sample is bundled with this repository.  The default fingerprint
    pins the existing 579-row full-POS sample; other private CSVs must explicitly
    supply their own expected SHA256.  Sample POS is a reporting stratum only.
    """
    if __package__:
        from .japanese_sources import load_coverage_sources
    else:
        from japanese_sources import load_coverage_sources
    sample_hash = file_hash(sample)
    layer.require(layer.fingerprint(expected_sample_sha256) and sample_hash == expected_sample_sha256,
                  'Japanese coverage sample fingerprint mismatch')
    with Path(sample).open(encoding='utf-8-sig', newline='') as stream:
        samples = list(csv.DictReader(stream))
    fields = {'word_id', 'lemma', 'reading_hiragana', 'primary_pos', 'sample_A', 'sample_B', 'sample_C'}
    layer.require(bool(samples) and all(fields <= r.keys() and all(layer.nonempty(r[f]) for f in fields) for r in samples),
                  'invalid private Japanese coverage sample fields')
    layer.require(len({r['word_id'] for r in samples}) == len(samples), 'duplicate private coverage word_id')
    layer.require(all(tuple(r['sample_' + g] for g in 'ABC') in {('1', '1', '1'), ('0', '1', '1'), ('0', '0', '1')}
                      for r in samples), 'invalid private coverage group flags')
    if sample_hash == FIXED_SAMPLE_SHA256:
        layer.require(len(samples) == 579 and [sum(r['sample_' + g] == '1' for r in samples) for g in 'ABC'] == [514, 524, 579],
                      'fixed Japanese coverage sample cardinality changed')
    records, credits, forms_by_key = load_coverage_sources(source_dir)
    private = source_coverage(records, forms_by_key, samples)
    inventory = {}
    for name in ('wordnet-2.1.tar.xz', 'omw-en-2.0.tar.xz', 'handbook-xml.zip'):
        path = Path(source_dir) / name
        inventory[name] = {'bytes': path.stat().st_size, 'sha256': file_hash(path)}
    source_counts = {}
    for source in ('wordnet', 'verb_handbook'):
        selected = [r for r in records if r['source'] == source]
        source_counts[source] = {'japaneseDefinitionRecords': len(selected),
                                 'lexicalEntries': len({r['sourceEntry'] for r in selected}),
                                 'recordsWithoutExplicitReadingPairs': sum(not r['pairs'] for r in selected),
                                 'recordsWithSourceExamples': sum(bool(r['examples']) for r in selected)}
    report = {'schema': 1, 'algorithm': 'japanese-combined-coverage-v1', 'sampleSha256': sample_hash,
              'sampleRows': len(samples), 'sourceArchives': inventory, 'sourceCounts': source_counts,
              'sourceVersions': [{'id': c['id'], 'name': c['name'], 'version': c['version']} for c in credits],
              'method': {'normalization': 'NFKC, outer whitespace trim, katakana U+30A1..U+30F6 to hiragana; no stemming or invented readings.',
                         'exactPair': 'A source explicitly permits the complete form+reading pair and has a nonempty Japanese definition.',
                         'formOnly': 'Independent upper bound from original source surface forms, including entries with no explicit reading; never added to exact-pair coverage.',
                         'sourceCoverage': 'Availability in the two raw sources. Sample POS is a reporting stratum, not a cross-taxonomy match filter.',
                         'publishedCoverage': 'A published JMdict entry has the actual pair and a source definition whose pairs include that actual pair; publication additionally enforces source POS and stagk/stagr.',
                         'examples': 'WordNet examples are synset-level and need not contain the queried word; Handbook examples retain source sense/form scope.',
                         'uniqueness': 'Source-entry counts are not semantic ambiguity or sense accuracy; multiple dictionaries naturally yield multiple source entries.',
                         'privacy': 'This report contains only totals, methods and fingerprints. Per-word results are a separate private output.'},
              'sourceCoverage': coverage_aggregates(private, 'source')}
    if catalog is not None:
        report['publishedCoverage'] = published_coverage(catalog, private)
    return report, {'schema': 1, 'sampleSha256': sample_hash, 'sourceArchives': inventory, 'records': private}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    export = commands.add_parser('queue', help='Export missing, candidate or unreviewed drafts; does not approve them')
    export.add_argument('catalog', type=Path)
    export.add_argument('output', type=Path)
    export.add_argument('--limit', type=int, default=200)
    export.add_argument('--kind', choices=('all', 'missing', 'candidates', 'unreviewed'), default='all')
    export.add_argument('--priority-file', type=Path, help='Explicit exact-pair priorities with public source links')
    export.add_argument('--prefer-level', choices=('N1', 'N2', 'N3', 'N4', 'N5'), help='Prefer an existing community JLPT label; not an official exam list')
    export.add_argument('--only-priority', action='store_true', help='Select only eligible items for the explicit priority words; full catalog counts remain unchanged')
    validate = commands.add_parser('check', help='Validate completed editorial input against this snapshot')
    validate.add_argument('catalog', type=Path)
    validate.add_argument('input', type=Path)
    review = commands.add_parser('approve', help='Record an actual human review of completed draft objects')
    review.add_argument('catalog', type=Path)
    review.add_argument('input', type=Path, help='JSON array of completed draft objects')
    review.add_argument('output', type=Path)
    review.add_argument('--reviewer', required=True, help='Identity of the human who performed the review')
    review.add_argument('--review-date', required=True, help='Actual review date, YYYY-MM-DD')
    batch = commands.add_parser('batch', help='Freeze a review queue and its source/target context as a batch')
    batch.add_argument('catalog', type=Path)
    batch.add_argument('queue', type=Path)
    batch.add_argument('output', type=Path)
    batch.add_argument('--batch-id', required=True)
    decide = commands.add_parser('decide', help='Record editorial workflow progress; never grants human approval')
    decide.add_argument('catalog', type=Path)
    decide.add_argument('batch', type=Path)
    decide.add_argument('item_id')
    decide.add_argument('output', type=Path)
    decide.add_argument('--decision', choices=('drafted', 'ambiguous', 'rejected', 'deferred'), required=True)
    decide.add_argument('--draft', type=Path, help='One complete unreviewed editorial object')
    decide.add_argument('--note', default='')
    decide_many = commands.add_parser('decide-many', help='Atomically record multiple editorial decisions; never grants human approval')
    decide_many.add_argument('catalog', type=Path)
    decide_many.add_argument('batch', type=Path)
    decide_many.add_argument('updates', type=Path, help='JSON array of itemId/decision/note/draft updates')
    decide_many.add_argument('output', type=Path)
    recheck = commands.add_parser('recheck', help='Compare a frozen batch with the current catalog without replacing old fingerprints')
    recheck.add_argument('catalog', type=Path)
    recheck.add_argument('batch', type=Path)
    recheck.add_argument('output', type=Path)
    report = commands.add_parser('report', help='Render an escaped standalone source/target/Chinese comparison report')
    report.add_argument('catalog', type=Path)
    report.add_argument('batch', type=Path)
    report.add_argument('output', type=Path)
    evaluate = commands.add_parser('evaluate', help='Run the frozen stratified matching evaluation; not human accuracy certification')
    evaluate.add_argument('fixture', type=Path)
    evaluate.add_argument('output', type=Path)
    evaluate.add_argument('--catalog', type=Path, help='Published catalog required by real public evaluation cases')
    evaluate.add_argument('--sources', type=Path, help='Pinned Japanese source directory required by real public cases')
    evaluate.add_argument('--baseline', type=Path, help='Compare a prior result from the exact same frozen fixture')
    measure = commands.add_parser('coverage', help='Measure private A/B/C CSV against local sources and optionally the published sidecar')
    measure.add_argument('--sources', type=Path, required=True)
    measure.add_argument('--sample', type=Path, required=True, help='Private CSV; never commit the sample or per-word output')
    measure.add_argument('--output', type=Path, required=True, help='Public-safe aggregate JSON')
    measure.add_argument('--private-output', type=Path, help='Optional separate private per-word JSON')
    measure.add_argument('--catalog', type=Path)
    measure.add_argument('--expected-sample-sha256', default=FIXED_SAMPLE_SHA256)
    args = parser.parse_args()
    if args.command == 'queue':
        report = queue(args.catalog, args.limit, args.kind, priority=args.priority_file,
                       prefer_level=args.prefer_level, only_priority=args.only_priority)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps({k: v for k, v in report.items() if k != 'items'}, ensure_ascii=False, indent=2))
    elif args.command == 'check':
        rows = check(args.catalog, read_json(args.input))
        print(json.dumps({'valid': len(rows), 'reviewed': sum(r['reviewStatus'] == 'reviewed' for r in rows)}))
    elif args.command == 'approve':
        rows = approve(args.catalog, read_json(args.input), args.reviewer, args.review_date)
        args.output.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps({'approved': len(rows), 'reviewer': args.reviewer, 'reviewDate': args.review_date}))
    elif args.command in {'batch', 'decide', 'decide-many', 'recheck', 'report'}:
        if __package__:
            from . import japanese_review_batch as batches
        else:
            import japanese_review_batch as batches
        if args.command == 'batch':
            result = batches.create_batch(args.catalog, read_json(args.queue), batch_id=args.batch_id)
        elif args.command == 'decide':
            result = batches.record_decision(args.catalog, read_json(args.batch), args.item_id,
                                             decision=args.decision, note=args.note,
                                             draft=read_json(args.draft) if args.draft else None)
        elif args.command == 'decide-many':
            result = batches.record_decisions(args.catalog, read_json(args.batch), read_json(args.updates))
        elif args.command == 'recheck':
            result = batches.recheck_batch(args.catalog, read_json(args.batch))
        else:
            html = batches.render_report(args.catalog, read_json(args.batch))
            args.output.write_text(html, encoding='utf-8')
            print(json.dumps({'report': str(args.output), 'bytes': len(html.encode('utf-8'))}))
            return
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps({'command': args.command, 'output': str(args.output)}, ensure_ascii=False))
    elif args.command == 'evaluate':
        if __package__:
            from . import japanese_review_evaluation as evaluation
        else:
            import japanese_review_evaluation as evaluation
        result = evaluation.evaluate(args.fixture, catalog=args.catalog, sources=args.sources)
        if args.baseline:
            result['comparison'] = evaluation.compare_results(read_json(args.baseline), result)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps({key: value for key, value in result.items() if key != 'cases'}, ensure_ascii=False, indent=2))
    else:
        if args.private_output:
            layer.require(args.private_output.resolve() != args.output.resolve(), 'private coverage output cannot replace public summary')
        report, private = coverage(args.sources, args.sample, catalog=args.catalog,
                                   expected_sample_sha256=args.expected_sample_sha256)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        if args.private_output:
            args.private_output.write_text(json.dumps(private, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps({'source': report['sourceCoverage']['groups'],
                          'published': report.get('publishedCoverage', {}).get('groups')}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
