"""Seal and validate public catalog artifacts for safe cache reuse and deployment."""
import argparse
import hashlib
import json
import re
from datetime import date
from pathlib import Path
try:
    from .kana_index import GROUPS, group_for, shard_name
    from .pos_index import POS_KEYS,entry_groups
except ImportError:
    from kana_index import GROUPS, group_for, shard_name
    from pos_index import POS_KEYS,entry_groups

MIN_COUNTS={'entries':200000,'levelCount':7000,'chineseCount':190000,'exampleCount':25000}
MAX_AGE_DAYS=31
MAX_BYTES=750*1024*1024
INVENTORY='catalog-integrity.json'
SOURCES={'dictionary','examples','chinese','levels'}
ENTRY_FIELDS={'id','forms','readings','pairs','senses','examples','translations','notes','levels'}

def require(ok,message):
    if not ok: raise ValueError(message)

def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))

def natural(x):
    return type(x) is int and x>=0

def hash_file(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return {'bytes':path.stat().st_size,'sha256':h.hexdigest()}

def manifest(root,today=None):
    require(root.is_dir() and not root.is_symlink(),'missing catalog directory')
    p=root/'manifest.json'
    require(p.is_file() and not p.is_symlink(),'missing manifest')
    m=read_json(p)
    require(isinstance(m,dict) and m.get('mode')=='public','not a public catalog')
    require(isinstance(m.get('sources'),list) and set(m['sources'])==SOURCES,'unexpected source set')
    require(re.fullmatch(r'[0-9a-f]{20}',m.get('version','')) is not None,'invalid data version')
    require(re.fullmatch(r'[0-9a-f]{64}',m.get('snapshot','')) is not None,'invalid snapshot hash')
    created=date.fromisoformat(m['created']);age=((today or date.today())-created).days
    require(-1<=age<=MAX_AGE_DAYS,'snapshot is stale or future-dated')
    for k,v in MIN_COUNTS.items():
        require(natural(m.get(k)) and m[k]>=v,f'catalog below minimum: {k}')
        if k!='entries': require(m[k]<=m['entries'],f'invalid count: {k}')
    require(m.get('kanaIndex') is True,'kana index missing')
    counts=m.get('kanaCounts')
    require(isinstance(counts,dict) and set(counts)==set(GROUPS),'invalid kana groups')
    require(all(natural(n) and n<=m['entries'] for n in counts.values()),'invalid kana counts')
    require(sum(counts.values())>=m['entries'],'insufficient kana rows')
    require(m.get('posIndex') is True,'POS index missing')
    pc=m.get('posCounts')
    require(isinstance(pc,dict) and set(pc)==set(POS_KEYS),'invalid POS groups')
    require(all(natural(n) and n<=m['entries'] for n in pc.values()) and pc['all']==m['entries'],'invalid POS counts')
    return m

def file_inventory(root,m):
    version=m['version'];files={};total=0
    dirs={version,*[f'{version}/{k}' for k in ('entries','search','levels','kana','pos')]}
    kana_files={f'{version}/kana/{shard_name(g)}' for g in GROUPS}
    pos_files={f'{version}/pos/{g}.json' for g in POS_KEYS}
    for p in sorted(root.rglob('*')):
        rel=p.relative_to(root).as_posix()
        require(not p.is_symlink(),f'symlink not allowed: {rel}')
        if p.is_dir():
            require(rel in dirs,f'unexpected directory: {rel}');continue
        require(p.is_file(),f'not a regular file: {rel}')
        if rel==INVENTORY:continue
        allowed=(rel=='manifest.json' or rel in kana_files or rel in pos_files or
                 re.fullmatch(re.escape(version)+r'/levels/N[1-5]\.json',rel) is not None)
        for directory,limit in [('entries',1024),('search',256)]:
            match=re.fullmatch(re.escape(version)+rf'/{directory}/(0|[1-9][0-9]*)\.json',rel)
            if match and int(match[1])<limit:allowed=True
        require(allowed,f'unexpected public file: {rel}')
        info=hash_file(p);files[rel]=info;total+=info['bytes']
    require('manifest.json' in files and (kana_files|pos_files)<=files.keys(),'missing required catalog files')
    require(any(k.startswith(version+'/entries/') for k in files),'missing entries')
    require(any(k.startswith(version+'/search/') for k in files),'missing search index')
    require(all(f'{version}/levels/N{i}.json' in files for i in range(1,6)),'missing level index')
    require(total<=MAX_BYTES,'public catalog exceeds size budget')
    return files

def validate_rows(root,m,files):
    # Full structural check on a fresh build. Restored artifacts are checked by SHA-256.
    version=m['version'];ids=set();tagged=chinese=examples=0
    expected={g:set() for g in POS_KEYS}; canonical={}; ordered=[]
    for rel in files:
        if not rel.startswith(version+'/entries/'):continue
        rows=read_json(root/rel);require(isinstance(rows,list),'entry shard must be an array')
        bucket=int(Path(rel).stem)
        for r in rows:
            require(isinstance(r,dict) and set(r)<=ENTRY_FIELDS,'unexpected entry fields')
            eid=r.get('id')
            require(natural(eid) and eid>0 and eid%1024==bucket and eid not in ids,'invalid/duplicate entry ID')
            ids.add(eid)
            for k in ('forms','readings','pairs','senses'):
                require(isinstance(r.get(k),list),f'missing entry field: {k}')
            expected['all'].add(eid)
            for g in entry_groups(r):expected[g].add(eid)
            tagged+=bool(r.get('levels'));chinese+=bool(r.get('translations'));examples+=bool(r.get('examples'))
    require(len(ids)==m['entries'],'entry count mismatch')
    require((tagged,chinese,examples)==(m['levelCount'],m['chineseCount'],m['exampleCount']),'entry feature count mismatch')
    covered=set()
    for group in GROUPS:
        rows=read_json(root/version/'kana'/shard_name(group))
        require(isinstance(rows,list) and len(rows)==m['kanaCounts'][group],'kana shard count mismatch')
        seen=set()
        for row in rows:
            require(isinstance(row,list) and len(row)==4 and natural(row[0]) and row[0] in ids and row[0] not in seen,'invalid/duplicate kana row')
            require(all(isinstance(x,str) for x in row[1:]) and bool(row[2]) and group_for(row[2])==group,'invalid kana reading')
            require(row[3] in ('','N1','N2','N3','N4','N5'),'invalid level tag')
            seen.add(row[0])
            if row[0] not in canonical:
                canonical[row[0]]=row;ordered.append(row[0])
        covered.update(seen)
    require(covered==ids,'kana index does not cover dictionary')
    for g in POS_KEYS:
        rows=read_json(root/version/'pos'/f'{g}.json')
        wanted=[canonical[eid] for eid in ordered if eid in expected[g]]
        require(isinstance(rows,list) and len(rows)==m['posCounts'][g] and rows==wanted,f'POS index membership/order mismatch: {g}')

def producer_valid(producer):
    require(re.fullmatch(r'[0-9a-f]{64}',producer) is not None,'invalid producer fingerprint')

def summary(m,files):
    return {'created':m['created'],'snapshot':m['snapshot'],'entries':m['entries'],'version':m['version'],
            'files':len(files),'bytes':sum(f['bytes'] for f in files.values())}

def seal(root,producer,today=None):
    root=Path(root);producer_valid(producer)
    require(not (root/INVENTORY).exists() and not (root/INVENTORY).is_symlink(),'inventory already exists')
    m=manifest(root,today);files=file_inventory(root,m);validate_rows(root,m,files)
    data={'schema':1,'producer':producer,'files':files}
    (root/INVENTORY).write_text(json.dumps(data,sort_keys=True,separators=(',',':'))+'\n',encoding='utf-8')
    return summary(m,files)

def check(root,producer,today=None):
    root=Path(root);producer_valid(producer);m=manifest(root,today)
    p=root/INVENTORY
    require(p.is_file() and not p.is_symlink(),'catalog integrity inventory missing')
    inv=read_json(p)
    require(isinstance(inv,dict) and inv.get('schema')==1 and inv.get('producer')==producer,'producer mismatch')
    files=file_inventory(root,m)
    require(files==inv.get('files'),'catalog file inventory or checksum mismatch')
    return summary(m,files)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=('seal','check'));p.add_argument('directory',type=Path);p.add_argument('producer')
    a=p.parse_args()
    try:
        print(json.dumps((seal if a.command=='seal' else check)(a.directory,a.producer),ensure_ascii=False))
    except (OSError,ValueError,KeyError,TypeError,AttributeError) as e:
        p.exit(1,f'Catalog validation failed: {e}\n')

if __name__=='__main__':main()
