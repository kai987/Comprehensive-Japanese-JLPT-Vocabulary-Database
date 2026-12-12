"""Build a private JLPT review workspace and check human decisions against a sealed catalog.

Run with python -m scripts.quality_review. Nothing here edits source registries,
approves a public record, or accesses learner storage.
"""
import argparse
from collections import Counter
from datetime import date
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from . import example_coverage as coverage, japanese_layer as ja, pitch_accent as pitch, quality_evidence
from .japanese_learning import FILENAME
from .public_catalog import read_json

ROOT = Path(__file__).resolve().parents[1]
HISTORY = ('n1-20261209', 'n2-20261209', 'n3-n5-20261210')
KINDS = ('example', 'pitch', 'note')
ACTIONS = {'example': ('propose', 'defer'), 'pitch': ('propose', 'defer'),
           'note': ('accept', 'revise', 'defer')}
FORMAT = 'jlpt-quality-decisions'
LIMIT = 32 * 1024 * 1024


def historical_questions():
    """Historical findings are context, never a source of current missing IDs."""
    questions = {}
    for batch in HISTORY:
        path = ROOT / 'validation' / f'sense-examples-{batch}.json'
        for row in read_json(path)['sourceQuestions']:
            key = (row['id'], row['sense'], row['targetHash'])
            ja.require(key not in questions and ja.fingerprint(key[2]), 'duplicate or invalid source question')
            urls = row.get('sources') or row.get('urls')
            ja.require(urls and all(urlsplit(url).scheme in ('http', 'https') and urlsplit(url).hostname
                                    for url in urls), 'invalid historical source URL')
            questions[key] = dict(reason=row['reason'], urls=urls, batch=batch)
    return questions


def pair_list(pairs):
    return [{'form': form, 'reading': reading} for form, reading in sorted(pairs)]


def context(entry, sense):
    return {'sense': sense['id'], 'targetHash': ja.source_hash(entry, sense),
            'pos': ja.effective_pos(entry, sense), 'restrictions': sense.get('restrictions', []),
            'notes': sense.get('notes', []), 'glosses': sense['glosses'],
            'translations': [g['text'] for row in entry.get('translations', [])
                             if row['master_sense'] == sense['id'] for g in row['glosses']]}


def item(entry, levels, kind, pairs, **data):
    key = f"{kind}/{entry['id']}" + (f"/{data['sense']}" if 'sense' in data else '')
    fields = dict(key=key, kind=kind, id=entry['id'], levels=levels,
                  forms=entry['forms'], readings=entry['readings'], pairs=pairs, **data)
    return {**fields, 'evidenceHash': ja.digest(fields)}


def pitch_gap(entry, levels, index):
    # Spelling aliases added for search are not UniDic evidence.
    forms = set(entry['forms'] or entry['readings'])
    pairs = [p for p in entry['pairs'] if p['form'] in forms]
    evidence = []
    for pair in pairs:
        records = index.get((pair['form'], pitch.kana(pair['reading'])), [])
        if not records:
            continue
        allowed = [s['id'] for s in entry['senses'] if any(g['text'].strip() for g in s['glosses'])
                   and (pair['form'], pair['reading']) in ja.sense_pairs(entry, s)]
        for row in records:
            evidence.append({**pair, 'pos': row['pos'], 'lemma': row['lemma'],
                             'conjugationType': row['conjugationType'], 'pronunciation': row['pronunciation'],
                             'accentTypes': row['accentTypes'], 'permittedSenses': allowed,
                             'line': row['evidence']['line'],
                             'rowSha256': row['evidence']['rowSha256']})
    senses = [context(entry, s) for s in entry['senses'] if any(g['text'].strip() for g in s['glosses'])]
    return item(entry, levels, 'pitch', pairs, senses=senses, sourceRows=evidence,
                reason='scope' if evidence else 'noPair', targetHash=pitch.digest(pitch.target_projection(entry)))


def collect(rows, pitch_ids, index, questions):
    items = []
    fields = ('entries', 'readable', 'examples', 'missingExamples', 'pitch', 'missingPitch', 'notes',
              'coreOnly', 'boundOnly', 'both', 'unreviewedSupplementSenses', 'reviewedDefinitionSenses',
              'pitchNoPair', 'pitchScope')
    counts = {key: Counter(dict.fromkeys(fields, 0)) for key in ('all', *coverage.LEVELS)}
    for entry, definitions, notes, supplements, references in rows:
        levels = sorted({r['level'] for r in entry.get('levels', [])} & pitch.LEVELS)
        if not levels:
            continue
        state = coverage.sense_state(entry, definitions, notes, supplements, references, language='ja')
        missing = state['missing']
        covered = entry['id'] in pitch_ids
        gap = None if covered else pitch_gap(entry, levels, index)
        core = {r['sense'] for r in entry.get('examples', []) if r['ja'].strip()}
        bound_rows = [d for d in definitions if d['status'] in ('supplement', 'reviewed')
                      and any(e.strip() for e in d['examples'])]
        unreviewed = {d['sense'] for d in bound_rows if d['reviewStatus'] == 'unreviewed'}
        reviewed = {d['sense'] for d in bound_rows if d['reviewStatus'] == 'reviewed'}
        bound = unreviewed | reviewed
        for group in ['all', *levels]:
            counts[group].update(entries=1, readable=len(state['readable']),
                                 examples=len(state['readable'])-len(missing), missingExamples=len(missing),
                                 pitch=int(covered), missingPitch=int(not covered), notes=len(notes),
                                 coreOnly=len(core - bound), boundOnly=len(bound - core), both=len(core & bound),
                                 unreviewedSupplementSenses=len(unreviewed), reviewedDefinitionSenses=len(reviewed),
                                 pitchNoPair=int(bool(gap) and gap['reason'] == 'noPair'),
                                 pitchScope=int(bool(gap) and gap['reason'] == 'scope'))
        senses = {s['id']: s for s in entry['senses']}
        for sid in sorted(missing):
            sense = senses[sid]
            details = context(entry, sense)
            question = questions.get((entry['id'], sid, details['targetHash']))
            items.append(item(entry, levels, 'example', pair_list(ja.sense_pairs(entry, sense)),
                              **details, question=question))
        if gap:
            items.append(gap)
        parents = {d['key']: d for d in definitions if d.get('status') == 'supplement'}
        for note in notes:
            parent = parents[note['definitionKey']]
            sense = senses[note['sense']]
            details = context(entry, sense)
            ja.require(note['targetHash'] == details['targetHash'] and
                       note['definitionHash'] == parent['sourceHash'] and
                       note['reviewStatus'] == 'unreviewed', 'learning note identity mismatch')
            items.append(item(entry, levels, 'note', note['pairs'], **details,
                              definition=parent['text'], learning=note))
    items.sort(key=lambda r: (KINDS.index(r['kind']), r['levels'][0], r['id'], r.get('sense', 0)))
    ja.require(len({i['key'] for i in items}) == len(items), 'duplicate review target')
    return counts, items


def build(catalog, frozen_lock=None):
    root = Path(catalog)
    rows, identity = coverage.catalog_rows(root, frozen_lock=frozen_lock)
    manifest = read_json(root / 'manifest.json')
    ja.require(all(manifest.get(name) == 1 for name in ('japaneseIndex', 'japaneseLearning', 'pitchAccent')),
               'review requires Japanese, learning and pitch layers')
    version = root / manifest['version']
    pitch.validate_layer(version, manifest)
    source, index = pitch.load_source()
    pitch_ids = {r['id'] for r in read_json(version / pitch.FILES[0])}
    counts, items = collect(rows, pitch_ids, index, historical_questions())
    ja.require(counts['all']['entries'] == manifest['pitchAccentTargetCount']
               and counts['all']['pitch'] == manifest['pitchAccentEntryCount'], 'pitch totals disagree')
    notes = read_json(version / FILENAME)
    ja.require(len(notes) == manifest['japaneseLearningNoteCount'], 'note totals disagree')
    summary = {'counts': counts, 'tasks': len(items),
               'questionsWithHistory': sum(bool(i.get('question')) for i in items),
               'pitchReasons': dict(Counter(i['reason'] for i in items if i['kind'] == 'pitch')),
               'untaggedNotes': len(notes)-counts['all']['notes'],
               'publishedReviewedNotes': sum(n['reviewStatus'] == 'reviewed' for n in notes)}
    return {'identity': identity, 'summary': summary, 'items': items, 'format': FORMAT,
            'actions': ACTIONS, 'credits': manifest['credits'], 'license': manifest['license'],
            'modifications': manifest.get('modifications', ''), 'pitchSource': source,
            'sources': read_json(version / ja.SOURCES)}


def strict_json(path):
    def unique(pairs):
        record = dict(pairs)
        ja.require(len(record) == len(pairs), 'duplicate JSON field')
        return record
    ja.require(path.is_file() and path.stat().st_size <= LIMIT, 'missing or oversized decision file')
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def envelope(workspace):
    return {'format': FORMAT, 'schema': 1, 'inventorySha256': workspace['identity']['inventorySha256']}


def check(workspace, data, today=None):
    """Verify exact scope and provenance. Reviewer identity remains self-declared."""
    expected = envelope(workspace)
    ja.require(isinstance(data, dict) and set(data) == {*expected, 'decisions'} and
               type(data['schema']) is int and all(data[k] == v for k, v in expected.items()),
               'wrong decision file or catalog inventory')
    lookup = {row['key']: row for row in workspace['items']}
    decisions = data['decisions']
    ja.require(isinstance(decisions, list) and len(decisions) <= len(lookup), 'invalid decision list')
    seen, totals = set(), Counter()
    for decision in decisions:
        ja.require(isinstance(decision, dict) and set(decision) == {
            'key', 'evidenceHash', 'action', 'reviewer', 'date', 'reason', 'source', 'proposal'},
            'unexpected decision fields')
        key = decision['key']
        ja.require(isinstance(key, str) and key in lookup and key not in seen, 'unknown or duplicate target')
        seen.add(key)
        target = lookup[key]
        kind = target['kind']
        ja.require(target['evidenceHash'] == decision['evidenceHash'], 'stale target evidence')
        action = decision['action']
        ja.require(action in ACTIONS[kind], 'action not allowed for target')
        for name, limit in [('reviewer', 100), ('reason', 2000), ('source', 1000)]:
            value = decision[name]
            ja.require(isinstance(value, str) and len(value) <= limit and value == value.strip()
                       and (value or (name == 'source' and action == 'defer')), 'missing or invalid '+name)
        stamp = decision['date']
        ja.require(isinstance(stamp, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', stamp)
                   and date.fromisoformat(stamp) <= (today or date.today()), 'invalid review date')
        proposal = decision['proposal']
        if action != 'propose':
            ja.require(proposal is None, 'unexpected proposal')
        else:
            ja.require(isinstance(proposal, dict) and proposal.get('pair') in target['pairs'],
                       'proposal outside the permitted spelling and reading')
            if kind == 'example':
                ja.require(set(proposal) == {'pair', 'ja', 'zh'} and
                           all(ja.nonempty(proposal[k]) and proposal[k] == proposal[k].strip()
                               and len(proposal[k]) <= 1000 for k in ('ja', 'zh')),
                           'incomplete bilingual example')
            else:
                ja.require(set(proposal) == {'pair', 'pronunciation', 'accents'}
                           and ja.nonempty(proposal['pronunciation']) and len(proposal['pronunciation']) <= 80,
                           'missing pitch evidence')
                length = len(pitch.morae(pitch.kana(proposal['pronunciation'])))
                # Interpuncts separate loanword components and contribute no mora.
                reading = proposal['pair']['reading'].replace('・', '')
                ja.require(length == len(pitch.morae(pitch.kana(reading))),
                           'pronunciation and reading mora counts differ')
                accents = proposal['accents']
                ja.require(isinstance(accents, list) and 0 < len(accents) <= length+1 and
                           all(type(n) is int and 0 <= n <= length for n in accents)
                           and len(set(accents)) == len(accents), 'invalid accent numbers')
        totals[kind+'/'+action] += 1
    return {'checked': len(seen), 'pending': len(lookup)-len(seen), 'decisions': dict(totals),
            'publicationChanges': 0}


def render(workspace):
    template = Path(__file__).with_name('quality_review.html').read_text(encoding='utf-8')
    raw = json.dumps(workspace, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    return template.replace('@@WORKSPACE@@', raw.replace('<', r'\u003c'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('catalog', type=Path, help='Sealed public catalog root')
    parser.add_argument('--frozen-lock', type=Path)
    parser.add_argument('--check', type=Path, help='Revalidate a private decision export')
    parser.add_argument('--audit', type=Path, help='Check a complete catalog-specific pending case register')
    parser.add_argument('--publication', type=Path, help='Preflight separately attested proposals from --check')
    parser.add_argument('--html', type=Path, help='New standalone workspace outside this checkout')
    args = parser.parse_args()
    if args.publication and not args.check:
        parser.error('--publication requires --check')
    try:
        if args.html:
            target = args.html.resolve()
            ja.require(not target.is_relative_to(ROOT) and not target.is_relative_to(args.catalog.resolve())
                       and target.suffix == '.html' and not args.html.is_symlink() and not target.exists(),
                       'choose a new HTML path outside the checkout and catalog')
        workspace = build(args.catalog, args.frozen_lock)
        report = {**workspace['identity'], **workspace['summary']}
        if args.audit:
            register = strict_json(args.audit)
            report['triage'] = quality_evidence.audit(workspace, register)
            workspace['triage'] = {row['key']: row for row in register['cases']}
        if args.check:
            decisions = strict_json(args.check)
            report['localReview'] = check(workspace, decisions)
            if args.publication:
                report['preflight'] = quality_evidence.publication(workspace, decisions, strict_json(args.publication))
        if args.html:
            text = render(workspace)
            with target.open('x', encoding='utf-8') as out:
                out.write(text)
        print(json.dumps(report, ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.exit(1, f'Quality review failed: {error}\n')


if __name__ == '__main__':
    main()
