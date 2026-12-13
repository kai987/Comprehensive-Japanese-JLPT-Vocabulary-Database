"""Seal and validate public catalog artifacts for safe cache reuse and deployment."""
import argparse
import hashlib
import json
import re
import os
import multiprocessing
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import date
from pathlib import Path
try:
    from . import expression_examples
    from . import lookup_indexes, english_search
    from .kana_index import GROUPS, group_for, shard_name
    from .pos_index import POS_KEYS,entry_groups
    from .chinese_references import FILENAME as REFERENCE_FILE,validate as validate_references,candidate_fits_entry
    from .chinese_supplements import FILENAME as SUPPLEMENT_FILE,validate as validate_supplements,validate_entry as validate_supplement_entry
    from .frozen_validation import load_lock,validate_lock,validate_manifest as validate_frozen_manifest,validate_inventory as validate_frozen_inventory
    from .browse_index import SCHEMA as BROWSE_SCHEMA,BLOCK_SIZE as BROWSE_BLOCK_SIZE,COUNT_FILES as BROWSE_COUNTS,allowed_file as browse_file,validate_browse_index
    from .chinese_buckets import SCHEMA as CHINESE_BUCKET_SCHEMA,BUCKET_COUNT as CHINESE_BUCKET_COUNT,FILES as CHINESE_BUCKET_FILES,validate_chinese_buckets
    from .japanese_learning import FILENAME as LEARNING_FILE,validate_capability as validate_learning_capability,validate_layer as validate_learning_layer
    from .pitch_accent import FILES as PITCH_FILES,validate_capability as validate_pitch_capability,validate_layer as validate_pitch_layer
except ImportError:
    import expression_examples
    import lookup_indexes, english_search
    from kana_index import GROUPS, group_for, shard_name
    from pos_index import POS_KEYS,entry_groups
    from chinese_references import FILENAME as REFERENCE_FILE,validate as validate_references,candidate_fits_entry
    from chinese_supplements import FILENAME as SUPPLEMENT_FILE,validate as validate_supplements,validate_entry as validate_supplement_entry
    from frozen_validation import load_lock,validate_lock,validate_manifest as validate_frozen_manifest,validate_inventory as validate_frozen_inventory
    from browse_index import SCHEMA as BROWSE_SCHEMA,BLOCK_SIZE as BROWSE_BLOCK_SIZE,COUNT_FILES as BROWSE_COUNTS,allowed_file as browse_file,validate_browse_index
    from chinese_buckets import SCHEMA as CHINESE_BUCKET_SCHEMA,BUCKET_COUNT as CHINESE_BUCKET_COUNT,FILES as CHINESE_BUCKET_FILES,validate_chinese_buckets
    from japanese_learning import FILENAME as LEARNING_FILE,validate_capability as validate_learning_capability,validate_layer as validate_learning_layer
    from pitch_accent import FILES as PITCH_FILES,validate_capability as validate_pitch_capability,validate_layer as validate_pitch_layer

MIN_COUNTS={'entries':200000,'levelCount':7000,'chineseCount':190000,'exampleCount':25000}
MAX_AGE_DAYS=31
MAX_BYTES=750*1024*1024
INVENTORY='catalog-integrity.json'
SOURCES={'dictionary','examples','chinese','levels'}
ENTRY_FIELDS={'id','forms','readings','pairs','senses','examples','translations','notes','levels'}
JAPANESE_COUNTS=('japaneseEntryCount','japaneseDefinitionCount','japaneseCandidateCount','japaneseSupplementCount','japaneseReviewedCount')
JAPANESE_FIELDS={'japaneseIndex','japaneseBucketCount',*JAPANESE_COUNTS}
JAPANESE_FILES={'japanese/index.json','japanese/sources.json',*[f'japanese/entries/{i}.json' for i in range(256)]}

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

def manifest(root,today=None,*,frozen=None):
    require(root.is_dir() and not root.is_symlink(),'missing catalog directory')
    p=root/'manifest.json'
    require(p.is_file() and not p.is_symlink(),'missing manifest')
    m=read_json(p)
    require(isinstance(m,dict) and m.get('mode')=='public','not a public catalog')
    require(isinstance(m.get('sources'),list) and set(m['sources'])==SOURCES,'unexpected source set')
    require(re.fullmatch(r'[0-9a-f]{20}',m.get('version','')) is not None,'invalid data version')
    require(re.fullmatch(r'[0-9a-f]{64}',m.get('snapshot','')) is not None,'invalid snapshot hash')
    if frozen is None:
        created=date.fromisoformat(m['created']);age=((today or date.today())-created).days
        require(-1<=age<=MAX_AGE_DAYS,'snapshot is stale or future-dated')
    else:validate_frozen_manifest(frozen,m)
    for k,v in MIN_COUNTS.items():
        require(natural(m.get(k)) and m[k]>=v,f'catalog below minimum: {k}')
        if k!='entries': require(m[k]<=m['entries'],f'invalid count: {k}')
    if 'chineseReferenceCount' in m or 'chineseReferenceOnlyCount' in m:
        count,only=m.get('chineseReferenceCount'),m.get('chineseReferenceOnlyCount')
        require(natural(count) and natural(only) and 0<=only<=count<=m['entries'] and m['chineseCount']+only<=m['entries'],'invalid Chinese reference counts')
    if 'chineseCandidateCount' in m:
        require('chineseReferenceCount' in m and natural(m['chineseCandidateCount']),'invalid Chinese candidate count')
    if 'chineseSupplementCount' in m or 'chineseSupplementEntryCount' in m:
        n,e=m.get('chineseSupplementCount'),m.get('chineseSupplementEntryCount')
        require(natural(n) and natural(e) and e<=min(n,m['entries']),'invalid Chinese supplement counts')
    require(m.get('kanaIndex') is True,'kana index missing')
    counts=m.get('kanaCounts')
    require(isinstance(counts,dict) and set(counts)==set(GROUPS),'invalid kana groups')
    require(all(natural(n) and n<=m['entries'] for n in counts.values()),'invalid kana counts')
    require(sum(counts.values())>=m['entries'],'insufficient kana rows')
    require(m.get('posIndex') is True,'POS index missing')
    pc=m.get('posCounts')
    require(isinstance(pc,dict) and set(pc)==set(POS_KEYS),'invalid POS groups')
    require(all(natural(n) and n<=m['entries'] for n in pc.values()) and pc['all']==m['entries'],'invalid POS counts')
    if 'browseIndex' in m or 'browseBlockSize' in m:
        require(type(m.get('browseIndex')) is int and m['browseIndex']==BROWSE_SCHEMA and type(m.get('browseBlockSize')) is int and m['browseBlockSize']==BROWSE_BLOCK_SIZE,'invalid paged browse capability')
    if 'chineseIndex' in m or 'chineseBucketCount' in m:
        require(type(m.get('chineseIndex')) is int and m['chineseIndex']==CHINESE_BUCKET_SCHEMA and type(m.get('chineseBucketCount')) is int and m['chineseBucketCount']==CHINESE_BUCKET_COUNT and 'chineseReferenceCount' in m and 'chineseSupplementCount' in m,'invalid Chinese bucket capability')
    if JAPANESE_FIELDS & m.keys():
        require(JAPANESE_FIELDS<=m.keys() and type(m['japaneseIndex']) is int and m['japaneseIndex']==1 and type(m['japaneseBucketCount']) is int and m['japaneseBucketCount']==256,'invalid Japanese bucket capability')
        require(all(natural(m[k]) for k in JAPANESE_COUNTS),'invalid Japanese counts')
        require(m['japaneseEntryCount']<=min(m['entries'],m['japaneseDefinitionCount']) and m['japaneseCandidateCount']+m['japaneseSupplementCount']<=m['japaneseDefinitionCount'] and m['japaneseReviewedCount']<=m['japaneseDefinitionCount'],'inconsistent Japanese counts')
    try:from .chinese_search import validate_capability as validate_search
    except ImportError:from chinese_search import validate_capability as validate_search
    validate_search(m)
    english_search.validate_capability(m)
    expression_examples.validate_capability(m)
    validate_learning_capability(m)
    validate_pitch_capability(m)
    lookup_indexes.validate_capabilities(m)
    return m

def available_workers():
    try:cpus=len(os.sched_getaffinity(0))
    except AttributeError:cpus=os.cpu_count() or 1
    return min(2,max(1,cpus))

def checked_workers(workers):
    if workers is None:return available_workers()
    require(type(workers) is int and workers in (1,2),'workers must be 1 or 2')
    return workers

def hash_chunk(paths):
    return [(rel,hash_file(path)) for rel,path in paths]

def file_inventory(root,m,*,workers=1):
    workers=checked_workers(workers)
    version=m['version'];paths=[]
    dirs={version,*[f'{version}/{k}' for k in ('entries','search','levels','kana','pos')]}
    kana_files={f'{version}/kana/{shard_name(g)}' for g in GROUPS}
    pos_files={f'{version}/pos/{g}.json' for g in POS_KEYS}
    reference_files={f'{version}/{REFERENCE_FILE}'} if 'chineseReferenceCount' in m else set()
    if 'chineseSupplementCount' in m:reference_files.add(f'{version}/{SUPPLEMENT_FILE}')
    browse_required={f'{version}/browse/{name}' for name in BROWSE_COUNTS} if m.get('browseIndex')==BROWSE_SCHEMA else set()
    chinese_bucket_files={f'{version}/{name}' for name in CHINESE_BUCKET_FILES} if m.get('chineseIndex')==CHINESE_BUCKET_SCHEMA else set()
    japanese_files={f'{version}/{name}' for name in JAPANESE_FILES} if m.get('japaneseIndex')==1 else set()
    learning_files={f'{version}/{LEARNING_FILE}'} if m.get('japaneseLearning')==1 else set()
    pitch_files={f'{version}/{name}' for name in PITCH_FILES} if m.get('pitchAccent')==1 else set()
    try:from .chinese_search import FILES as SEARCH_FILES,REVISION_FILE,validate_capability as validate_search
    except ImportError:from chinese_search import FILES as SEARCH_FILES,REVISION_FILE,validate_capability as validate_search
    search_files={f'{version}/{name}' for name in SEARCH_FILES} if validate_search(m) else set()
    if 'chineseSearchRevisions' in m:search_files.add(f'{version}/{REVISION_FILE}')
    if english_search.validate_capability(m):
        dirs.update(version+'/'+name for name in ('en-search','en-search/terms','en-search/pairs'))
        search_files.update(f'{version}/{name}' for name in english_search.FILES)
    if m.get('chineseSearch')==1:dirs.update(version+'/'+name for name in ('zh-search','zh-search/terms','zh-search/entries'))
    if m.get('posMembershipIndex') == 1:
        dirs.add(version + '/pos-ids')
        pos_files.update(f'{version}/{name}' for name in lookup_indexes.POS_FILES)
    if m.get('learningIndex') == 1:
        dirs.add(version + '/learning')
        learning_files.update(f'{version}/{name}' for name in lookup_indexes.LEARNING_FILES)
    if m.get('expressionExamples')==1:
        dirs.add(version+'/expression-examples')
        reference_files.update(f'{version}/{name}' for name in expression_examples.FILES)
    if browse_required:dirs.add(version+'/browse')
    if chinese_bucket_files:dirs.update(version+'/'+name for name in ('chinese','chinese/references','chinese/supplements'))
    if japanese_files:dirs.update(version+'/'+name for name in ('japanese','japanese/entries'))
    for p in sorted(root.rglob('*')):
        rel=p.relative_to(root).as_posix()
        require(not p.is_symlink(),f'symlink not allowed: {rel}')
        if p.is_dir():
            require(rel in dirs,f'unexpected directory: {rel}');continue
        require(p.is_file(),f'not a regular file: {rel}')
        if rel==INVENTORY:continue
        allowed=(rel=='manifest.json' or rel in kana_files or rel in pos_files or rel in reference_files or
                 rel in chinese_bucket_files or rel in japanese_files or rel in learning_files or rel in pitch_files or rel in search_files or
                 re.fullmatch(re.escape(version)+r'/levels/N[1-5]\.json',rel) is not None)
        if browse_required and rel.startswith(version+'/browse/'):
            allowed=browse_file(rel.removeprefix(version+'/browse/'),m['entries'])
        for directory,limit in [('entries',1024),('search',256)]:
            match=re.fullmatch(re.escape(version)+rf'/{directory}/(0|[1-9][0-9]*)\.json',rel)
            if match and int(match[1])<limit:allowed=True
        require(allowed,f'unexpected public file: {rel}')
        paths.append((rel,p))
    # The allowlist, file type and symlink checks precede every content read.
    # Two bounded tasks rather than one future per small file. Results remain
    # sorted, independent of completion order.
    if workers==2 and len(paths)>=2:
        with ThreadPoolExecutor(max_workers=2) as pool:
            other=pool.submit(hash_chunk,paths[1::2])
            files=dict(hash_chunk(paths[::2])+other.result())
        files=dict(sorted(files.items()))
    else:
        files=dict(hash_chunk(paths))
    total=sum(info['bytes'] for info in files.values())
    require('manifest.json' in files and (kana_files|pos_files|reference_files|browse_required|chinese_bucket_files|japanese_files|learning_files|pitch_files|search_files)<=files.keys(),'missing required catalog files')
    require(any(k.startswith(version+'/entries/') for k in files),'missing entries')
    require(any(k.startswith(version+'/search/') for k in files),'missing search index')
    require(all(f'{version}/levels/N{i}.json' in files for i in range(1,6)),'missing level index')
    require(total<=MAX_BYTES,'public catalog exceeds size budget')
    return files

def validate_entry_chunk(root,rels,reference_ids=frozenset(),candidate_targets=None,supplements=None):
    """Validate independent entry buckets; return only IDs, POS and counts."""
    entries={};tagged=chinese=examples=reference_only=0
    for rel in rels:
        rows=read_json(root/rel);require(isinstance(rows,list),'entry shard must be an array')
        bucket=int(Path(rel).stem)
        for r in rows:
            require(isinstance(r,dict) and r.keys()<=ENTRY_FIELDS,'unexpected entry fields')
            eid=r.get('id')
            require(natural(eid) and eid>0 and eid%1024==bucket and eid not in entries,'invalid/duplicate entry ID')
            for k in ('forms','readings','pairs','senses'):
                require(isinstance(r.get(k),list),f'missing entry field: {k}')
            if candidate_targets and eid in candidate_targets:
                senses={s['id']:s for s in r['senses']}
                reserved={t.get('master_sense') for t in r.get('translations',[])}
                require(all(no in senses and no not in reserved and candidate_fits_entry(candidate,senses[no],r)
                            for no,candidate in candidate_targets[eid].items()),
                        'Chinese candidate targets missing, unsupported, restricted or already aligned sense')
            if supplements and eid in supplements:validate_supplement_entry(r,supplements[eid])
            entries[eid]=entry_groups(r)
            tagged+=bool(r.get('levels'));chinese+=bool(r.get('translations'));examples+=bool(r.get('examples'))
            reference_only+=eid in reference_ids and not r.get('translations')
    return entries,(tagged,chinese,examples,reference_only)

def validate_rows(root,m,files,*,workers=1):
    workers=checked_workers(workers)
    version=m['version']
    references=read_json(root/version/REFERENCE_FILE) if 'chineseReferenceCount' in m else []
    reference_ids=frozenset(validate_references(references))
    supplement_rows=read_json(root/version/SUPPLEMENT_FILE) if 'chineseSupplementCount' in m else []
    supplements=validate_supplements(supplement_rows) if 'chineseSupplementCount' in m else {}
    require(sum(map(len,supplements.values()))==m.get('chineseSupplementCount',0) and len(supplements)==m.get('chineseSupplementEntryCount',0),'Chinese supplement count mismatch')
    candidate_targets={row['id']:{ref['candidate']['sense']:ref['candidate'] for ref in row['references'] if 'candidate' in ref} for row in references if any('candidate' in ref for ref in row['references'])}
    require(sum(map(len,candidate_targets.values()))==m.get('chineseCandidateCount',0),'Chinese candidate count mismatch')
    require(len(reference_ids)==m.get('chineseReferenceCount',0),'Chinese reference count mismatch')
    rels=[rel for rel in files if rel.startswith(version+'/entries/')]
    if workers==2 and len(rels)>=2:
        # A spawned interpreter receives paths only and independently parses
        # each original JSON shard. Never reuse exporter metadata as evidence.
        with ProcessPoolExecutor(max_workers=1,mp_context=multiprocessing.get_context('spawn')) as pool:
            future=pool.submit(validate_entry_chunk,root,rels[1::2],reference_ids,candidate_targets,supplements)
            entries,counts=validate_entry_chunk(root,rels[::2],reference_ids,candidate_targets,supplements)
            other,other_counts=future.result()
        require(entries.keys().isdisjoint(other.keys()),'invalid/duplicate entry ID')
        entries.update(other);del other
        counts=tuple(a+b for a,b in zip(counts,other_counts))
    else:
        entries,counts=validate_entry_chunk(root,rels,reference_ids,candidate_targets,supplements)
    require(len(entries)==m['entries'],'entry count mismatch')
    require(counts==(m['levelCount'],m['chineseCount'],m['exampleCount'],m.get('chineseReferenceOnlyCount',0)),'entry feature count mismatch')
    require(reference_ids<=entries.keys(),'Chinese reference contains unknown entry')
    require(supplements.keys()<=entries.keys(),'Chinese supplement contains unknown entry')
    covered=set();expected={g:[] for g in POS_KEYS}
    for group in GROUPS:
        rows=read_json(root/version/'kana'/shard_name(group))
        require(isinstance(rows,list) and len(rows)==m['kanaCounts'][group],'kana shard count mismatch')
        seen=set()
        for row in rows:
            require(isinstance(row,list) and len(row)==4 and natural(row[0]) and row[0] in entries and row[0] not in seen,'invalid/duplicate kana row')
            require(all(isinstance(x,str) for x in row[1:]) and bool(row[2]) and group_for(row[2])==group,'invalid kana reading')
            require(row[3] in ('','N1','N2','N3','N4','N5'),'invalid level tag')
            eid=row[0];seen.add(eid)
            # Same first-valid-reading canonical order as the previous
            # implementation, but build all POS memberships in one pass.
            if eid not in covered:
                covered.add(eid);expected['all'].append(row)
                for g in entries[eid]:expected[g].append(row)
    require(covered==entries.keys(),'kana index does not cover dictionary')
    for g in POS_KEYS:
        rows=read_json(root/version/'pos'/f'{g}.json')
        require(isinstance(rows,list) and len(rows)==m['posCounts'][g] and rows==expected[g],f'POS index membership/order mismatch: {g}')
        if g != 'all' and m.get('posMembershipIndex') == 1:
            lookup_indexes.validate_membership(root/version, g, expected[g])
    del expected,rows
    if m.get('browseIndex')==BROWSE_SCHEMA:validate_browse_index(root,m,files,entries)
    if m.get('chineseIndex')==CHINESE_BUCKET_SCHEMA:validate_chinese_buckets(root,m,files,references,supplement_rows)
    if m.get('japaneseIndex')==1:
        try:from .japanese_layer import validate_layer
        except ImportError:from japanese_layer import validate_layer
        validate_layer(root/version,m)
    if m.get('expressionExamples')==1:expression_examples.validate_layer(root/version,m)
    if m.get('japaneseLearning')==1:validate_learning_layer(root/version,m)
    if m.get('learningIndex') == 1:
        lookup_indexes.validate_learning_buckets(root/version, m)
    if m.get('pitchAccent')==1:validate_pitch_layer(root/version,m)
    if m.get('chineseSearch')==1:
        try:from .chinese_search_validate import verify as verify_search
        except ImportError:from chinese_search_validate import verify as verify_search
        verify_search(root,m,files)
    if m.get('englishSearch')==1:
        try:from .english_search_validate import verify as verify_english
        except ImportError:from english_search_validate import verify as verify_english
        verify_english(root,m,files)

def producer_valid(producer):
    require(re.fullmatch(r'[0-9a-f]{64}',producer) is not None,'invalid producer fingerprint')

def summary(m,files):
    return {'created':m['created'],'snapshot':m['snapshot'],'entries':m['entries'],'version':m['version'],
            'files':len(files),'bytes':sum(f['bytes'] for f in files.values())}

def seal(root,producer,today=None,*,workers=1,frozen=None):
    root=Path(root);producer_valid(producer);workers=checked_workers(workers)
    if frozen is not None:validate_lock(frozen,'source-pair')
    require(not (root/INVENTORY).exists() and not (root/INVENTORY).is_symlink(),'inventory already exists')
    m=manifest(root,today,frozen=frozen);files=file_inventory(root,m,workers=workers);validate_rows(root,m,files,workers=workers)
    data={'schema':1,'producer':producer,'files':files}
    (root/INVENTORY).write_text(json.dumps(data,sort_keys=True,separators=(',',':'))+'\n',encoding='utf-8')
    return summary(m,files)

def check(root,producer,today=None,*,workers=None,frozen=None):
    root=Path(root);producer_valid(producer);m=manifest(root,today,frozen=frozen);workers=checked_workers(workers)
    p=root/INVENTORY
    require(p.is_file() and not p.is_symlink(),'catalog integrity inventory missing')
    if frozen is not None:validate_frozen_inventory(frozen,p,producer)
    inv=read_json(p)
    require(isinstance(inv,dict) and inv.get('schema')==1 and inv.get('producer')==producer,'producer mismatch')
    files=file_inventory(root,m,workers=workers)
    require(files==inv.get('files'),'catalog file inventory or checksum mismatch')
    return summary(m,files)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=('seal','check'));p.add_argument('directory',type=Path);p.add_argument('producer');p.add_argument('--workers',type=int,choices=(1,2))
    p.add_argument('--frozen-lock',type=Path,help='explicit historical source lock for sealing, or pinned catalog lock for checking')
    a=p.parse_args()
    try:
        frozen=load_lock(a.frozen_lock,'source-pair' if a.command=='seal' else 'catalog') if a.frozen_lock else None
        print(json.dumps((seal if a.command=='seal' else check)(a.directory,a.producer,workers=a.workers,frozen=frozen),ensure_ascii=False))
    except (OSError,ValueError,KeyError,TypeError,AttributeError) as e:
        p.exit(1,f'Catalog validation failed: {e}\n')

if __name__=='__main__':main()
