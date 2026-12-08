"""Offline, fingerprinted evaluation of the real Japanese candidate matcher.

Public cases contain identifiers and assessments, never dictionary payloads.
They require the explicitly pinned, sealed catalog and local source archives.
AI assessments measure candidate edges; they do not approve source alignments.
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

if __package__:
    from . import japanese_layer as layer
else:
    import japanese_layer as layer

STRATA = ('synthetic_contract', 'ai_assessed_public')
LABELS = {'positive', 'negative', 'unassessed'}
COUNT_FIELDS = (
    'cases', 'sourceCasePairs', 'candidateEdges', 'positiveEdges', 'negativeEdges',
    'unassessedEdges', 'truePositive', 'falsePositive', 'falseNegative',
    'trueNegative', 'unassessedPredictions', 'retainedSourceFalseNegatives',
    'referenceOnlyFalseNegatives', 'negativeEdgesRetainedAsReference',
    'contractCases', 'contractPassed', 'contractFailed', 'forcedAssignments',
)
AMBIGUITY_FIELDS = ('expectedGroups', 'preservedGroups', 'partialGroups',
                    'referenceOnlyGroups', 'missingSourceGroups',
                    'unrepresentedCandidateGroups', 'forcedWinnerGroups')


def _read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _file_hash(path):
    value = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(block)
    return value.hexdigest()


def _key(row):
    return f'{row["source"]}:{row["sourceEntry"]}:{row["sourceSense"]}'


def fixture_hash(value):
    """Canonical hash also usable when deliberately versioning an assessment."""
    return layer.digest({k: v for k, v in value.items() if k != 'fixtureHash'})


def _hashes(value, message):
    layer.require(isinstance(value, dict) and bool(value)
                  and all(layer.nonempty(k) and layer.fingerprint(v)
                          for k, v in value.items()), message)


def _validate_case(case):
    layer.require(isinstance(case, dict) and layer.nonempty(case.get('id'))
                  and case.get('stratum') in STRATA, 'invalid evaluation case identity')
    common = {'id', 'stratum', 'tags', 'sourceHashes', 'targetHashes', 'assessment', 'provenance'}
    fields = ({'entry', 'records', 'contract'} if case['stratum'] == 'synthetic_contract'
              else {'entryId', 'sourceKeys'})
    layer.require(set(case) == common | fields, 'invalid evaluation case fields')
    layer.require(isinstance(case['tags'], list) and bool(case['tags'])
                  and all(layer.nonempty(t) for t in case['tags']), 'invalid evaluation tags')
    layer.require(isinstance(case['provenance'], dict), 'invalid evaluation provenance')
    _hashes(case['sourceHashes'], 'invalid evaluation source hashes')
    _hashes(case['targetHashes'], 'invalid evaluation target hashes')
    layer.require(all(k.isascii() and k.isdigit() and str(int(k)) == k and int(k) > 0
                      for k in case['targetHashes']), 'invalid evaluation target sense ID')
    keys, senses = set(case['sourceHashes']), {int(k) for k in case['targetHashes']}
    if case['stratum'] == 'ai_assessed_public':
        layer.require(layer.positive(case['entryId']) and isinstance(case['sourceKeys'], list)
                      and all(layer.nonempty(k) for k in case['sourceKeys'])
                      and case['sourceKeys'] == sorted(keys), 'invalid public evaluation identifiers')
    else:
        layer.require(isinstance(case['entry'], dict) and isinstance(case['records'], list)
                      and bool(case['records']) and isinstance(case['contract'], dict)
                      and set(case['contract']) == {'rows'}
                      and isinstance(case['contract']['rows'], list), 'invalid synthetic evaluation payload')
    assessment = case['assessment']
    method = 'contract_author' if case['stratum'] == 'synthetic_contract' else 'ai_assisted'
    layer.require(isinstance(assessment, dict)
                  and set(assessment) == {'method', 'humanReviewed', 'rationale', 'labels', 'ambiguities'}
                  and assessment['method'] == method and assessment['humanReviewed'] is False
                  and layer.nonempty(assessment['rationale'])
                  and isinstance(assessment['labels'], list)
                  and isinstance(assessment['ambiguities'], list), 'invalid evaluation assessment')
    labels = {}
    for label in assessment['labels']:
        layer.require(isinstance(label, dict)
                      and set(label) == {'sourceKey', 'sense', 'label', 'rationale'}
                      and label['sourceKey'] in keys and layer.positive(label['sense'])
                      and label['sense'] in senses and label['label'] in LABELS
                      and layer.nonempty(label['rationale']), 'invalid evaluation edge label')
        edge = (label['sourceKey'], label['sense'])
        layer.require(edge not in labels, 'duplicate evaluation edge label')
        labels[edge] = label['label']
    layer.require(set(labels) == {(key, sense) for key in keys for sense in senses},
                  'evaluation labels must cover every source/target edge explicitly')
    seen = set()
    for group in assessment['ambiguities']:
        layer.require(isinstance(group, dict)
                      and set(group) == {'sourceKey', 'senses', 'rationale'}
                      and group['sourceKey'] in keys and isinstance(group['senses'], list)
                      and len(group['senses']) >= 2
                      and all(layer.positive(s) for s in group['senses'])
                      and group['senses'] == sorted(set(group['senses']))
                      and all(labels.get((group['sourceKey'], s)) == 'positive' for s in group['senses'])
                      and layer.nonempty(group['rationale']), 'invalid evaluation ambiguity group')
        layer.require(group['sourceKey'] not in seen, 'duplicate evaluation ambiguity group')
        seen.add(group['sourceKey'])
    return labels


def load_fixture(path):
    """Validate metadata and its checksum without loading third-party data."""
    fixture = _read(path)
    layer.require(isinstance(fixture, dict) and type(fixture.get('schema')) is int
                  and fixture['schema'] == 1 and layer.nonempty(fixture.get('fixtureId')),
                  'invalid evaluation fixture schema')
    layer.require(layer.fingerprint(fixture.get('fixtureHash'))
                  and fixture['fixtureHash'] == fixture_hash(fixture), 'evaluation fixture hash mismatch')
    layer.require(type(fixture.get('humanGoldCases')) is int and fixture['humanGoldCases'] == 0,
                  'this evaluation fixture must not claim human gold')
    layer.require(isinstance(fixture.get('provenance'), dict)
                  and isinstance(fixture.get('assessmentPolicy'), dict)
                  and isinstance(fixture.get('cases'), list) and bool(fixture['cases']),
                  'invalid evaluation fixture metadata')
    seen = set()
    for case in fixture['cases']:
        _validate_case(case)
        layer.require(case['id'] not in seen, 'duplicate evaluation case ID')
        seen.add(case['id'])
    return fixture


def _catalog_context(catalog, reference):
    """Read a candidate's own seal identity without pinning its build producer.

    The fixture's historical source date/snapshot are an explicit frozen
    context. Other snapshots keep normal production freshness validation.
    The caller still checks the complete seal and every fixed target hash.
    """
    if __package__:
        from . import frozen_validation
    else:
        import frozen_validation
    reference = frozen_validation.validate_lock(reference, 'catalog')
    root = Path(catalog)
    if (root / 'manifest.json').is_file():
        manifest = _read(root / 'manifest.json')
    else:
        manifest = _read(root.parent / 'manifest.json')
        layer.require(root.name == manifest.get('version'),
                      'evaluation version directory does not match manifest')
        root = root.parent
    inventory_path = root / 'catalog-integrity.json'
    inventory = _read(inventory_path)
    actual = frozen_validation.validate_lock({
        'schema': 1, 'kind': 'catalog', 'created': manifest.get('created'),
        'snapshot': manifest.get('snapshot'), 'version': manifest.get('version'),
        'producer': inventory.get('producer'), 'inventory_sha256': _file_hash(inventory_path),
    }, 'catalog')
    historical_source = all(actual[key] == reference[key] for key in ('created', 'snapshot'))
    return root, actual, actual if historical_source else None


def _public_inputs(fixture, catalog, sources):
    cases = [c for c in fixture['cases'] if c['stratum'] == 'ai_assessed_public']
    if not cases:
        return {}, {}, None
    layer.require(catalog is not None and sources is not None,
                  'public evaluation cases require --catalog and --sources; none were evaluated')
    if __package__:
        from . import public_catalog, japanese_sources, frozen_validation
    else:
        import public_catalog, japanese_sources, frozen_validation
    provenance = fixture['provenance']
    lock = frozen_validation.validate_lock(provenance.get('catalogLock'), 'catalog')
    root, actual, frozen = _catalog_context(catalog, lock)
    # Verify the complete supplied seal, not merely the selected entry shards.
    # Producer/version may change in a legitimate rebuild. A different source
    # snapshot uses normal freshness; all fixed source/target hashes below are
    # required in both modes. No global freshness rules or fixtures are changed.
    public_catalog.check(root, actual['producer'], workers=1, frozen=frozen)
    source_lock = japanese_sources.load_lock()
    layer.require(layer.digest(source_lock) == provenance.get('sourceLockHash'),
                  'evaluation source lock fingerprint mismatch')
    records, _credits = japanese_sources.load_sources(sources)
    wanted_keys = {key for case in cases for key in case['sourceKeys']}
    found_sources = {_key(r): r for r in records if _key(r) in wanted_keys}
    layer.require(set(found_sources) == wanted_keys, 'evaluation source identity is missing')
    needed = {case['entryId'] for case in cases}
    entries = {}
    for bucket in sorted({entry_id % 1024 for entry_id in needed}):
        for entry in _read(root / actual['version'] / 'entries' / f'{bucket}.json'):
            if entry['id'] in needed:
                layer.require(entry['id'] not in entries, 'duplicate evaluation catalog entry')
                entries[entry['id']] = entry
    layer.require(set(entries) == needed, 'evaluation target entry is missing')
    return entries, found_sources, {
        'referenceCatalog': lock, 'evaluatedCatalog': actual,
        'catalogValidation': 'frozen_reference_source' if frozen else 'current_sealed_catalog',
        'sourceLockHash': provenance['sourceLockHash'],
        'scope': 'Pinned sealed catalog and complete locked local source archives; no network.',
    }


def _validate_inputs(case, entry, records):
    layer.require(isinstance(entry, dict) and layer.positive(entry.get('id'))
                  and isinstance(entry.get('forms'), list) and isinstance(entry.get('readings'), list)
                  and isinstance(entry.get('senses'), list) and bool(entry['senses']),
                  'invalid evaluation target entry')
    layer.pairs(entry.get('pairs'))
    sense_ids = [s.get('id') for s in entry['senses'] if isinstance(s, dict)]
    layer.require(len(sense_ids) == len(entry['senses'])
                  and all(layer.positive(s) for s in sense_ids)
                  and sense_ids == sorted(set(sense_ids)), 'invalid evaluation target senses')
    actual_targets = {}
    for sense in entry['senses']:
        layer.sense_pairs(entry, sense)
        actual_targets[str(sense['id'])] = layer.source_hash(entry, sense)
    layer.require(actual_targets == case['targetHashes'], 'evaluation target fingerprint mismatch')
    index = layer._source_records(records)
    layer.require({_key(r): r['sourceHash'] for r in records} == case['sourceHashes'],
                  'evaluation source fingerprint mismatch')
    return index


def _contract_rows(rows):
    return [{'key': r['key'], 'status': r['status'], 'pairs': r['pairs'],
             'candidates': [{'sense': c['sense'], 'sharedGlosses': c['sharedGlosses']}
                            for c in r.get('candidates', [])]}
            for r in rows]


def _forced(row):
    return (row.get('reviewStatus') != 'unreviewed' or 'sense' in row or 'targetHash' in row
            or row['status'] not in {'candidate', 'reference'})


def _metrics(counts):
    result = {field: counts[field] for field in COUNT_FIELDS}
    tp, fp, fn = (counts[k] for k in ('truePositive', 'falsePositive', 'falseNegative'))
    result['precision'] = {'numerator': tp, 'denominator': tp + fp,
                           'value': tp / (tp + fp) if tp + fp else None}
    result['recall'] = {'numerator': tp, 'denominator': tp + fn,
                        'value': tp / (tp + fn) if tp + fn else None}
    return result


def _evaluate_case(case, entry, records):
    labels = _validate_case(case)
    index = _validate_inputs(case, entry, records)
    # This is the production matcher, not expected-result replay or a mock.
    rows = layer.match_entry(entry, records, index)
    for row in rows:
        layer.validate_definition(row, entry)
    by_key = {r['key']: r for r in rows}
    layer.require(len(by_key) == len(rows) and set(by_key) <= set(case['sourceHashes']),
                  'matcher returned unknown or duplicate evaluation source')
    predicted = {(r['key'], c['sense']) for r in rows for c in r.get('candidates', [])}
    layer.require(predicted <= labels.keys(), 'matcher returned unknown evaluation edge')
    positive = {edge for edge, label in labels.items() if label == 'positive'}
    negative = {edge for edge, label in labels.items() if label == 'negative'}
    unknown = {edge for edge, label in labels.items() if label == 'unassessed'}
    tp, fp, fn = predicted & positive, predicted & negative, positive - predicted
    counts = Counter(cases=1, sourceCasePairs=len(records), candidateEdges=len(predicted),
                     positiveEdges=len(positive), negativeEdges=len(negative), unassessedEdges=len(unknown),
                     truePositive=len(tp), falsePositive=len(fp), falseNegative=len(fn),
                     trueNegative=len(negative - predicted), unassessedPredictions=len(predicted & unknown),
                     retainedSourceFalseNegatives=sum(k in by_key for k, _ in fn),
                     referenceOnlyFalseNegatives=sum(by_key.get(k, {}).get('status') == 'reference' for k, _ in fn),
                     negativeEdgesRetainedAsReference=sum(by_key.get(k, {}).get('status') == 'reference' for k, _ in negative),
                     forcedAssignments=sum(_forced(r) for r in rows))
    contract = None
    if case['stratum'] == 'synthetic_contract':
        contract = (_contract_rows(rows) == case['contract']['rows'] and not counts['forcedAssignments'])
        counts.update(contractCases=1, contractPassed=int(contract), contractFailed=int(not contract))
    ambiguity = Counter(expectedGroups=len(case['assessment']['ambiguities']))
    for group in case['assessment']['ambiguities']:
        row = by_key.get(group['sourceKey'])
        actual = {c['sense'] for c in row.get('candidates', [])} if row else set()
        expected = set(group['senses'])
        if row is not None and _forced(row):
            ambiguity['forcedWinnerGroups'] += 1
        if expected <= actual:
            ambiguity['preservedGroups'] += 1
        elif actual & expected:
            ambiguity['partialGroups'] += 1
        elif row is None:
            ambiguity['missingSourceGroups'] += 1
        elif row['status'] == 'reference':
            ambiguity['referenceOnlyGroups'] += 1
        else:
            ambiguity['unrepresentedCandidateGroups'] += 1

    def edges(values):
        return [{'sourceKey': key, 'sense': sense} for key, sense in sorted(values)]

    report = {
        'id': case['id'], 'stratum': case['stratum'], 'entryId': entry['id'],
        'sourceHashes': case['sourceHashes'], 'targetHashes': case['targetHashes'],
        'metrics': _metrics(counts), 'contractPassed': contract,
        'ambiguity': {key: ambiguity[key] for key in AMBIGUITY_FIELDS},
        'predictedEdges': edges(predicted), 'truePositives': edges(tp),
        'falsePositives': edges(fp), 'falseNegatives': edges(fn),
        'unassessedPredictions': edges(predicted & unknown),
        'sources': [{'sourceKey': r['key'], 'status': r['status'],
                     'reviewStatus': r['reviewStatus'],
                     'candidateSenses': [c['sense'] for c in r.get('candidates', [])]}
                    for r in rows],
    }
    return report, counts, ambiguity


def evaluate(fixture_path, *, catalog=None, sources=None):
    """Evaluate all cases offline; missing real inputs fail explicitly.

    Reports contain identifiers, hashes and metrics, not dictionary prose.
    Public semantic scores are illustrative AI assessments, never human gold.
    """
    fixture = load_fixture(fixture_path)
    entries, source_records, evidence = _public_inputs(fixture, catalog, sources)
    totals = {stratum: Counter() for stratum in STRATA}
    ambiguities = {stratum: Counter() for stratum in STRATA}
    results = []
    for case in fixture['cases']:
        if case['stratum'] == 'synthetic_contract':
            entry, records = case['entry'], case['records']
        else:
            entry = entries[case['entryId']]
            records = [source_records[key] for key in case['sourceKeys']]
        report, counts, ambiguity = _evaluate_case(case, entry, records)
        results.append(report)
        totals[case['stratum']].update(counts)
        ambiguities[case['stratum']].update(ambiguity)
    return {
        'schema': 1, 'status': 'evaluated', 'fixtureId': fixture['fixtureId'],
        'fixtureHash': fixture['fixtureHash'], 'fixtureFileSha256': _file_hash(fixture_path),
        'engine': {'call': 'scripts.japanese_layer.match_entry',
                   'sourceSha256': _file_hash(layer.__file__)},
        'humanGoldCases': 0, 'assessmentPolicy': fixture['assessmentPolicy'],
        'evidence': evidence,
        'contractPassed': totals['synthetic_contract']['contractFailed'] == 0,
        'strata': {stratum: {**_metrics(totals[stratum]),
                            'ambiguity': {key: ambiguities[stratum][key] for key in AMBIGUITY_FIELDS}}
                   for stratum in STRATA},
        'cases': results,
    }


def compare_results(baseline, current):
    """Compare executions of the same assessment; refuse benchmark drift."""
    layer.require(all(isinstance(r, dict) and r.get('status') == 'evaluated'
                      and r.get('schema') == 1 for r in (baseline, current)),
                  'comparison requires completed evaluation reports')
    layer.require(baseline.get('fixtureHash') == current.get('fixtureHash')
                  and layer.fingerprint(current.get('fixtureHash'))
                  and baseline.get('fixtureId') == current.get('fixtureId'),
                  'cannot compare different evaluation fixtures')
    old = {c['id']: c for c in baseline['cases']}
    new = {c['id']: c for c in current['cases']}
    layer.require(old.keys() == new.keys(), 'evaluation case set changed')
    deltas = {}
    for stratum in STRATA:
        before, after = baseline['strata'][stratum], current['strata'][stratum]
        deltas[stratum] = {key: after[key] - before[key] for key in COUNT_FIELDS}
        for metric in ('precision', 'recall'):
            a, b = before[metric]['value'], after[metric]['value']
            deltas[stratum][metric] = b - a if a is not None and b is not None else None
        deltas[stratum]['ambiguity'] = {key: after['ambiguity'][key] - before['ambiguity'][key]
                                        for key in AMBIGUITY_FIELDS}
    return {
        'schema': 1, 'fixtureHash': current['fixtureHash'], 'humanGoldCases': 0,
        'baselineEngine': baseline['engine'], 'currentEngine': current['engine'],
        'deltas': deltas,
        'changedCases': [case_id for case_id in sorted(old)
                         if old[case_id]['predictedEdges'] != new[case_id]['predictedEdges']
                         or old[case_id]['sources'] != new[case_id]['sources']],
    }
