"""Gojuon browsing index, shared by public shards and the local API."""
from collections import defaultdict
import unicodedata

GROUPS=tuple('あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわをん')+('other',)
SMALL=str.maketrans('ぁぃぅぇぉっゃゅょゎゕゖゐゑ','あいうえおつやゆよわかけいえ')
PAGE_SIZE=60

def hira(text):
    return ''.join(chr(ord(c)-96) if 'ァ'<=c<='ヶ' else c
                   for c in unicodedata.normalize('NFD',unicodedata.normalize('NFKC',text.strip())))

def fold(text):
    return ''.join(c for c in hira(text) if c not in ('\u3099','\u309a')).translate(SMALL)

def group_for(reading):
    head=fold(reading)[:1]
    return head if head in GROUPS else 'other'

def reading_order(reading):
    # Primary: unvoiced/full-size kana; secondary: original normalized reading.
    return (fold(reading),unicodedata.normalize('NFC',hira(reading)))

def shard_name(group):
    if group not in GROUPS: raise ValueError('invalid kana group')
    return 'other.json' if group=='other' else f'{ord(group)}.json'

def collect_kana(rows):
    """One entry per matching reading-initial group; preserve a valid form/reading pair."""
    selected=defaultdict(dict)
    for eid,form,reading in rows:
        if not reading: continue
        group=group_for(reading)
        # Prefer a distinct written form for the same reading, not an invalid pair.
        preference=(*reading_order(reading),hira(form)==hira(reading),form,reading)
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
