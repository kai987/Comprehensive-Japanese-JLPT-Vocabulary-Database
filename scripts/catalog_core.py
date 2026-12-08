"""Stable public records and indices, independent of reference proposals.

Only original aligned translations, source notes and community levels are
included here. Reference candidates and supplemental translations are rebuilt
by the outer exporter from their own bounded source sets.
"""
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack,closing
from itertools import islice
import multiprocessing
from pathlib import Path

try:
    from .frequencies import ro
    from .chinese import lookup_many as chinese_lookup_many
    from .kana_index import collect_kana,shard_name
    from .json_shards import JsonShards
    from .pos_index import groups_for,entry_groups,write_pos_index
    from .catalog_common import meta,js,example_query,example_rows_many,base_entries,EXPORT_BATCH_ENTRIES
    from .browse_index import write_browse_index,SCHEMA as BROWSE_SCHEMA,BLOCK_SIZE as BROWSE_BLOCK_SIZE
except ImportError:
    from frequencies import ro
    from chinese import lookup_many as chinese_lookup_many
    from kana_index import collect_kana,shard_name
    from json_shards import JsonShards
    from pos_index import groups_for,entry_groups,write_pos_index
    from catalog_common import meta,js,example_query,example_rows_many,base_entries,EXPORT_BATCH_ENTRIES
    from browse_index import write_browse_index,SCHEMA as BROWSE_SCHEMA,BLOCK_SIZE as BROWSE_BLOCK_SIZE


def write_public_indices(db,root,levels,pos_tags=None):
    indices=JsonShards(root/'search',256)
    for eid,form,reading,key,rkey in db.execute('SELECT ent_seq,form,reading,form_key,reading_key FROM search_pairs ORDER BY form_key,ent_seq,reading_key'):
        if key:indices.add(ord(key[0])%256,[key,eid,form,reading,rkey,levels.get(eid,'')])
    indices.finish()
    if pos_tags is None:
        codes=defaultdict(set)
        for eid,value in db.execute("SELECT ent_seq,value FROM annotations WHERE scope='sense' AND tag='pos'"):
            codes[eid].add(value.strip('&;'))
        pos_tags={eid:groups_for(values) for eid,values in codes.items()}
    kana_rows=collect_kana(db.execute('SELECT ent_seq,form,reading FROM search_pairs'))
    covered=len({row[0] for rows in kana_rows.values() for row in rows})
    for group,rows in kana_rows.items():
        (root/'kana'/shard_name(group)).write_text(js([(*row,levels.get(row[0],'')) for row in rows]),encoding='utf-8')
    kana_counts={group:len(rows) for group,rows in kana_rows.items()}
    pos_counts=write_pos_index(root,kana_rows,pos_tags,levels)
    write_browse_index(root,kana_rows,pos_tags,levels)
    return covered,kana_counts,pos_counts


def prepare_public_indices(master,root,levels):
    with closing(ro(master)) as db:return write_public_indices(db,root,levels)


def write_core(master,root,examples=None,chinese=None,*,workers=1,cache=None):
    if type(workers) is not int or workers not in (1,2):raise ValueError('workers must be 1 or 2')
    if cache is not None and (examples is None or chinese is None):
        raise ValueError('core cache requires all verified public database layers')
    root=Path(root)
    with ExitStack() as stack:
        m=stack.enter_context(closing(ro(master)))
        x=stack.enter_context(closing(ro(examples))) if examples else None
        z=stack.enter_context(closing(ro(chinese))) if chinese else None
        if x is not None and meta(x).get('master_source_sha256',meta(x).get('sha256'))!=meta(m)['sha256']:
            raise ValueError('example snapshot mismatch')
        expected=m.execute('SELECT count(*) FROM entries').fetchone()[0]
        if cache is not None:
            found=cache.load_into(root,expected)
            if found is not None:return found,True
        if root.is_symlink() or (root.exists() and (not root.is_dir() or any(root.iterdir()))):
            raise ValueError('core output is not empty')
        for directory in ('entries','search','levels','kana'):(root/directory).mkdir(parents=True)
        levels=dict(z.execute('SELECT ent_seq,level FROM public_levels')) if z is not None else {}
        future=None
        if workers==2:
            pool=stack.enter_context(ProcessPoolExecutor(max_workers=1,mp_context=multiprocessing.get_context('spawn')))
            future=pool.submit(prepare_public_indices,Path(master),root,levels)
        buckets=JsonShards(root/'entries',1024);level_rows=defaultdict(list);pos_tags={}
        count=chinese_count=example_count=0
        example_sql=example_query(x) if x is not None else None
        entry_ids=(row[0] for row in m.execute('SELECT ent_seq FROM entries ORDER BY ent_seq'))
        while ids:=tuple(islice(entry_ids,EXPORT_BATCH_ENTRIES)):
            examples_batch=example_rows_many(x,ids,example_sql) if x is not None else {}
            chinese_batch=chinese_lookup_many(z,ids) if z is not None else {}
            for row in base_entries(m,ids):
                eid=row['id']
                if future is None:pos_tags[eid]=entry_groups(row)
                if x is not None:
                    row['examples']=examples_batch.get(eid,[]);example_count+=bool(row['examples'])
                if z is not None:
                    translated=chinese_batch.get(eid)
                    row['translations']=translated['translations'] if translated else []
                    row['notes']=translated['notes'] if translated else []
                    chinese_count+=bool(row['translations'])
                if eid in levels:
                    level=levels[eid];row['levels']=[dict(source='Tomoshi/community',level=level)]
                    level_rows[level].append([eid,(row['forms'] or row['readings'])[0],row['readings'][0]])
                buckets.add(eid%1024,row);count+=1
        buckets.finish()
        for level,rows in level_rows.items():(root/'levels'/f'{level}.json').write_text(js(rows),encoding='utf-8')
        if future is None:covered,kana_counts,pos_counts=write_public_indices(m,root,levels,pos_tags)
        else:covered,kana_counts,pos_counts=future.result()
        if covered!=count or count!=expected:raise ValueError('core indices do not cover all dictionary entries')
    return {'entries':count,'levelCount':len(levels),'chineseCount':chinese_count,'exampleCount':example_count,
            'kanaCounts':kana_counts,'posCounts':pos_counts,'browseIndex':BROWSE_SCHEMA,
            'browseBlockSize':BROWSE_BLOCK_SIZE},False
