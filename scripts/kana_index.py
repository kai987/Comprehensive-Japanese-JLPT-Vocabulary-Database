"""Gojuon browsing index, shared by public shards and the local API."""
from collections import defaultdict
from functools import lru_cache
import unicodedata

GROUPS=tuple('あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわをん')+('other',)
SMALL=str.maketrans('ぁぃぅぇぉっゃゅょゎゕゖゐゑ','あいうえおつやゆよわかけいえ')
PAGE_SIZE=60
KATA_TO_HIRA={code:code-96 for code in range(ord('ァ'),ord('ヶ')+1)}
FOLD_TABLE={**SMALL,ord('\u3099'):None,ord('\u309a'):None}
GROUP_SET=frozenset(GROUPS)

def hira(text):
    return unicodedata.normalize('NFD',unicodedata.normalize('NFKC',text.strip())).translate(KATA_TO_HIRA)

def fold(text):
    return hira(text).translate(FOLD_TABLE)

def group_for(reading):
    head=fold(reading)[:1]
    return head if head in GROUP_SET else 'other'

def reading_order(reading):
    # Primary: unvoiced/full-size kana; secondary: original normalized reading.
    normalized=hira(reading)
    return (normalized.translate(FOLD_TABLE),unicodedata.normalize('NFC',normalized))

def shard_name(group):
    if group not in GROUPS: raise ValueError('invalid kana group')
    return 'other.json' if group=='other' else f'{ord(group)}.json'

def collect_kana(rows):
    """One entry per matching reading-initial group; preserve a valid form/reading pair."""
    selected=defaultdict(dict)
    @lru_cache(maxsize=4096)
    def reading_key(reading):
        normalized=hira(reading)
        folded=normalized.translate(FOLD_TABLE)
        head=folded[:1]
        return (head if head in GROUP_SET else 'other',folded,unicodedata.normalize('NFC',normalized),normalized)
    for eid,form,reading in rows:
        if not reading: continue
        group,folded,ordered,normalized=reading_key(reading)
        # Reuse the same normalization for group, order and valid-pair preference.
        preference=(folded,ordered,form==reading or hira(form)==normalized,form,reading)
        previous=selected[group].get(eid)
        if previous is None or preference<previous[0]:
            selected[group][eid]=(preference,(eid,form,reading))
    return {group:[pair for _,pair in sorted(selected[group].values(),key=lambda x:(*x[0],x[1][0]))]
            for group in GROUPS}

def paginate(rows,page):
    page=max(1,min(max(1,(len(rows)+PAGE_SIZE-1)//PAGE_SIZE),int(page)))
    start=(page-1)*PAGE_SIZE
    return dict(items=[dict(id=eid,form=form,reading=reading) for eid,form,reading in rows[start:start+PAGE_SIZE]],
                total=len(rows),page=page,pageSize=PAGE_SIZE)
