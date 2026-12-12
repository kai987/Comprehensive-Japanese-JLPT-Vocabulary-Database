"""Public JMdict English word-prefix postings and sense-bound display pairs."""
import json
from pathlib import Path
import re
import unicodedata

try:
    from .json_shards import JsonShards
except ImportError:
    from json_shards import JsonShards

TERMS, PAIRS = 251, 193
FIELDS = {'englishSearch': 1, 'englishTermBuckets': TERMS, 'englishPairBuckets': PAIRS}
FILES = {'en-search/rank.json'} | {f'en-search/{kind}/{i}.json'
        for kind, count in [('terms', TERMS), ('pairs', PAIRS)] for i in range(count)}
WORD = re.compile('[a-z0-9]{2,}')


def validate_capability(m):
    if not (m.keys() & FIELDS.keys()):
        return False
    if any(type(m.get(k)) is not int or m[k] != v for k, v in FIELDS.items()):
        raise ValueError('invalid English search capability')
    return True


def buckets(text):
    normalized = unicodedata.normalize('NFKC', text).lower()
    return sorted({(ord(w[0])*37 + ord(w[1])) % TERMS for w in WORD.findall(normalized)})


def sense_pairs(entry, sense):
    # Select one permitted spelling per reading, preserving JMdict preference.
    # Never form a Cartesian product or allow an alias to override a restriction.
    forms = {v: i for i, v in enumerate(entry['forms'])}
    readings = {v: i for i, v in enumerate(entry['readings'])}
    restrictions = sense.get('restrictions', [])
    allowed_forms = {r['value'] for r in restrictions if r['type'] == 'stagk'}
    allowed_readings = {r['value'] for r in restrictions if r['type'] == 'stagr'}
    valid = [(p['form'], p['reading']) for p in entry['pairs']
             if (not allowed_forms or p['form'] in allowed_forms)
             and (not allowed_readings or p['reading'] in allowed_readings)]
    best = {}
    for form, reading in sorted(valid, key=lambda p: (
            p[0] == p[1], forms.get(p[0], len(forms)), readings.get(p[1], len(readings)), p)):
        best.setdefault(reading, [form, reading])
    return list(best.values())


def write_index(root):
    root = Path(root)
    base = root/'en-search'
    for kind in ('terms', 'pairs'):
        (base/kind).mkdir(parents=True)
    terms = JsonShards(base/'terms', TERMS)
    pairs = JsonShards(base/'pairs', PAIRS)
    ranks = []
    for path in sorted((root/'entries').glob('*.json')):
        for entry in json.loads(path.read_bytes()):
            eid = entry['id']
            level = next((r['level'] for r in entry.get('levels', [])
                          if r['level'] in ('N1', 'N2', 'N3', 'N4', 'N5')), '')
            # Public aligned examples only. Private frequency sidecars are excluded.
            examples = {}
            for row in entry.get('examples', []):
                if row.get('ja', '').strip():
                    examples.setdefault(row['sense'], set()).add(row['ja'])
            if level or examples:
                ranks.append([eid, level, [[sid, len(lines)] for sid, lines in sorted(examples.items())]])
            scopes = []
            for sense in entry['senses']:
                texts = dict.fromkeys(g['text'] for g in sense['glosses'] if g['lang'] == 'eng')
                valid = sense_pairs(entry, sense)
                if not valid:
                    continue
                indexed = False
                for position, text in enumerate(texts):
                    for bucket in buckets(text):
                        terms.add(bucket, [eid, sense['id'], position, text])
                        indexed = True
                if indexed:
                    scopes.append([sense['id'], valid])
            if scopes:
                pairs.add(eid % PAIRS, [eid, scopes])
    terms.finish()
    pairs.finish()
    (base/'rank.json').write_text(json.dumps(ranks, separators=(',', ':')), encoding='utf-8')
    for name in FILES:
        path = root/name
        if not path.exists():
            path.write_bytes(b'[]')
        if path.stat().st_size > 32*1024*1024:
            raise ValueError('English search shard exceeds size budget')
    return dict(FIELDS)
