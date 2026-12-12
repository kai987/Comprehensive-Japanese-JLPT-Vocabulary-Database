"""Catalog-bound editorial triage and read-only publication preflight.

A triage finding is neither a private editor decision nor a publication receipt.
Nothing in either input can grant itself permission to publish.
"""
from collections import Counter
from datetime import date
import re

from . import japanese_layer as ja, pitch_accent as pitch

CATEGORIES = {
    'example': {'reading', 'spelling', 'grammar', 'register', 'sense-conflict', 'lexical-scope'},
    'pitch': {'grammar', 'homograph', 'counter', 'conjugation'},
}
# Exact SHA-256 digests of independently authenticated receipts, pinned by a
# separate reviewed source change. Never load trust from a submitted file.
# This release has no verified human approvals or permission receipts.
TRUSTED_RECEIPTS = frozenset()


def _fields(value, names, message):
    ja.require(isinstance(value, dict) and set(value) == set(names.split()), message)


def _check_document(data, workspace, name, items):
    _fields(data, 'format schema inventorySha256 '+items, 'unexpected document fields')
    ja.require(data['format'] == name and type(data['schema']) is int and data['schema'] == 1
               and data['inventorySha256'] == workspace['identity']['inventorySha256']
               and isinstance(data[items], list), 'wrong schema or inventory')


def pitch_checks(item):
    """Audit all pinned rows, including rejected homographs. Never infer a pattern."""
    for row in item['sourceRows']:
        n = len(pitch.morae(pitch.kana(row['pronunciation'])))
        size = len(pitch.morae(pitch.kana(row['reading'])))
        accents = row['accentTypes']
        ja.require(n == size and accents and all(type(a) is int and 0 <= a <= n for a in accents)
                   and len(set(accents)) == len(accents), 'invalid source mora count or accent')
        permitted = row['permittedSenses']
        compatible = [s['sense'] for s in item['senses'] if s['sense'] in permitted
                      and pitch.compatible(s['pos'], row)]
        yield {'line': row['line'], 'rowSha256': row['rowSha256'],
               'form': row['form'], 'reading': row['reading'], 'pronunciation': row['pronunciation'],
               'moraCount': n, 'sourceAccents': accents, 'sourcePOS': row['pos'],
               'conjugationType': row['conjugationType'], 'permittedSenses': permitted,
               'compatibleSenses': compatible}


def audit(workspace, register):
    """Require one pending analysis for every gap with evidence, and no others."""
    _check_document(register, workspace, 'jlpt-quality-triage', 'cases')
    targets = {r['key']: r for r in workspace['items']
               if r['kind'] == 'example' or r.get('reason') == 'scope'}
    cases, checks = {}, {}
    levels = {key: Counter() for key in workspace['summary']['counts']}
    for case in register['cases']:
        _fields(case, 'key level stage status category targetHash evidenceHash reason needed source',
                'unexpected triage fields')
        key = case['key']
        ja.require(isinstance(key, str) and key in targets and key not in cases, 'unknown or duplicate case')
        target = targets[key]
        kind, level = target['kind'], case['level']
        stage = 'priority' if level in ('N4', 'N5') else 'triage'
        ja.require(target['levels'] == [level] and case['stage'] == stage and case['status'] == 'pending'
                   and isinstance(case['category'], str) and case['category'] in CATEGORIES[kind],
                   'invalid scope or unsupported triage state')
        ja.require(all(case[n] == target[n] for n in ('targetHash', 'evidenceHash')), 'stale case')
        ja.require(ja.nonempty(case['reason']) and ja.nonempty(case['needed']), 'incomplete assessment')
        if kind == 'example':
            question = target['question']
            ja.require(question, 'missing historical evidence')
            expected = {'research': 'validation/sense-examples-'+question['batch']+'.json',
                        'urls': question['urls']}
        else:
            rows = list(pitch_checks(target))
            ja.require(rows and not any(r['compatibleSenses'] for r in rows), 'reassess pitch alignment')
            expected = {'lexicon': workspace['pitchSource']['id'], 'lines': sorted({r['line'] for r in rows})}
            checks[key] = rows
        ja.require(ja.digest(case['source']) == ja.digest(expected), 'mismatched source evidence')
        cases[key] = case
        for group in ('all', level):
            levels[group].update(['pending', stage, kind, kind+'/'+case['category']])
    ja.require(cases.keys() == targets.keys(), 'incomplete case register')
    return {'registerSha256': ja.digest(register), 'levels': levels,
            'pitchChecks': checks, 'publicationChanges': 0}


def _receipt(receipt, role, subject, earliest, today):
    _fields(receipt, 'role subject decision authority date recordSha256', 'missing receipt fields')
    ja.require(receipt['role'] == role and receipt['subject'] == subject
               and receipt['decision'] == ('approved' if role == 'human-review' else 'permitted')
               and ja.nonempty(receipt['authority']) and ja.fingerprint(receipt['recordSha256']),
               'missing or mismatched review or rights evidence')
    stamp = receipt['date']
    ja.require(isinstance(stamp, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', stamp)
               and earliest <= stamp and date.fromisoformat(stamp) <= today, 'invalid receipt date')
    ja.require(ja.digest(receipt) in TRUSTED_RECEIPTS, 'untrusted receipt')


def _pitch_scope(target, proposal, source):
    _fields(source, 'line rowSha256 senses', 'missing pitch attribution')
    pair = proposal['pair']
    matches = [r for r in pitch_checks(target)
               if r['line'] == source['line'] and r['rowSha256'] == source['rowSha256']
               and r['form'] == pair['form'] and r['reading'] == pair['reading']
               and r['pronunciation'] == proposal['pronunciation']
               and r['sourceAccents'] == proposal['accents']]
    senses = source['senses']
    ja.require(type(source['line']) is int and len(matches) == 1 and isinstance(senses, list)
               and senses and all(type(s) is int for s in senses) and senses == sorted(set(senses))
               and set(senses) <= set(matches[0]['compatibleSenses']), 'unverified pitch scope')


def publication(workspace, decisions, request, today=None):
    """Validate a complete one-to-one batch. Does not write records or confer human review."""
    from .quality_review import check
    today = today or date.today()
    check(workspace, decisions, today=today)
    _check_document(request, workspace, 'jlpt-publication', 'requests')
    drafts = {d['key']: d for d in decisions['decisions']}
    targets = {t['key']: t for t in workspace['items']}
    seen = set()
    ja.require(drafts and len(drafts) == len(request['requests']), 'incomplete publication batch')
    for row in request['requests']:
        _fields(row, 'key decisionHash pitchSource review permission', 'missing publication fields')
        key = row['key']
        ja.require(isinstance(key, str) and key in drafts and key not in seen, 'unknown or duplicate request')
        seen.add(key)
        target, draft = targets[key], drafts[key]
        ja.require(draft['action'] == 'propose' and target['kind'] in ('example', 'pitch'),
                   'only proposed examples and accents can enter preflight')
        ja.require(row['decisionHash'] == ja.digest(draft), 'stale decision or conflicting proposal')
        if target['kind'] == 'pitch':
            _pitch_scope(target, draft['proposal'], row['pitchSource'])
        else:
            ja.require(row['pitchSource'] is None, 'unexpected pitch data')
        subject = ja.digest({'inventory': request['inventorySha256'], 'target': target['targetHash'],
                             'decision': row['decisionHash'], 'pitchSource': row['pitchSource']})
        _receipt(row['review'], 'human-review', subject, draft['date'], today)
        _receipt(row['permission'], 'publication-rights', subject, draft['date'], today)
        ja.require(row['review']['recordSha256'] != row['permission']['recordSha256'],
                   'review and permission evidence must be distinct')
    return {'eligibleForEditorialApplication': len(seen), 'publicationChanges': 0}
