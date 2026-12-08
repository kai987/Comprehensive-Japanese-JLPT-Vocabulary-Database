"""Offline, fingerprinted review batches; decisions never confer human approval.

The public catalog is the only context source.  Queue priorities explain item
selection, not semantic correspondence.  Historical contexts and fingerprints
are immutable; rechecking reports changed evidence without refreshing it.
"""
from __future__ import annotations

import importlib
import json
from collections import Counter
from copy import deepcopy
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

try:
    from . import japanese_layer as layer
    from . import chinese_references, chinese_supplements
except ImportError:
    import japanese_layer as layer
    import chinese_references
    import chinese_supplements

SCHEMA = 1
KINDS = frozenset(('missing', 'candidates', 'unreviewed'))
DECISIONS = ('pending', 'drafted', 'ambiguous', 'rejected', 'deferred')
FRESHNESS = ('current', 'stale', 'missing')
PUBLIC_ENTRY_FIELDS = frozenset(('id', 'forms', 'readings', 'pairs', 'senses',
                                 'translations', 'examples', 'notes', 'levels'))
CONTEXT_FIELDS = frozenset(('entry', 'japaneseDefinitions', 'japaneseSources',
                            'chineseReferences', 'chineseSupplements'))
BATCH_FIELDS = frozenset(('schema', 'type', 'batchId', 'catalog', 'queue', 'contexts',
                          'items', 'scope', 'batchHash'))
ITEM_FIELDS = frozenset(('itemId', 'queueItem', 'targetSenses', 'fingerprints',
                         'decision', 'note', 'draft', 'history'))
QUEUE_COUNTS = frozenset(('entries', 'visibleSenses', 'nativeJapaneseSenses',
                          'supplementedSenses', 'reviewedAlignedSenses', 'missingSenses',
                          'candidateDefinitions', 'candidateTargets', 'unreviewedDefinitions',
                          'sensesWithoutVisibleGloss'))
SELECTION_FIELDS = frozenset(('schema', 'title', 'priorityFileSha256', 'preferLevel',
                              'onlyPriority', 'priorityWordCount', 'matchedPriorityWords',
                              'unmatchedPriorityWords', 'ordering', 'note'))
BATCH_SCOPE = 'Public catalog context only. Priority is selection evidence. Decisions and AI-assisted drafts are not human approval.'


def _review():
    # japanese_review owns CLI integration. Lazy imports also support -m usage.
    return importlib.import_module((__package__ + '.' if __package__ else '') + 'japanese_review')


def _copy(value):
    try:
        return json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))
    except (TypeError, ValueError) as error:
        raise ValueError('review batch input must contain finite JSON values') from error


def _same(left, right):
    return layer.canonical(left) == layer.canonical(right)


def _fields(value, required, optional=()):
    return isinstance(value, dict) and set(required) <= value.keys() <= set(required) | set(optional)


def _natural(value):
    return type(value) is int and value >= 0


def _strings(value, *, nonempty=False):
    return (isinstance(value, list) and (not nonempty or bool(value))
            and all(layer.nonempty(item) for item in value))


def _public_url(value):
    if not layer.nonempty(value) or any(char.isspace() for char in value):
        return False
    try:
        parsed = urlsplit(value)
        return parsed.scheme == 'https' and bool(parsed.hostname) and not parsed.username and not parsed.password
    except ValueError:
        return False


def _priority_word(word, *, with_tier=False):
    fields = {'id', 'form', 'reading', 'reason', 'sourceUrl'} | ({'tier'} if with_tier else set())
    layer.require(_fields(word, fields) and layer.positive(word['id'])
                  and all(layer.nonempty(word[key]) for key in ('form', 'reading', 'reason'))
                  and _public_url(word['sourceUrl'])
                  and (not with_tier or type(word['tier']) is int and word['tier'] in (0, 1)),
                  'invalid review priority word fields or public source URL')


def _validate_selection(value):
    layer.require(_fields(value, SELECTION_FIELDS) and type(value['schema']) is int and value['schema'] == 1
                  and value['preferLevel'] in (None, 'N1', 'N2', 'N3', 'N4', 'N5')
                  and type(value['onlyPriority']) is bool
                  and _natural(value['priorityWordCount']) and value['priorityWordCount'] <= 5000
                  and _natural(value['matchedPriorityWords'])
                  and value['matchedPriorityWords'] <= value['priorityWordCount']
                  and isinstance(value['unmatchedPriorityWords'], list)
                  and len(value['unmatchedPriorityWords']) == value['priorityWordCount'] - value['matchedPriorityWords']
                  and layer.nonempty(value['ordering']) and layer.nonempty(value['note']),
                  'invalid review selection metadata')
    present = value['priorityFileSha256'] is not None
    layer.require((layer.fingerprint(value['priorityFileSha256']) and layer.nonempty(value['title'])) if present
                  else value['title'] is None and value['priorityWordCount'] == 0 and not value['onlyPriority'],
                  'invalid review selection provenance')
    seen = set()
    for word in value['unmatchedPriorityWords']:
        _priority_word(word, with_tier=True)
        identity = (word['id'], word['form'], word['reading'])
        layer.require(identity not in seen, 'duplicate unmatched review priority word')
        seen.add(identity)


def _validate_queue_metadata(value, *, report=False):
    required = {'schema', 'kind', 'selected', 'counts'} | ({'version', 'snapshot', 'items', 'note'} if report else set())
    layer.require(_fields(value, required, {'selection'}) and type(value['schema']) is int and value['schema'] == 1
                  and value['kind'] in {'all', *KINDS} and _natural(value['selected']) and value['selected'] <= 5000
                  and _fields(value['counts'], QUEUE_COUNTS)
                  and all(_natural(n) for n in value['counts'].values()), 'invalid schema-1 review queue metadata')
    if report:
        layer.require(isinstance(value['items'], list) and value['selected'] == len(value['items'])
                      and isinstance(value['note'], str), 'invalid schema-1 review queue items')
    if 'selection' in value:
        _validate_selection(value['selection'])


def _validate_context(context, entry_id):
    """Validate each distinct archived/current entry once, before item reuse."""
    layer.require(_fields(context, CONTEXT_FIELDS), 'invalid review context fields')
    entry = context['entry']
    layer.require(_fields(entry, {'id', 'forms', 'readings', 'pairs', 'senses'},
                          PUBLIC_ENTRY_FIELDS - {'id', 'forms', 'readings', 'pairs', 'senses'})
                  and layer.positive(entry['id']) and str(entry['id']) == entry_id
                  and _strings(entry['forms']) and _strings(entry['readings'], nonempty=True),
                  'review contexts require valid public entries, not private evidence')
    actual = layer.pairs(entry['pairs'])
    layer.require(all(form in entry['forms'] + entry['readings'] and reading in entry['readings']
                      for form, reading in actual), 'review context pair is outside its actual forms/readings')
    layer.require(isinstance(entry['senses'], list) and bool(entry['senses']), 'invalid review context senses')
    previous, senses = 0, {}
    for sense in entry['senses']:
        layer.require(_fields(sense, {'id', 'glosses', 'pos', 'restrictions', 'notes'})
                      and layer.positive(sense['id']) and sense['id'] > previous
                      and _strings(sense['pos']) and isinstance(sense['notes'], list)
                      and all(isinstance(note, str) for note in sense['notes'])
                      and isinstance(sense['glosses'], list), 'invalid or duplicate review context sense ID/schema')
        for gloss in sense['glosses']:
            layer.require(_fields(gloss, {'lang', 'text'}, {'kind'}) and gloss['lang'] in {'eng', 'jpn', 'zho'}
                          and isinstance(gloss['text'], str)
                          and (gloss.get('kind') is None or isinstance(gloss['kind'], str)),
                          'invalid review context gloss')
        layer.sense_pairs(entry, sense)
        previous = sense['id']
        senses[previous] = sense
    for key in ('translations', 'examples', 'notes', 'levels'):
        layer.require(isinstance(entry.get(key, []), list), 'invalid public review context list')
    for row in entry.get('translations', []):
        layer.require(_fields(row, {'master_sense', 'glosses', 'review_status'}, {'source_id', 'source_sense'})
                      and layer.positive(row['master_sense']) and row['master_sense'] in senses
                      and layer.nonempty(row['review_status']) and isinstance(row['glosses'], list)
                      and all(_fields(gloss, {'text'}) and isinstance(gloss['text'], str) for gloss in row['glosses'])
                      and ('source_id' not in row or isinstance(row['source_id'], str))
                      and ('source_sense' not in row or _natural(row['source_sense'])), 'invalid public Chinese translation context')
    for row in entry.get('examples', []):
        layer.require(_fields(row, {'sense', 'source_type', 'source_id', 'ja', 'en', 'target'})
                      and layer.positive(row['sense']) and row['sense'] in senses
                      and all(isinstance(row[key], str) for key in ('source_type', 'source_id', 'ja', 'en', 'target')),
                      'invalid public review example context')
    for row in entry.get('notes', []):
        layer.require(_fields(row, {'id', 'source_table', 'source_key', 'locale', 'data', 'review_status'})
                      and layer.positive(row['id'])
                      and row['source_table'] in {'zh_variant_note', 'word_relations_analysis', 'verb_pairs_note', 'cn_contrast'}
                      and all(isinstance(row[key], str) for key in ('source_key', 'locale', 'review_status')),
                      'invalid public review note context')
    for row in entry.get('levels', []):
        layer.require(_fields(row, {'source', 'level'}) and layer.nonempty(row['source'])
                      and row['level'] in {'N1', 'N2', 'N3', 'N4', 'N5'}, 'invalid public review level context')
    credits = layer.validate_credits(context['japaneseSources'])
    layer.require(credits == layer.CREDIT_IDS, 'incomplete Japanese review context attribution')
    definitions = context['japaneseDefinitions']
    layer.require(isinstance(definitions, list), 'invalid Japanese review context definitions')
    previous_key = ''
    for definition in definitions:
        layer.validate_definition(definition, entry, credits)
        layer.require(definition['key'] > previous_key, 'duplicate or unordered Japanese review context definition')
        previous_key = definition['key']
    refs = context['chineseReferences']
    layer.require(isinstance(refs, list), 'invalid Chinese review context references')
    chinese_references.validate([{'id': entry['id'], 'references': refs}] if refs else [])
    for ref in refs:
        candidate = ref.get('candidate')
        if candidate:
            layer.require(candidate['sense'] in senses
                          and chinese_references.candidate_fits_entry(candidate, senses[candidate['sense']], entry),
                          'Chinese review candidate is outside its target context')
    supplements = chinese_supplements.validate(context['chineseSupplements'])
    layer.require(supplements.keys() <= {entry['id']}, 'Chinese review supplement belongs to another entry')
    chinese_supplements.validate_entry(entry, supplements.get(entry['id'], {}))


def _seal(batch):
    batch['batchHash'] = layer.digest({k: v for k, v in batch.items() if k != 'batchHash'})
    return batch


def _identity(item):
    layer.require(isinstance(item, dict) and item.get('kind') in KINDS
                  and layer.positive(item.get('id')), 'invalid review queue item identity')
    identity = {'kind': item['kind'], 'id': item['id']}
    if item['kind'] == 'missing':
        layer.require(layer.positive(item.get('sense')), 'missing review item needs a target sense')
        identity['sense'] = item['sense']
    else:
        source = item.get('source')
        layer.require(isinstance(source, dict) and layer.nonempty(source.get('key')),
                      'source review item needs its original definition')
        identity['sourceKey'] = source['key']
    return identity


def _source(context, identity):
    return next((d for d in context['japaneseDefinitions']
                 if d['key'] == identity.get('sourceKey')), None)


def _target_ids(context, identity):
    if 'sense' in identity:
        return [identity['sense']]
    source = _source(context, identity)
    layer.require(source is not None, 'review queue source no longer exists')
    if source['status'] == 'candidate':
        return sorted(c['sense'] for c in source['candidates'])
    if 'sense' in source:
        return [source['sense']]
    return sorted(s['id'] for s in context['entry']['senses'])


def _fingerprints(context, identity, target_senses):
    if context is None:
        return None
    source = _source(context, identity)
    entry = context['entry']
    senses = {s['id']: s for s in entry['senses']}
    return {
        'sourceHash': source['sourceHash'] if source else None,
        'targetHashes': [{'sense': number,
                          'targetHash': layer.source_hash(entry, senses[number]) if number in senses else None}
                         for number in target_senses],
        'contextHash': layer.digest(context),
    }


def _chinese_rows(root, manifest, needed, kind):
    if not needed:
        return []
    count_field = 'chineseReferenceCount' if kind == 'references' else 'chineseSupplementCount'
    if manifest.get('chineseIndex') == 1:
        paths = [root / 'chinese' / kind / f'{bucket}.json'
                 for bucket in sorted({eid % 64 for eid in needed})]
    else:
        path = root / f'chinese-{kind}.json'
        layer.require(path.is_file() or not manifest.get(count_field),
                      'declared Chinese review context is missing')
        paths = [path] if path.is_file() else []
    result = []
    for path in paths:
        layer.require(path.is_file(), 'declared Chinese review context is missing')
        rows = _review().read_json(path)
        if kind == 'references':
            chinese_references.validate(rows)
        else:
            chinese_supplements.validate(rows)
        result.extend(row for row in rows if row['id'] in needed)
    return result


def _load_contexts(catalog, needed):
    root, manifest = _review().catalog_root(catalog)
    layer.require(manifest.get('mode') == 'public', 'review contexts require a public catalog')
    credits = _review().read_json(root / layer.SOURCES)
    definitions, entries = {}, {}
    for bucket in sorted({eid % layer.BUCKET_COUNT for eid in needed}):
        for row in _review().read_json(root / 'japanese/entries' / f'{bucket}.json'):
            if row['id'] in needed:
                definitions[row['id']] = row['definitions']
    for bucket in sorted({eid % 1024 for eid in needed}):
        path = root / 'entries' / f'{bucket}.json'
        if path.is_file():
            for entry in _review().read_json(path):
                if entry['id'] in needed:
                    layer.require(entry['id'] not in entries and set(entry) <= PUBLIC_ENTRY_FIELDS,
                                  'review batches require unique public entries, not private evidence')
                    entries[entry['id']] = entry
    refs = _chinese_rows(root, manifest, needed, 'references')
    supplements = _chinese_rows(root, manifest, needed, 'supplements')
    contexts = {}
    for eid, entry in entries.items():
        extra = [row for row in supplements if row['id'] == eid]
        chinese_supplements.validate_entry(entry, {row['sense']: row for row in extra})
        contexts[str(eid)] = {
            'entry': entry,
            'japaneseDefinitions': definitions.get(eid, []),
            'japaneseSources': credits,
            'chineseReferences': [ref for row in refs if row['id'] == eid for ref in row['references']],
            'chineseSupplements': extra,
        }
        _validate_context(contexts[str(eid)], str(eid))
    return manifest, _copy(contexts)


def _check_priority(item, context):
    priority = item['priority']
    layer.require(_fields(priority, {'tier', 'order', 'reasons', 'words'})
                  and type(priority['tier']) is int and priority['tier'] in (0, 1, 2, 3)
                  and _natural(priority['order']) and priority['order'] <= 5000
                  and _strings(priority['reasons']) and isinstance(priority['words'], list)
                  and len(priority['words']) <= 5000, 'invalid review item priority metadata')
    entry = context['entry']
    allowed = ({(p['form'], p['reading']) for p in item['source']['pairs']} if 'source' in item
               else layer.sense_pairs(entry, next(s for s in entry['senses'] if s['id'] == item['sense'])))
    identities = set()
    for word in priority['words']:
        _priority_word(word)
        identity = (word['id'], word['form'], word['reading'])
        layer.require(word['id'] == entry['id'] and (word['form'], word['reading']) in allowed
                      and identity not in identities, 'review priority word is outside the actual item pair scope')
        identities.add(identity)
    if priority['tier'] <= 1:
        layer.require(bool(priority['words']) and priority['reasons'] == list(dict.fromkeys(
            word['reason'] for word in priority['words'])), 'invalid explicit review priority evidence')
    else:
        layer.require(not priority['words'] and (priority['tier'] == 2 or not priority['reasons']),
                      'invalid fallback review priority evidence')


def _check_queue_context(item, context, identity):
    extra = {'sense', 'target'} if identity['kind'] == 'missing' else {'source', 'targets'} if identity['kind'] == 'candidates' else {'source', 'target'}
    layer.require(_fields(item, {'kind', 'id', 'forms', 'readings', 'draft'} | extra, {'priority'}),
                  'invalid review queue item fields')
    entry = context['entry']
    layer.require(_same(item.get('forms'), entry['forms'])
                  and _same(item.get('readings'), entry['readings']),
                  'review queue identity changed; regenerate the queue')
    source = _source(context, identity)
    if 'sourceKey' in identity:
        layer.require(source is not None and _same(item['source'], source),
                      'review queue source changed; regenerate the queue')
    senses = {s['id']: s for s in entry['senses']}
    target_ids = _target_ids(context, identity)
    layer.require(bool(target_ids) and all(number in senses for number in target_ids),
                  'review queue target no longer exists')
    if identity['kind'] == 'candidates':
        layer.require(source['status'] == 'candidate', 'review item is no longer a candidate')
        expected = [{'sense': c['sense'], 'targetHash': c['targetHash'],
                     'sharedGlosses': c['sharedGlosses'],
                     'context': layer.source_projection(entry, senses[c['sense']])}
                    for c in source['candidates']]
        layer.require(_same(item.get('targets'), expected),
                      'review queue targets changed; regenerate the queue')
    elif identity['kind'] == 'missing' or source['status'] == 'supplement':
        expected = layer.source_projection(entry, senses[target_ids[0]])
        layer.require(_same(item.get('target'), expected),
                      'review queue target changed; regenerate the queue')
    else:
        expected = {'senses': [layer.source_projection(entry, sense)['sense'] for sense in entry['senses']]}
        layer.require(_same(item.get('target'), expected),
                      'review queue target context changed; regenerate the queue')
    if identity['kind'] == 'missing':
        sense = senses[target_ids[0]]
        layer.require(bool(layer.sense_pairs(entry, sense))
                      and any(layer.nonempty(g['text']) for g in sense['glosses'])
                      and not any(g['lang'] == 'jpn' and layer.nonempty(g['text']) for g in sense['glosses'])
                      and not any(d.get('sense') == sense['id'] and d['status'] in {'supplement', 'reviewed'}
                                  for d in context['japaneseDefinitions']), 'review queue target is not missing Japanese')
        draft = _review().supplement_draft(entry, sense)
    else:
        layer.require(source['reviewStatus'] == 'unreviewed', 'review queue source is already reviewed')
        draft = (_review().supplement_draft(entry, senses[target_ids[0]], source) if source['status'] == 'supplement'
                 else _review().reference_draft(entry, source))
    layer.require(_same(item['draft'], draft), 'review queue draft template changed; regenerate the queue')
    if 'priority' in item:
        _check_priority(item, context)
    return target_ids


def _validate_saved_decision(event, identity, target_ids, context):
    layer.require(isinstance(event, dict) and set(event) == {'decision', 'note', 'draft'}
                  and event['decision'] in DECISIONS and isinstance(event['note'], str),
                  'invalid review batch decision history')
    draft = event['draft']
    if event['decision'] != 'drafted':
        layer.require(draft is None, 'only drafted decisions may contain an editorial draft')
        return
    layer.require(isinstance(draft, dict) and draft.get('reviewStatus') == 'unreviewed'
                  and not (layer.REVIEW_FIELDS & draft.keys()),
                  'batch decisions cannot grant human approval')
    layer.require(draft.get('id') == identity['id'] and draft.get('sense') in target_ids,
                  'saved editorial draft is outside this review item scope')
    edits = layer.validate_editorial([draft])
    layer.require(_same(edits[0], draft), 'saved editorial draft was not normalized by check')
    values = layer.apply_editorial(context['entry'], context['japaneseDefinitions'], edits)
    for definition in values:
        layer.validate_definition(definition, context['entry'])


def _validate_batch(value):
    layer.require(_fields(value, BATCH_FIELDS) and type(value.get('schema')) is int
                  and value['schema'] == SCHEMA and value.get('type') == 'japanese-review-batch',
                  'unsupported Japanese review batch')
    layer.require(layer.nonempty(value.get('batchId')) and len(value['batchId']) <= 128,
                  'invalid Japanese review batch ID')
    layer.require(layer.fingerprint(value.get('batchHash'))
                  and value['batchHash'] == layer.digest({k: v for k, v in value.items() if k != 'batchHash'}),
                  'review batch fingerprint changed; use the decision API')
    layer.require(isinstance(value.get('items'), list) and len(value['items']) <= 5000
                  and isinstance(value.get('contexts'), dict), 'invalid review batch items or contexts')
    catalog = value['catalog']
    layer.require(_fields(catalog, {'version', 'snapshot'}) and isinstance(catalog['version'], str)
                  and len(catalog['version']) == 20 and all(c in '0123456789abcdef' for c in catalog['version'])
                  and layer.fingerprint(catalog['snapshot']) and value['scope'] == BATCH_SCOPE,
                  'invalid review batch catalog or scope')
    _validate_queue_metadata(value['queue'])
    layer.require(value['queue']['selected'] == len(value['items']), 'review batch queue count changed')
    for entry_id, context in value['contexts'].items():
        _validate_context(context, entry_id)
    seen = set()
    for item in value['items']:
        layer.require(_fields(item, ITEM_FIELDS), 'invalid review batch item fields')
        identity = _identity(item['queueItem'])
        layer.require((value['queue']['kind'] == 'all' or value['queue']['kind'] == identity['kind'])
                      and ('selection' in value['queue']) == ('priority' in item['queueItem']),
                      'review batch queue selection metadata differs from its items')
        item_id = layer.digest(identity)
        layer.require(item.get('itemId') == item_id and item_id not in seen,
                      'invalid or duplicate review batch item')
        seen.add(item_id)
        context = value['contexts'].get(str(identity['id']))
        layer.require(context is not None, 'review batch original context is missing')
        target_ids = _check_queue_context(item['queueItem'], context, identity)
        layer.require(item.get('targetSenses') == target_ids
                      and _same(item.get('fingerprints'), _fingerprints(context, identity, target_ids)),
                      'review batch original fingerprints do not match its context')
        layer.require(isinstance(item.get('history'), list), 'invalid review batch decision history')
        _validate_saved_decision({key: item.get(key) for key in ('decision', 'note', 'draft')},
                                 identity, target_ids, context)
        for event in item['history']:
            _validate_saved_decision(event, identity, target_ids, context)
        if item['history']:
            event = item['history'][-1]
            layer.require(all(_same(event.get(k), item.get(k)) for k in ('decision', 'note', 'draft')),
                          'review batch decision does not match its history')
        else:
            layer.require(item['decision'] == 'pending' and not item['note'] and item['draft'] is None,
                          'review batch decision history is missing')
    layer.require(set(value['contexts']) == {str(_identity(item['queueItem'])['id']) for item in value['items']},
                  'review batch contains unrelated contexts')
    return value


def create_batch(catalog, queue_report, *, batch_id):
    """Freeze a schema-1 queue and its public context; no items are approved."""
    layer.require(layer.nonempty(batch_id) and len(batch_id) <= 128, 'invalid Japanese review batch ID')
    queue_report = _copy(queue_report)
    _validate_queue_metadata(queue_report, report=True)
    identities = [_identity(item) for item in queue_report['items']]
    manifest, contexts = _load_contexts(catalog, {identity['id'] for identity in identities})
    layer.require(queue_report.get('version') == manifest['version']
                  and queue_report.get('snapshot') == manifest.get('snapshot'),
                  'review queue catalog changed; regenerate the queue')
    items = []
    for row, identity in zip(queue_report['items'], identities):
        context = contexts.get(str(identity['id']))
        layer.require(context is not None, 'review queue entry no longer exists')
        target_ids = _check_queue_context(row, context, identity)
        items.append({'itemId': layer.digest(identity), 'queueItem': row,
                      'targetSenses': target_ids,
                      'fingerprints': _fingerprints(context, identity, target_ids),
                      'decision': 'pending', 'note': '', 'draft': None, 'history': []})
    batch = {'schema': SCHEMA, 'type': 'japanese-review-batch', 'batchId': batch_id,
             'catalog': {'version': manifest['version'], 'snapshot': manifest.get('snapshot')},
             'queue': {k: queue_report[k] for k in ('schema', 'kind', 'selected', 'counts', 'selection') if k in queue_report},
             'contexts': contexts, 'items': items,
             'scope': BATCH_SCOPE}
    return _validate_batch(_seal(batch))


def _recheck(batch, manifest, contexts):
    results = []
    for item in batch['items']:
        identity = _identity(item['queueItem'])
        context = contexts.get(str(identity['id']))
        current = _fingerprints(context, identity, item['targetSenses'])
        changed, missing = [], context is None
        if context is None:
            changed.append('entry_missing')
        else:
            if 'sourceKey' in identity and _source(context, identity) is None:
                missing = True
                changed.append('source_missing')
            if current['sourceHash'] != item['fingerprints']['sourceHash']:
                changed.append('sourceHash')
            for old, new in zip(item['fingerprints']['targetHashes'], current['targetHashes']):
                if new['targetHash'] is None:
                    missing = True
                    changed.append('target_missing:' + str(new['sense']))
                elif old['targetHash'] != new['targetHash']:
                    changed.append('targetHash:' + str(new['sense']))
            if current['contextHash'] != item['fingerprints']['contextHash']:
                changed.append('contextHash')
        status = 'missing' if missing else 'stale' if changed else 'current'
        results.append({'itemId': item['itemId'], 'status': status, 'decision': item['decision'],
                        'decisionAppliesToCurrentEvidence': status == 'current',
                        'changed': changed, 'original': deepcopy(item['fingerprints']), 'current': current})
    counts = Counter(row['status'] for row in results)
    return {'schema': SCHEMA, 'batchId': batch['batchId'], 'batchHash': batch['batchHash'],
            'originalCatalog': deepcopy(batch['catalog']),
            'currentCatalog': {'version': manifest['version'], 'snapshot': manifest.get('snapshot')},
            'counts': {state: counts[state] for state in FRESHNESS}, 'items': results,
            'note': 'No original fingerprint or decision has been updated. Stale and missing items require a new queue and explicit recheck; no review status is granted.'}


def recheck_batch(catalog, batch):
    """Return current/stale/missing findings; never mutate or rebase the batch."""
    _validate_batch(batch)
    manifest, contexts = _load_contexts(catalog, {_identity(row['queueItem'])['id'] for row in batch['items']})
    return _recheck(batch, manifest, contexts)


def record_decision(catalog, batch, item_id, *, decision, note='', draft=None):
    """Record one decision through the same atomic checks as a bulk update."""
    return record_decisions(catalog, batch, [{'itemId': item_id, 'decision': decision,
                                             'note': note, 'draft': draft}])


def record_decisions(catalog, batch, updates):
    """Atomically record decisions with one context load and one draft check.

    Human alignments and human review metadata belong to the existing approve
    workflow. No input batch or update is mutated, even when one update fails.
    """
    _validate_batch(batch)
    updates = _copy(updates)
    layer.require(isinstance(updates, list) and 0 < len(updates) <= 5000,
                  'review decision updates must be a nonempty array of at most 5000 items')
    items = {row['itemId']: row for row in batch['items']}
    seen, events, drafts, draft_positions = set(), [], [], []
    for update in updates:
        layer.require(isinstance(update, dict)
                      and {'itemId', 'decision'} <= update.keys() <= {'itemId', 'decision', 'note', 'draft'},
                      'invalid review decision update fields')
        item_id = update['itemId']
        layer.require(isinstance(item_id, str) and item_id in items, 'unknown review batch item')
        layer.require(item_id not in seen, 'duplicate review decision item ID')
        seen.add(item_id)
        item = items[item_id]
        decision, note, draft = update['decision'], update.get('note', ''), update.get('draft')
        layer.require(decision in DECISIONS and isinstance(note, str) and len(note) <= 10000,
                      'invalid review decision or note')
        if decision == 'drafted':
            layer.require(isinstance(draft, dict), 'drafted decision requires a completed editorial object')
            layer.require(draft.get('reviewStatus', 'unreviewed') == 'unreviewed'
                          and not (layer.REVIEW_FIELDS & draft.keys()),
                          'batch decisions cannot grant human approval; use the existing approve workflow')
            identity = _identity(item['queueItem'])
            layer.require(draft.get('id') == identity['id'] and draft.get('sense') in item['targetSenses'],
                          'editorial draft is outside this review item scope')
            draft_positions.append(len(events))
            drafts.append(draft)
        else:
            layer.require(draft is None, 'only drafted decisions accept an editorial object')
        events.append({'decision': decision, 'note': note, 'draft': None})
    manifest, contexts = _load_contexts(catalog, {_identity(row['queueItem'])['id'] for row in batch['items']})
    findings = {row['itemId']: row for row in _recheck(batch, manifest, contexts)['items']}
    layer.require(all(findings[item_id]['status'] == 'current' for item_id in seen),
                  'review evidence is stale or missing; regenerate and recheck')
    if drafts:
        checked = _review().check(catalog, drafts)
        for position, draft in zip(draft_positions, checked):
            events[position]['draft'] = draft
    result = deepcopy(batch)
    selected = {row['itemId']: row for row in result['items']}
    for update, event in zip(updates, events):
        selected[update['itemId']].update(deepcopy(event))
        selected[update['itemId']]['history'].append(deepcopy(event))
    return _validate_batch(_seal(result))


def _text(value):
    return escape(str(value), quote=True)


def _json(value):
    return '<pre>' + _text(json.dumps(value, ensure_ascii=False, indent=2)) + '</pre>'


def _link(url, label):
    try:
        parsed = urlsplit(url)
        valid = parsed.scheme == 'https' and bool(parsed.netloc) and not parsed.username and not parsed.password
    except (TypeError, ValueError):
        valid = False
    return '<a href="' + _text(url) + '" rel="noreferrer">' + _text(label) + '</a>' if valid else _text(label)


def _context_html(context, identity, target_senses):
    if context is None:
        return '<p>当前目录中不存在该词条；原始上下文仍保留在下方。</p>'
    entry = context['entry']
    sources = {row['id']: row for row in context['japaneseSources']}
    definitions = context['japaneseDefinitions']
    if 'sourceKey' in identity:
        definitions = [row for row in definitions if row['key'] == identity['sourceKey']]
    japanese = []
    for row in definitions:
        credit = sources[row['source']]
        japanese.append('<section><h4>' + _text(row['key']) + '</h4><p lang="ja">' + _text(row['text']) + '</p>'
                        '<p>' + _text(row['status'] + ' / ' + row['method'] + ' / ' + row['reviewStatus']) + '</p>'
                        '<p>' + _link(credit['url'], credit['name']) + ' · ' + _link(credit['licenseUrl'], credit['license']) + '</p>'
                        + _json({'pairs': row['pairs'], 'candidateTargets': row.get('candidates', []),
                                 'reviewer': row.get('reviewer'), 'reviewDate': row.get('reviewDate')}) + '</section>')
    targets = []
    for sense in entry['senses']:
        if sense['id'] in target_senses:
            targets.append('<section><h4>JMdict 义项 ' + _text(sense['id']) + '</h4>'
                           + _json(layer.source_projection(entry, sense)) + '</section>')
    chinese = {'native': [{'sense': s['id'], 'glosses': [g for g in s['glosses'] if g['lang'] == 'zho']}
                          for s in entry['senses'] if any(g['lang'] == 'zho' for g in s['glosses'])],
               'aligned': entry.get('translations', []), 'supplements': context['chineseSupplements'],
               'unconfirmedReferences': context['chineseReferences'], 'usageNotes': entry.get('notes', [])}
    examples = {'japaneseSourceExamples': [{'key': d['key'], 'status': d['status'], 'examples': d['examples']}
                                          for d in definitions], 'coreExamples': entry.get('examples', [])}
    return ('<div class="columns"><div><h3>来源日文与状态</h3>' + (''.join(japanese) or '<p>没有已记录的来源释义。</p>')
            + '</div><div><h3>JMdict 上下文、有效词性及限制</h3>' + (''.join(targets) or '<p>原目标义项已不存在。</p>')
            + '</div><div><h3>中文原译、补充与未确认参考</h3><p>三类来源分开列示；候选不是已确认的对应。</p>' + _json(chinese)
            + '</div><div><h3>例句与用法资料</h3><p>WordNet 例句属于来源义项，不保证含当前词形；项目补充例句保持原创来源标记。</p>'
            + _json(examples) + '</div></div>')


def render_report(catalog, batch):
    """Render a complete standalone, escaped HTML report with no JavaScript."""
    _validate_batch(batch)
    manifest, contexts = _load_contexts(catalog, {_identity(row['queueItem'])['id'] for row in batch['items']})
    checked = _recheck(batch, manifest, contexts)
    findings = {row['itemId']: row for row in checked['items']}
    decisions = Counter(row['decision'] for row in batch['items'])
    body = ['<h1>日文释义审校批次：' + _text(batch['batchId']) + '</h1>',
            '<p>这是离线审校材料。处理决定、AI 草案和优先级均不代表人工审校通过。旧指纹不会由报告或重检自动更新。</p>',
            '<h2>批次范围</h2>' + _json({'originalCatalog': batch['catalog'], 'currentCatalog': checked['currentCatalog'],
                                      'freshness': checked['counts'], 'decisions': {key: decisions[key] for key in DECISIONS},
                                      'selection': batch['queue'].get('selection'), 'batchHash': batch['batchHash']})]
    for item in batch['items']:
        identity = _identity(item['queueItem'])
        finding = findings[item['itemId']]
        original = batch['contexts'][str(identity['id'])]
        entry = original['entry']
        body.append('<article><h2>' + _text('・'.join(entry['forms']) or '・'.join(entry['readings']))
                    + ' · JMdict #' + _text(identity['id']) + '</h2><p>'
                    + _text('・'.join(entry['readings'])) + '</p><p>处理：<strong>' + _text(item['decision'])
                    + '</strong>；证据：<strong>' + _text(finding['status']) + '</strong></p>'
                    + ('<p class="stale">原决定不能应用于当前证据。请重新生成队列并复核。</p>' if finding['status'] != 'current' else '')
                    + '<h3>决定与选材理由</h3>' + _json({'note': item['note'], 'priority': item['queueItem'].get('priority'),
                                                       'draft': item['draft'], 'history': item['history']})
                    + '<details><summary>来源、目标和完整上下文指纹</summary>' + _json(finding) + '</details>'
                    + '<h3>当前公开目录上下文</h3>' + _context_html(contexts.get(str(identity['id'])), identity, item['targetSenses'])
                    + '<details><summary>导出时冻结的原始上下文</summary>'
                    + _context_html(original, identity, item['targetSenses']) + '</details></article>')
    credits = {}
    for context in [*batch['contexts'].values(), *contexts.values()]:
        for credit in context['japaneseSources']:
            credits[layer.digest(credit)] = credit
    body.append('<h2>来源、修改说明与完整许可</h2>')
    for credit in sorted(credits.values(), key=lambda row: (row['id'], row['version'], layer.digest(row))):
        body.append('<section><h3>' + _link(credit['url'], credit['name']) + ' · ' + _text(credit['version']) + '</h3><p>'
                    + _text(credit['attribution']) + '</p><p>' + _text(credit['modifications']) + '</p><p>'
                    + _link(credit['licenseUrl'], credit['license']) + '</p><pre>' + _text(credit['licenseText']) + '</pre></section>')
    return ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">'
            '<title>日文释义审校批次 · ' + _text(batch['batchId']) + '</title><style>'
            'body{font:16px/1.65 system-ui,sans-serif;margin:0 auto;padding:24px;max-width:1600px;color:#182b28;background:#f8faf9}'
            'article{padding:20px;margin:24px 0;background:white;border:1px solid #cbd8d1;border-radius:10px}'
            '.columns{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:20px}.columns>div{min-width:0}'
            'pre{white-space:pre-wrap;overflow-wrap:anywhere;font:13px/1.6 ui-monospace,monospace;background:#eef3ef;padding:10px}'
            'h2,h3,h4{overflow-wrap:anywhere}details{margin:12px 0}summary{cursor:pointer}.stale{color:#8b2f12;font-weight:600}'
            'a{color:#125b45;overflow-wrap:anywhere}@media(max-width:1050px){.columns{grid-template-columns:repeat(2,minmax(0,1fr))}}'
            '@media(max-width:650px){.columns{grid-template-columns:1fr}body{padding:12px}article{padding:12px}}'
            '</style></head><body><main>' + ''.join(body) + '</main></body></html>\n')
