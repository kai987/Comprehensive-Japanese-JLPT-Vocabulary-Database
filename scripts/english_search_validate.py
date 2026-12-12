"""Reconstruct public English search proofs independently of the index writer."""
import json
from pathlib import Path
import re
import unicodedata

try:
    from .chinese_search_validate import Stream
except ImportError:
    from chinese_search_validate import Stream


def verify(root, manifest, inventory):
    fields = {'englishSearch': 1, 'englishTermBuckets': 251, 'englishPairBuckets': 193}
    if not (manifest.keys() & fields.keys()):
        return {}
    if any(type(manifest.get(k)) is not int or manifest[k] != v for k, v in fields.items()):
        raise ValueError('invalid English search fields')
    version = manifest['version']
    prefix = version+'/en-search/'
    proofs = {prefix+f'{kind}/{n}.json': Stream()
              for kind, size in (('terms', 251), ('pairs', 193)) for n in range(size)}
    proofs[prefix+'rank.json'] = Stream()
    if set(proofs) != {p for p in inventory if p.startswith(prefix)}:
        raise ValueError('missing or extra English search files')
    for path in sorted((Path(root)/version/'entries').glob('*.json')):
        for entry in json.loads(path.read_bytes()):
            eid = entry['id']
            levels = [row['level'] for row in entry.get('levels', []) if re.fullmatch('N[1-5]', row['level'])]
            linked = {(row['sense'], row['ja']) for row in entry.get('examples', []) if row.get('ja', '').strip()}
            if levels or linked:
                counts = [[sid, sum(i == sid for i, _ in linked)] for sid in sorted({i for i, _ in linked})]
                proofs[prefix+'rank.json'].add([eid, levels[0] if levels else '', counts])
            forms, readings = entry['forms'], entry['readings']
            def preference(pair):
                f, r = pair
                return (f == r, forms.index(f) if f in forms else len(forms),
                        readings.index(r) if r in readings else len(readings), pair)
            ordered = sorted({(p['form'], p['reading']) for p in entry['pairs']}, key=preference)
            scopes = []
            for sense in entry['senses']:
                allowed, seen = [], set()
                for f, r in ordered:
                    constraints = sense.get('restrictions', [])
                    if r in seen or any(any(x['type'] == tag for x in constraints)
                            and {'type': tag, 'value': value} not in constraints
                            for tag, value in [('stagk', f), ('stagr', r)]):
                        continue
                    seen.add(r)
                    allowed.append([f, r])
                if not allowed:
                    continue
                indexed, texts = False, set()
                for gloss in sense['glosses']:
                    text = gloss['text']
                    if gloss['lang'] != 'eng' or text in texts:
                        continue
                    texts.add(text)
                    words = re.split('[^a-z0-9]+', unicodedata.normalize('NFKC', text).lower())
                    for b in {divmod(37*ord(w[0])+ord(w[1]), 251)[1] for w in words if len(w) >= 2}:
                        proofs[prefix+f'terms/{b}.json'].add([eid, sense['id'], len(texts)-1, text])
                        indexed = True
                if indexed:
                    scopes.append([sense['id'], allowed])
            if scopes:
                proofs[prefix+f'pairs/{eid%193}.json'].add([eid, scopes])
    for path, stream in proofs.items():
        if stream.proof() != inventory[path]:
            raise ValueError('English search projection differs: '+path)
    return {path: inventory[path] for path in sorted(proofs)}
