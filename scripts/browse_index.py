"""Bounded browse blocks, retaining every legacy display pair and its order."""
from collections import defaultdict
import json
import re
try:
    from .kana_index import GROUPS,shard_name
    from .pos_index import POS_KEYS,collect_pos
except ImportError:
    from kana_index import GROUPS,shard_name
    from pos_index import POS_KEYS,collect_pos

SCHEMA=1
BLOCK_SIZE=960  # Sixteen existing 60-row UI pages; no page spans two blocks.
LEVELS=('all','N1','N2','N3','N4','N5')
SCOPES=('all',*('other' if g=='other' else str(ord(g)) for g in GROUPS))
COUNT_FILES=frozenset(f'{scope}-{level}.json' for scope in SCOPES for level in LEVELS)
BLOCK_FILE=re.compile(r'('+('|'.join(map(re.escape,SCOPES)))+r')-('+('|'.join(LEVELS))+r')-('+('|'.join(map(re.escape,POS_KEYS)))+r')-(0|[1-9][0-9]*)\.json')

def encode(value):return json.dumps(value,ensure_ascii=False,separators=(',',':'))
def scope_name(group):return 'all' if group=='all' else 'other' if group=='other' else str(ord(group))
def count_name(scope,level):return f'{scope}-{level}.json'
def block_name(scope,level,pos,block):return f'{scope}-{level}-{pos}-{block}.json'

def write_browse_index(root,kana_rows,pos_tags,levels):
    dest=root/'browse';dest.mkdir()
    all_rows=collect_pos(kana_rows,pos_tags)['all']
    files=rows_written=0
    for group in ('all',*GROUPS):
        scope=scope_name(group);combinations=defaultdict(list)
        for eid,form,reading in all_rows if group=='all' else kana_rows[group]:
            level=levels.get(eid,'');row=[eid,form,reading,level]
            for level_key in ('all',level) if level else ('all',):
                for pos in ('all',*pos_tags.get(eid,('other',))):combinations[level_key,pos].append(row)
        for level in LEVELS:
            counts=[]
            for pos in POS_KEYS:
                rows=combinations[level,pos];total=len(rows);rows_written+=total
                # Tiny combinations share the already needed counts file.
                # This bounds growth of the global integrity inventory.
                if total<=BLOCK_SIZE:counts.append([pos,total,rows])
                else:
                    counts.append([pos,total])
                    for start in range(0,total,BLOCK_SIZE):
                        (dest/block_name(scope,level,pos,start//BLOCK_SIZE)).write_text(encode(rows[start:start+BLOCK_SIZE]),encoding='utf-8');files+=1
            (dest/count_name(scope,level)).write_text(encode(counts),encoding='utf-8');files+=1
    return {'files':files,'indexed_rows':rows_written}

def allowed_file(name,entry_count):
    if name in COUNT_FILES:return True
    match=BLOCK_FILE.fullmatch(name)
    return bool(match and int(match[4])<(entry_count+BLOCK_SIZE-1)//BLOCK_SIZE)

def validate_browse_index(root,m,files,entry_groups):
    """Independently reconstruct each combination from validated legacy rows.

    Deliberately does not call the writer or reuse its grouped output. Legacy
    kana/POS indexes have already been checked against original entry data.
    """
    version=m['version'];dest=root/version/'browse';expected_files=set();combinations=rows_checked=0
    for group in ('all',*GROUPS):
        scope=scope_name(group)
        path=root/version/'pos/all.json' if group=='all' else root/version/'kana'/shard_name(group)
        rows=json.loads(path.read_text(encoding='utf-8'))
        for level in LEVELS:
            name=count_name(scope,level);expected_files.add(version+'/browse/'+name)
            counts=json.loads((dest/name).read_text(encoding='utf-8'))
            if not isinstance(counts,list) or len(counts)!=len(POS_KEYS):raise ValueError('invalid browse counts')
            level_rows=rows if level=='all' else [r for r in rows if r[3]==level]
            for pos,record in zip(POS_KEYS,counts):
                expected=level_rows if pos=='all' else [r for r in level_rows if pos in entry_groups[r[0]]]
                total=len(expected);combinations+=1;rows_checked+=total
                header=[pos,total,expected] if total<=BLOCK_SIZE else [pos,total]
                if not isinstance(record,list) or len(record)<2 or type(record[1]) is not int or record!=header or (total<=BLOCK_SIZE and any(type(r[0]) is not int for r in record[2])):raise ValueError(f'browse count/inline membership or order mismatch: {scope}/{level}/{pos}')
                if total>BLOCK_SIZE:
                    for start in range(0,total,BLOCK_SIZE):
                        name=block_name(scope,level,pos,start//BLOCK_SIZE);expected_files.add(version+'/browse/'+name)
                        actual=json.loads((dest/name).read_text(encoding='utf-8'))
                        if actual!=expected[start:start+BLOCK_SIZE] or any(type(r[0]) is not int for r in actual):raise ValueError(f'browse block membership or order mismatch: {name}')
    actual_files={name for name in files if name.startswith(version+'/browse/')}
    if actual_files!=expected_files:raise ValueError('missing or unexpected browse block')
    return {'files':len(expected_files),'combinations':combinations,'indexed_rows':rows_checked}
