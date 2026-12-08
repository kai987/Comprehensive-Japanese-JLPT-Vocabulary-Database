"""Whitelist-only public JSON export and independent index construction."""
import sqlite3, tempfile, shutil, hashlib, multiprocessing, sys
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing, ExitStack
from collections import defaultdict
from itertools import islice
from pathlib import Path
try:
    from .frequencies import ro, digest
    from .chinese import lookup_many as chinese_lookup_many
    from .kana_index import collect_kana, shard_name
    from .json_shards import JsonShards
    from .pos_index import groups_for, entry_groups, write_pos_index
    from .catalog_common import LICENSE,CREDITS,meta,js,example_query,example_rows_many,base_entries,EXPORT_BATCH_ENTRIES
    from .public_tomoshi import open_tomoshi
    from .chinese_references import collect as collect_references,FILENAME as REFERENCE_FILE
    from .chinese_supplements import Supplements,load as load_supplements,DATA as SUPPLEMENT_DATA,FILENAME as SUPPLEMENT_FILE
    from .chinese_corrections import DATA as CORRECTION_DATA
    from .catalog_identity import producer_fingerprint
    from .browse_index import write_browse_index,SCHEMA as BROWSE_SCHEMA,BLOCK_SIZE as BROWSE_BLOCK_SIZE
    from .chinese_buckets import write_chinese_buckets,SCHEMA as CHINESE_BUCKET_SCHEMA,BUCKET_COUNT as CHINESE_BUCKET_COUNT
except ImportError:
    from frequencies import ro, digest
    from chinese import lookup_many as chinese_lookup_many
    from kana_index import collect_kana, shard_name
    from json_shards import JsonShards
    from pos_index import groups_for, entry_groups, write_pos_index
    from catalog_common import LICENSE,CREDITS,meta,js,example_query,example_rows_many,base_entries,EXPORT_BATCH_ENTRIES
    from public_tomoshi import open_tomoshi
    from chinese_references import collect as collect_references,FILENAME as REFERENCE_FILE
    from chinese_supplements import Supplements,load as load_supplements,DATA as SUPPLEMENT_DATA,FILENAME as SUPPLEMENT_FILE
    from chinese_corrections import DATA as CORRECTION_DATA
    from catalog_identity import producer_fingerprint
    from browse_index import write_browse_index,SCHEMA as BROWSE_SCHEMA,BLOCK_SIZE as BROWSE_BLOCK_SIZE
    from chinese_buckets import write_chinese_buckets,SCHEMA as CHINESE_BUCKET_SCHEMA,BUCKET_COUNT as CHINESE_BUCKET_COUNT

def export(master,output,examples=None,tomoshi=None):
    """Whitelist-only public derivative; never accepts exams, frequencies or private scores."""
    return _export(master,output,examples,tomoshi)

def write_public_indices(db,root,levels,pos_tags=None):
    """Independent search/kana/POS outputs. The input database is read-only."""
    indices=JsonShards(root/'search',256)
    for eid,form,reading,key,rkey in db.execute('SELECT ent_seq,form,reading,form_key,reading_key FROM search_pairs ORDER BY form_key,ent_seq,reading_key'):
        if key:indices.add(ord(key[0])%256,[key,eid,form,reading,rkey,levels.get(eid,'')])
    indices.finish()
    if pos_tags is None:
        # Effective POS inheritance cannot introduce any new tag to the union
        # of an entry's explicitly annotated senses. Exclude non-sense tags.
        codes=defaultdict(set)
        for eid,value in db.execute("SELECT ent_seq,value FROM annotations WHERE scope='sense' AND tag='pos'"):
            codes[eid].add(value.strip('&;'))
        pos_tags={eid:groups_for(values) for eid,values in codes.items()}
        del codes
    kana_rows=collect_kana(db.execute('SELECT ent_seq,form,reading FROM search_pairs'))
    covered=len({r[0] for rows in kana_rows.values() for r in rows})
    for group,rows in kana_rows.items():
        (root/'kana'/shard_name(group)).write_text(js([(*r,levels.get(r[0],'')) for r in rows]),encoding='utf-8')
    kana_counts={g:len(rows) for g,rows in kana_rows.items()}
    pos_counts=write_pos_index(root,kana_rows,pos_tags,levels)
    write_browse_index(root,kana_rows,pos_tags,levels)
    return covered,kana_counts,pos_counts

def prepare_public_indices(master,root,levels):
    # Spawned worker owns its read-only connection and disjoint output paths.
    with closing(ro(master)) as db:
        return write_public_indices(db,root,levels)

def _export(master,output,examples=None,tomoshi=None,*,prepared_chinese=None,index_workers=1):
    # Internal only: the orchestrator creates this sidecar from the same read-only
    # master and allowlisted Tomoshi source inside its own temporary directory.
    # The public CLI/API cannot accept arbitrary prepared databases.
    if type(index_workers) is not int or index_workers not in (1,2):
        raise ValueError('index_workers must be 1 or 2')
    if prepared_chinese is not None and tomoshi is None:
        raise ValueError('prepared sidecar requires its Tomoshi source')
    output=Path(output)
    if output.exists(): raise FileExistsError(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    tmp=Path(tempfile.mkdtemp(prefix='public-',dir=output.parent))
    try:
        with ExitStack() as stack:
            m=stack.enter_context(closing(ro(master))); md=meta(m)
            x=stack.enter_context(closing(ro(examples))) if examples else None
            if x is not None and meta(x).get('master_source_sha256',meta(x).get('sha256'))!=md['sha256']: raise ValueError('example snapshot mismatch')
            z=None; levels={}; sources=['dictionary']; extra_hashes=[]
            if x is not None: sources.append('examples'); extra_hashes.append(meta(x).get('source_sha256',meta(x).get('example_sha256','')))
            if tomoshi:
                extra_hashes.append(digest(tomoshi))
                if prepared_chinese is None:
                    z=stack.enter_context(closing(sqlite3.connect(str(tmp/'chinese.sqlite'))));open_tomoshi(m,tomoshi,z)
                else:
                    z=stack.enter_context(closing(ro(prepared_chinese)))
                levels=dict(z.execute('SELECT ent_seq,level FROM public_levels')); sources+=['chinese','levels']
            references=collect_references(z,m,stack.enter_context(closing(ro(tomoshi)))) if z is not None else []
            reference_ids={r['id'] for r in references};reference_only=0
            supplements=Supplements(load_supplements()) if z is not None else None
            version_parts=[md['sha256'],*extra_hashes,'catalog-11-complete-producer',producer_fingerprint()]
            if supplements is not None:
                version_parts.extend([digest(SUPPLEMENT_DATA),digest(CORRECTION_DATA),
                    digest(Path(__file__).with_name('chinese_sense_match.py')),
                    digest(Path(__file__).with_name('chinese_gloss_variants.py')),
                    digest(Path(__file__).with_name('chinese_references.py'))])
            version=hashlib.sha256(js(version_parts).encode()).hexdigest()[:20]
            root=tmp/version; (root/'entries').mkdir(parents=True); (root/'search').mkdir(); (root/'levels').mkdir(); (root/'kana').mkdir()
            future=None
            if index_workers==2:
                pool=stack.enter_context(ProcessPoolExecutor(max_workers=1,mp_context=multiprocessing.get_context('spawn')))
                future=pool.submit(prepare_public_indices,Path(master),root,levels)
            buckets=JsonShards(root/'entries',1024); level_rows=defaultdict(list); pos_tags={}; count=0; chinese_count=0; ex_count=0
            example_sql=example_query(x) if x is not None else None
            entry_ids=(r[0] for r in m.execute('SELECT ent_seq FROM entries ORDER BY ent_seq'))
            while ids:=tuple(islice(entry_ids,EXPORT_BATCH_ENTRIES)):
                example_batch=example_rows_many(x,ids,example_sql) if x is not None else {}
                chinese_batch=chinese_lookup_many(z,ids) if z is not None else {}
                for row in base_entries(m,ids):
                    eid=row['id']
                    if future is None:pos_tags[eid]=entry_groups(row)
                    if x is not None:
                        row['examples']=example_batch.get(eid,[]);ex_count+=bool(row['examples'])
                    if z is not None:
                        zz=chinese_batch.get(eid)
                        row['translations']=zz['translations'] if zz else []
                        row['notes']=zz['notes'] if zz else []
                        chinese_count+=bool(row['translations'])
                        reference_only+=eid in reference_ids and not row['translations']
                        supplements.match(row)
                    if eid in levels:
                        level=levels[eid];row['levels']=[dict(source='Tomoshi/community',level=level)]
                        level_rows[level].append([eid,(row['forms'] or row['readings'])[0],row['readings'][0]])
                    buckets.add(eid%1024,row);count+=1
            buckets.finish(); del buckets
            for level,rows in level_rows.items(): (root/'levels'/f'{level}.json').write_text(js(rows),encoding='utf-8')
            if future is not None:
                covered,kana_counts,pos_counts=future.result()
            else:
                covered,kana_counts,pos_counts=write_public_indices(m,root,levels,pos_tags)
            if covered!=count:raise ValueError('kana index does not cover all dictionary entries')
            manifest=dict(posIndex=True,posCounts=pos_counts,kanaIndex=True,kanaCounts=kana_counts,mode='public',snapshot=md['sha256'],created=md['created'],version=version,entries=count,levelCount=len(levels),chineseCount=chinese_count,exampleCount=ex_count,sources=sources,credits={k:CREDITS[k] for k in sources},license=LICENSE,modifications='Restructured into JSON shards; selected languages, aligned example and Chinese senses, filtered unresolved links, indexed form/reading and source POS; no official JLPT data.')
            manifest.update(browseIndex=BROWSE_SCHEMA,browseBlockSize=BROWSE_BLOCK_SIZE)
            if z is not None:
                (root/REFERENCE_FILE).write_text(js(references),encoding='utf-8')
                manifest.update(chineseReferenceCount=len(references),chineseReferenceOnlyCount=reference_only,
                                chineseCandidateCount=sum('candidate' in ref for row in references for ref in row['references']))
                published=supplements.finish()
                (root/SUPPLEMENT_FILE).write_text(js(published),encoding='utf-8')
                manifest.update(chineseSupplementCount=len(published),chineseSupplementEntryCount=len({r['id'] for r in published}))
                write_chinese_buckets(root,references,published)
                manifest.update(chineseIndex=CHINESE_BUCKET_SCHEMA,chineseBucketCount=CHINESE_BUCKET_COUNT)
                if any(supplements.skipped.values()):print('Chinese supplements skipped: '+js(dict(supplements.skipped)),file=sys.stderr)
            (tmp/'manifest.json').write_text(js(manifest),encoding='utf-8')
        (tmp/'chinese.sqlite').unlink(missing_ok=True)
        size=sum(p.stat().st_size for p in tmp.rglob('*') if p.is_file())
        if size>750*1024*1024: raise ValueError('public export exceeds size budget')
        tmp.rename(output); return {**manifest,'bytes':size}
    finally:
        if tmp.exists(): shutil.rmtree(tmp)

