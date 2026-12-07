"""POS browsing from JMdict sense codes, with no inferred exam or corpus labels."""
from collections import defaultdict
import json
from functools import lru_cache
try:
    from .kana_index import GROUPS
except ImportError:
    from kana_index import GROUPS


POS_GROUPS=('noun','verb','adj-i','adj-na','adj-no','adj-pn','adj-other','adverb',
            'pronoun','conjunction','expression','particle','auxiliary','interjection',
            'prefix-suffix','number-counter','other')
POS_KEYS=('all',*POS_GROUPS)

def groups_for(codes):
    """Union across senses, not a claim about every reading or sense."""
    return _groups_for(frozenset(codes))

@lru_cache(maxsize=2048)
def _groups_for(codes):
    groups=set()
    for raw in codes:
        code=raw.strip('&;')
        if code in ('n','n-adv','n-pr','n-pref','n-suf','n-t'):groups.add('noun')
        if code in ('n-adv','adv','adv-to'):groups.add('adverb')
        if code.startswith('v'):groups.add('verb')
        if code in ('adj-i','adj-ix'):groups.add('adj-i')
        elif code in ('adj-na','adj-nari'):groups.add('adj-na')
        elif code=='adj-no':groups.add('adj-no')
        elif code=='adj-pn':groups.add('adj-pn')
        elif code.startswith('adj-'):groups.add('adj-other')
        if code=='pn':groups.add('pronoun')
        if code=='conj':groups.add('conjunction')
        if code=='exp':groups.add('expression')
        if code=='prt':groups.add('particle')
        if code=='aux' or code.startswith('aux-'):groups.add('auxiliary')
        if code=='int':groups.add('interjection')
        if code in ('pref','suf','n-pref','n-suf'):groups.add('prefix-suffix')
        if code in ('num','ctr'):groups.add('number-counter')
    return tuple(g for g in POS_GROUPS if g in groups) or ('other',)

def entry_groups(row):
    return groups_for(p for s in row['senses'] for p in s['pos'])

def collect_pos(kana_rows,tags):
    """Canonical valid display pair per entry, in gojuon order, for all-reading browse."""
    out={g:[] for g in POS_KEYS}
    seen=set()
    for group in GROUPS:
        for row in kana_rows[group]:
            eid=row[0]
            if eid in seen:continue
            seen.add(eid)
            out['all'].append(row)
            for g in tags.get(eid,('other',)):out[g].append(row)
    return out

def write_pos_index(root,kana_rows,tags,levels):
    out=collect_pos(kana_rows,tags)
    dest=root/'pos';dest.mkdir()
    for g,rows in out.items():
        (dest/f'{g}.json').write_text(json.dumps([(*r,levels.get(r[0],'')) for r in rows],ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    return {g:len(rows) for g,rows in out.items()}
