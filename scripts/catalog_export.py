"""Whitelist-only public JSON export and independent index construction."""
import sqlite3, tempfile, shutil, hashlib, sys
from contextlib import closing, ExitStack
from itertools import islice
from pathlib import Path
try:
    from . import expression_examples
    from . import lookup_indexes, english_search
    from .frequencies import ro, digest
    from .chinese import lookup_many as chinese_lookup_many
    from .catalog_common import LICENSE,CREDITS,meta,js,base_entries,EXPORT_BATCH_ENTRIES
    from .public_tomoshi import open_tomoshi
    from .chinese_references import collect as collect_references,FILENAME as REFERENCE_FILE
    from .chinese_supplements import Supplements,load as load_supplements,DATA as SUPPLEMENT_DATA,FILENAME as SUPPLEMENT_FILE
    from .chinese_corrections import DATA as CORRECTION_DATA
    from .catalog_identity import producer_fingerprint
    from .catalog_core import write_core,write_public_indices,prepare_public_indices
    from .chinese_buckets import write_chinese_buckets,SCHEMA as CHINESE_BUCKET_SCHEMA,BUCKET_COUNT as CHINESE_BUCKET_COUNT
except ImportError:
    import expression_examples
    import lookup_indexes, english_search
    from frequencies import ro, digest
    from chinese import lookup_many as chinese_lookup_many
    from catalog_common import LICENSE,CREDITS,meta,js,base_entries,EXPORT_BATCH_ENTRIES
    from public_tomoshi import open_tomoshi
    from chinese_references import collect as collect_references,FILENAME as REFERENCE_FILE
    from chinese_supplements import Supplements,load as load_supplements,DATA as SUPPLEMENT_DATA,FILENAME as SUPPLEMENT_FILE
    from chinese_corrections import DATA as CORRECTION_DATA
    from catalog_identity import producer_fingerprint
    from catalog_core import write_core,write_public_indices,prepare_public_indices
    from chinese_buckets import write_chinese_buckets,SCHEMA as CHINESE_BUCKET_SCHEMA,BUCKET_COUNT as CHINESE_BUCKET_COUNT

def export(master,output,examples=None,tomoshi=None,*,japanese_sources=None):
    """Whitelist-only public derivative; never accepts exams, frequencies or private scores."""
    return _export(master,output,examples,tomoshi,japanese_sources=japanese_sources)

def reference_only_count(chinese,references):
    """Query only reference IDs, with the same aligned-translation projection."""
    identifiers=iter(sorted({row['id'] for row in references}));count=0
    while ids:=tuple(islice(identifiers,EXPORT_BATCH_ENTRIES)):
        translated=chinese_lookup_many(chinese,ids)
        count+=sum(not translated.get(eid,{}).get('translations') for eid in ids)
    return count


def match_supplements(master,chinese,supplements):
    """Revalidate registry targets without assembling the full dictionary."""
    identifiers=iter(sorted(supplements.records))
    while requested:=tuple(islice(identifiers,EXPORT_BATCH_ENTRIES)):
        marks=','.join('?' for _ in requested)
        ids=tuple(row[0] for row in master.execute(
            'SELECT ent_seq FROM entries WHERE ent_seq IN ('+marks+') ORDER BY ent_seq',requested))
        if not ids:continue
        translated=chinese_lookup_many(chinese,ids)
        for entry in base_entries(master,ids):
            entry['translations']=translated.get(entry['id'],{}).get('translations',[])
            supplements.match(entry)
    return supplements.finish()


def _export(master,output,examples=None,tomoshi=None,*,prepared_chinese=None,index_workers=1,core_cache=None,core_state=None,japanese_sources=None):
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
            z=None; chinese=None; sources=['dictionary']; extra_hashes=[]
            if x is not None: sources.append('examples'); extra_hashes.append(meta(x).get('source_sha256',meta(x).get('example_sha256','')))
            if tomoshi:
                extra_hashes.append(digest(tomoshi))
                if prepared_chinese is None:
                    chinese=tmp/'chinese.sqlite'
                    z=stack.enter_context(closing(sqlite3.connect(str(chinese))));open_tomoshi(m,tomoshi,z)
                else:
                    chinese=Path(prepared_chinese)
                    z=stack.enter_context(closing(ro(chinese)))
                sources+=['chinese','levels']
            references=collect_references(z,m,stack.enter_context(closing(ro(tomoshi)))) if z is not None else []
            supplements=Supplements(load_supplements()) if z is not None else None
            version_parts=[md['sha256'],*extra_hashes,'catalog-11-complete-producer',producer_fingerprint()]
            if japanese_sources is not None:
                # The importer validates the pinned source archive hashes. A
                # capability marker also separates enabled and legacy builds.
                version_parts.append('japanese-sidecar-1')
            if supplements is not None:
                version_parts.extend([digest(SUPPLEMENT_DATA),digest(CORRECTION_DATA),
                    digest(Path(__file__).with_name('chinese_sense_match.py')),
                    digest(Path(__file__).with_name('chinese_gloss_variants.py')),
                    digest(Path(__file__).with_name('chinese_references.py'))])
            version=hashlib.sha256(js(version_parts).encode()).hexdigest()[:20]
            root=tmp/version
            core,hit=write_core(master,root,examples,chinese,workers=index_workers,cache=core_cache)
            if core_state is not None:core_state.update(summary=core,hit=hit)
            manifest=dict(posIndex=True,posCounts=core['posCounts'],kanaIndex=True,kanaCounts=core['kanaCounts'],mode='public',snapshot=md['sha256'],created=md['created'],version=version,entries=core['entries'],levelCount=core['levelCount'],chineseCount=core['chineseCount'],exampleCount=core['exampleCount'],sources=sources,credits={k:CREDITS[k] for k in sources},license=LICENSE,modifications='Restructured into JSON shards; selected languages, aligned example and Chinese senses, filtered unresolved links, indexed form/reading and source POS; no official JLPT data.')
            manifest.update(browseIndex=core['browseIndex'],browseBlockSize=core['browseBlockSize'])
            if z is not None:
                (root/REFERENCE_FILE).write_text(js(references),encoding='utf-8')
                manifest.update(chineseReferenceCount=len(references),chineseReferenceOnlyCount=reference_only_count(z,references),
                                chineseCandidateCount=sum('candidate' in ref for row in references for ref in row['references']))
                published=match_supplements(m,z,supplements)
                (root/SUPPLEMENT_FILE).write_text(js(published),encoding='utf-8')
                manifest.update(chineseSupplementCount=len(published),chineseSupplementEntryCount=len({r['id'] for r in published}))
                write_chinese_buckets(root,references,published)
                manifest.update(chineseIndex=CHINESE_BUCKET_SCHEMA,chineseBucketCount=CHINESE_BUCKET_COUNT)
                if any(supplements.skipped.values()):print('Chinese supplements skipped: '+js(dict(supplements.skipped)),file=sys.stderr)
            if japanese_sources is not None:
                try:from .japanese_layer import write_layer
                except ImportError:from japanese_layer import write_layer
                manifest.update(write_layer(master,root,japanese_sources))
                try:from .japanese_learning import write_layer as write_learning
                except ImportError:from japanese_learning import write_layer as write_learning
                manifest.update(write_learning(root))
            try:from .pitch_accent import write_layer as write_pitch
            except ImportError:from pitch_accent import write_layer as write_pitch
            manifest.update(write_pitch(root))
            if z is not None:
                try:from .chinese_search import write_index
                except ImportError:from chinese_search import write_index
                manifest.update(write_index(root))
            manifest.update(expression_examples.write_layer(root, manifest))
            manifest.update(lookup_indexes.write_indexes(root, manifest))
            manifest.update(english_search.write_index(root))
            (tmp/'manifest.json').write_text(js(manifest),encoding='utf-8')
        (tmp/'chinese.sqlite').unlink(missing_ok=True)
        size=sum(p.stat().st_size for p in tmp.rglob('*') if p.is_file())
        if size>750*1024*1024: raise ValueError('public export exceeds size budget')
        tmp.rename(output); return {**manifest,'bytes':size}
    finally:
        if tmp.exists(): shutil.rmtree(tmp)

