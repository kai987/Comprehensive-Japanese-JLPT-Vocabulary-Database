"""Count exact-sense example coverage and prepare a bounded local draft queue.

The summary contains aggregates only.  A queue contains dictionary context and
must stay outside the source checkout, or under its ignored data/private/.
Community levels select entries; they are not official JLPT sense labels.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

try:
    from . import expression_examples
    from . import japanese_layer as ja, japanese_learning as learning, public_catalog
    from .chinese_references import candidate_fits_entry, validate as validate_references
    from .chinese_supplements import validate as validate_supplements
    from .frozen_validation import load_lock
    from .japanese_review_priority import LEVELS, PrioritySelection
except ImportError:
    import expression_examples
    import japanese_layer as ja
    import japanese_learning as learning
    import public_catalog
    from chinese_references import candidate_fits_entry, validate as validate_references
    from chinese_supplements import validate as validate_supplements
    from frozen_validation import load_lock
    from japanese_review_priority import LEVELS, PrioritySelection


LANGUAGES = ('ja', 'zh', 'en')
COUNT_FIELDS = (
    'expressionExampleSenses', 'expressionExamplePairs',
    'entries', 'structuralSenses', 'readableSenses', 'hiddenSenses',
    'entriesWithCoreExamples', 'entriesWithBoundJapaneseExamples',
    'entriesWithAnySenseExamples', 'entriesWithBilingualLearningExamples',
    'entriesWithMissingReadableExamples', 'readableEntriesWithoutAnyExamples',
    'coreExampleSenses', 'boundJapaneseExampleSenses', 'bilingualLearningExampleSenses',
    'readableSensesWithExamples', 'readableSensesWithoutExamples',
    'readableSensesWithDisplayedExamples', 'readableSensesWithoutDisplayedExamples',
    'coreExampleRecords', 'boundJapaneseExampleRecords', 'bilingualLearningExamplePairs',
    'unalignedJapaneseExampleRecordsExcluded',
)


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _texts(rows):
    return any(ja.nonempty(row.get('text')) for row in rows)


def visible_chinese(entry, supplements=(), references=()):
    """Match readable-senses.ts and its two Chinese presentation helpers.

    Candidate placements are included only as readable text, never as evidence
    that an example belongs to the candidate sense.
    """
    senses = {sense['id']: sense for sense in entry['senses']}
    translated = {row['master_sense'] for row in entry.get('translations', [])
                  if _texts(row.get('glosses', []))}
    native = {sense['id'] for sense in entry['senses']
              if any(g['lang'] == 'zho' and ja.nonempty(g['text']) for g in sense['glosses'])}
    eligible = {sense['id'] for sense in entry['senses']
                if sense['id'] not in native and any(g['lang'] in ('eng', 'jpn')
                    and ja.nonempty(g['text']) for g in sense['glosses'])}
    supplemented = {row['sense'] for row in supplements if row['id'] == entry['id']
                    and row['sense'] in eligible and row['sense'] not in translated}
    reserved = translated | native | supplemented
    uses = Counter(row['candidate']['sense'] for row in references if row.get('candidate'))
    candidates = set()
    for row in references:
        candidate = row.get('candidate')
        if not candidate:
            continue
        no = candidate['sense']
        if no in senses and no not in reserved and uses[no] == 1 and candidate_fits_entry(candidate, senses[no], entry):
            candidates.add(no)
    return translated | supplemented | candidates


def sense_state(entry, definitions=(), notes=(), supplements=(), references=(), *, language='ja'):
    """Presentation for a validated, complete entry (not a selected pair).

    Available examples and examples displayed in the selected language are
    deliberately separate: the bilingual expression layer is visible in every mode.
    """
    ja.require(language in LANGUAGES, 'invalid example coverage language')
    senses = {sense['id'] for sense in entry['senses']}
    ja.require(len(senses) == len(entry['senses']), 'duplicate coverage sense')
    core_rows = [row for row in entry.get('examples', []) if ja.nonempty(row.get('ja'))]
    core = {row['sense'] for row in core_rows}
    bound = [row for row in definitions if row.get('status') in ('supplement', 'reviewed')]
    bound_senses = {row['sense'] for row in bound if any(ja.nonempty(text) for text in row['examples'])}
    bilingual = {row['sense'] for row in notes
                 if any(ja.nonempty(pair['ja']) and ja.nonempty(pair['zh']) for pair in row['exampleTranslations'])}
    ja.require(core <= senses and {row['sense'] for row in bound} <= senses
               and {row['sense'] for row in notes} <= senses, 'example references an unknown sense')
    readable = {sense['id'] for sense in entry['senses'] if _texts(sense['glosses'])} | core
    if language == 'ja':
        readable |= {row['sense'] for row in bound if ja.nonempty(row['text'])
                     or any(ja.nonempty(text) for text in row['examples'])}
    if language != 'en':
        readable |= visible_chinese(entry, supplements, references) | {row['sense'] for row in notes}
    pairs = entry.get('expressionExamples', [])
    expressions = {r['sense'] for r in pairs}
    ja.require(len(expressions) == len(pairs) and expressions <= readable and
               all(r['id'] == entry['id'] and ja.nonempty(r['ja']) and ja.nonempty(r['zh'])
                   for r in pairs), 'invalid expression example coverage')
    available = core | bound_senses | expressions
    displayed = core | expressions | (bound_senses if language == 'ja' else bilingual if language == 'zh' else set())
    counts = dict.fromkeys(COUNT_FIELDS, 0)
    counts.update(
        expressionExampleSenses=len(expressions), expressionExamplePairs=len(pairs),
        entries=1, structuralSenses=len(senses), readableSenses=len(readable), hiddenSenses=len(senses - readable),
        entriesWithCoreExamples=int(bool(core)), entriesWithBoundJapaneseExamples=int(bool(bound_senses)),
        entriesWithAnySenseExamples=int(bool(available)), entriesWithBilingualLearningExamples=int(bool(bilingual)),
        entriesWithMissingReadableExamples=int(bool(readable - available)),
        readableEntriesWithoutAnyExamples=int(bool(readable) and not available),
        coreExampleSenses=len(core), boundJapaneseExampleSenses=len(bound_senses),
        bilingualLearningExampleSenses=len(bilingual), readableSensesWithExamples=len(readable & available),
        readableSensesWithoutExamples=len(readable - available),
        readableSensesWithDisplayedExamples=len(readable & displayed),
        readableSensesWithoutDisplayedExamples=len(readable - displayed), coreExampleRecords=len(core_rows),
        boundJapaneseExampleRecords=sum(sum(ja.nonempty(text) for text in row['examples']) for row in bound),
        bilingualLearningExamplePairs=sum(sum(ja.nonempty(pair['ja']) and ja.nonempty(pair['zh'])
            for pair in row['exampleTranslations']) for row in notes),
        unalignedJapaneseExampleRecordsExcluded=sum(sum(ja.nonempty(text) for text in row['examples'])
            for row in definitions if row.get('status') in ('reference', 'candidate')),
    )
    return {'counts': counts, 'readable': readable, 'available': available,
            'missing': readable - available, 'displayed': displayed}


def _group(rows, key='id'):
    result = defaultdict(list)
    for row in rows:
        result[row[key]].append(row)
    return result


def catalog_rows(catalog, *, frozen_lock=None):
    """Validate the saved catalog, then stream one source/core bucket at a time."""
    path = Path(catalog)
    if not (path / 'manifest.json').is_file():
        manifest = read_json(path.parent / 'manifest.json')
        ja.require(path.name == manifest.get('version'), 'coverage version directory mismatch')
        path = path.parent
    manifest = read_json(path / 'manifest.json')
    inventory = read_json(path / public_catalog.INVENTORY)
    frozen = load_lock(frozen_lock) if frozen_lock is not None else None
    public_catalog.check(path, inventory['producer'], workers=1, frozen=frozen)
    root = path / manifest['version']
    if manifest.get('japaneseIndex') == 1:
        ja.validate_layer(root, manifest)
    learning.validate_layer(root, manifest)
    notes = _group(read_json(root / learning.FILENAME)) if manifest.get('japaneseLearning') == 1 else {}
    refs = read_json(root / 'chinese-references.json') if 'chineseReferenceCount' in manifest else []
    validate_references(refs)
    references = {row['id']: row['references'] for row in refs}
    supplement_rows = read_json(root / 'chinese-supplements.json') if 'chineseSupplementCount' in manifest else []
    validate_supplements(supplement_rows)
    supplements = _group(supplement_rows)

    expressions = expression_examples.read_layer(root, manifest)

    def rows():
        seen = set()
        for bucket in range(256):
            definitions = {row['id']: row['definitions'] for row in
                read_json(root / 'japanese/entries' / f'{bucket}.json')} if manifest.get('japaneseIndex') == 1 else {}
            for core_bucket in range(bucket, 1024, 256):
                core = root / 'entries' / f'{core_bucket}.json'
                if not core.is_file():
                    continue
                for entry in read_json(core):
                    eid = entry['id']
                    ja.require(ja.positive(eid) and eid % 1024 == core_bucket and eid not in seen,
                               'invalid or duplicate coverage entry')
                    seen.add(eid)
                    if eid in expressions:
                        entry['expressionExamples'] = expressions[eid]
                    yield entry, definitions.get(eid, []), notes.get(eid, []), supplements.get(eid, []), references.get(eid, [])
        ja.require(len(seen) == manifest['entries'], 'coverage entry count differs from manifest')

    identity = {'version': manifest['version'], 'snapshot': manifest['snapshot'],
                'sourceDate': manifest['created'], 'producer': inventory['producer'],
                'inventorySha256': hashlib.sha256((path / public_catalog.INVENTORY).read_bytes()).hexdigest(),
                'frozenLockSha256': hashlib.sha256(Path(frozen_lock).read_bytes()).hexdigest() if frozen_lock else None,
                'manifestSourceExampleEntries': manifest.get('exampleCount')}
    return rows(), identity


def measure(rows, *, language='ja', queue_limit=0, levels=(), priority=None,
            prefer_level=None, only_priority=False):
    """Measure validated rows; selection never changes aggregate denominators."""
    ja.require(language in LANGUAGES, 'invalid example coverage language')
    ja.require(type(queue_limit) is int and 0 <= queue_limit <= 5000, 'example queue limit must be 0..5000')
    ja.require(all(level in LEVELS for level in levels), 'invalid example queue level')
    selection = PrioritySelection(priority, prefer_level, only_priority)
    groups = {key: Counter(dict.fromkeys(COUNT_FIELDS, 0)) for key in ('all', *LEVELS, 'untagged')}
    for entry, definitions, notes, supplements, references in rows:
        state = sense_state(entry, definitions, notes, supplements, references, language=language)
        tagged = {row['level'] for row in entry.get('levels', []) if row['level'] in LEVELS}
        for key in ('all', *(sorted(tagged) if tagged else ['untagged'])):
            groups[key].update(state['counts'])
        selection.observe(entry)
        if not queue_limit or (levels and not tagged.intersection(levels)):
            continue
        for sense in entry['senses']:
            if sense['id'] not in state['missing']:
                continue
            allowed = ja.sense_pairs(entry, sense)
            if not allowed:
                continue
            target_hash = ja.source_hash(entry, sense)
            item = {'kind': 'missing', 'id': entry['id'], 'sense': sense['id'],
                    'forms': entry['forms'], 'readings': entry['readings'], 'levels': sorted(tagged),
                    'pairs': ja.pair_objects(allowed), 'targetHash': target_hash,
                    'target': ja.source_projection(entry, sense),
                    'chineseTranslations': [row for row in entry.get('translations', []) if row['master_sense'] == sense['id']],
                    'chineseSupplements': [row for row in supplements if row['sense'] == sense['id']],
                    'draft': {'id': entry['id'], 'sense': sense['id'], 'targetHash': target_hash,
                              'text': '', 'examples': [], 'method': 'ai_assisted', 'reviewStatus': 'unreviewed'}}
            selection.offer(entry, item, queue_limit)
    result = {}
    for key, counts in groups.items():
        denominator = counts['readableSenses']
        result[key] = {**counts, 'readableExampleCoveragePercent':
            round(100 * counts['readableSensesWithExamples'] / denominator, 4) if denominator else None}
    metadata = selection.metadata()
    public_selection = {key: metadata[key] for key in
        ('priorityFileSha256', 'preferLevel', 'onlyPriority', 'priorityWordCount', 'matchedPriorityWords')}
    public_selection.update(filterLevels=sorted(set(levels)), limit=queue_limit,
                            unmatchedPriorityWordCount=len(metadata['unmatchedPriorityWords']))
    report = {
        'schema': 1, 'method': 'exact-sense-example-coverage-v1', 'language': language,
        'scope': 'Complete entry details, without a selected spelling/reading pair.',
        'counts': result,
        'selection': public_selection,
        'notes': [
            'Readable senses follow web/src/readable-senses.ts, including Chinese side layers and Japanese learning notes.',
            'Available examples include original examples, bound Japanese supplements and verified links to unreviewed expression pairs. Reference/candidate source examples are excluded.',
            'Displayed examples reflect the chosen language: ja uses core and bound Japanese examples; zh uses core and bilingual learning examples; en uses core examples. Every mode also displays the separate Japanese-Chinese expression pairs.',
            'Bilingual learning counts cover the existing learning notes. Expression pairs have their own counts. Core Japanese-English examples do not count as Chinese translations.',
            'Record counts retain source associations; sense counts deduplicate by entry ID and sense ID. Shared sentences are not globally deduplicated.',
            'Community N1-N5 labels are entry tags, not official JLPT lists or verified examination-sense assignments. An entry with several tags is counted once in each relevant group.',
            'manifest.exampleCount counts source-example entries, not covered senses. Hidden structural senses remain separate from readable missing senses.',
            'Queue ranking and automated validation are not human semantic review; generated drafts remain unreviewed.',
        ],
    }
    items = selection.items()
    return report, {'schema': 1, 'language': language, 'selected': len(items), 'selection': metadata, 'items': items,
                    'note': 'LOCAL DICTIONARY CONTEXT: do not commit or publish this queue. Fill original text, preserve targetHash and pair scope, and independently check meaning and usage.'}


def audit(catalog, *, frozen_lock=None, **options):
    rows, identity = catalog_rows(catalog, frozen_lock=frozen_lock)
    report, queue = measure(rows, **options)
    ja.require(report['counts']['all']['entriesWithCoreExamples'] == identity['manifestSourceExampleEntries'],
               'source-example entry count differs from manifest')
    return {**report, **identity}, {**queue, **identity}


def private_queue_path(path):
    """Avoid accidentally publishing raw dictionary context with a report."""
    path = Path(path).resolve()
    checkout = Path(__file__).resolve().parents[1]
    ja.require(not path.is_relative_to(checkout) or path.is_relative_to(checkout / 'data/private'),
               'dictionary queue must be outside the checkout or under ignored data/private/')
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('catalog', type=Path)
    parser.add_argument('--language', choices=LANGUAGES, default='ja')
    parser.add_argument('--output', type=Path, help='Aggregate JSON output; defaults to stdout')
    parser.add_argument('--queue', type=Path, help='Optional LOCAL missing-sense queue (never commit it)')
    parser.add_argument('--limit', type=int, default=200)
    parser.add_argument('--level', choices=LEVELS, action='append', default=[], help='Filter queue only; may be repeated')
    parser.add_argument('--prefer-level', choices=LEVELS)
    parser.add_argument('--priority-file', type=Path)
    parser.add_argument('--only-priority', action='store_true')
    parser.add_argument('--frozen-lock', type=Path, help='Explicit historical source-pair or catalog lock')
    args = parser.parse_args()
    try:
        queue_path = private_queue_path(args.queue) if args.queue else None
        ja.require(not args.output or not queue_path or args.output.resolve() != queue_path,
                   'aggregate and private queue outputs must be different')
        report, queue = audit(args.catalog, language=args.language, frozen_lock=args.frozen_lock,
            queue_limit=args.limit if queue_path else 0, levels=args.level,
            priority=args.priority_file, prefer_level=args.prefer_level, only_priority=args.only_priority)
        encoded = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(encoded, encoding='utf-8')
        else:
            print(encoded, end='')
        if queue_path:
            queue_path.parent.mkdir(parents=True, exist_ok=True)
            queue_path.write_text(json.dumps(queue, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f'Example coverage failed: {error}\n')


if __name__ == '__main__':
    main()
