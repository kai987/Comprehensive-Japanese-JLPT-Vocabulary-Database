"""Build public catalog from verified sources; parallel independent sidecars.

The CLI is invoked after the existing raw-source and Tomoshi checksum checks.
No user-supplied prepared sidecar is accepted. All publication is staged until
the existing full structural and cryptographic seal succeeds.
"""
import argparse, concurrent.futures, json, multiprocessing, os, sqlite3, tempfile, time
from contextlib import closing
from pathlib import Path
from . import vocab, examples, catalog, public_catalog
from .layer_cache import LayerCache
from .export_cache import ExportCache,identity as export_identity
from . import public_sources

def available_workers():
    try:cpus=len(os.sched_getaffinity(0))
    except AttributeError:cpus=os.cpu_count() or 1
    return 2 if cpus>=2 else 1

def prepare_chinese(master,tomoshi,dest):
    started=time.perf_counter()
    with closing(catalog.ro(master)) as m, closing(sqlite3.connect(dest)) as db:
        report=catalog.open_tomoshi(m,tomoshi,db)
        # The same committed sidecar is consumed read-only by the exporter.
    return report,time.perf_counter()-started

def prepare_chinese_layer(master,tomoshi,dest,cache):
    started=time.perf_counter()
    if cache is None:
        report,_=prepare_chinese(master,tomoshi,dest)
        return dest,report,time.perf_counter()-started,False
    path,report,hit=cache.use('chinese',lambda db:prepare_chinese(master,tomoshi,db)[0])
    return path,report,time.perf_counter()-started,hit

def build(source,tomoshi,work,output,producer,*,workers=None,expected_entries=None,inspect_databases=None,layer_cache=None,export_cache=None,frozen=None,japanese_sources=None):
    source,tomoshi,work,output=map(Path,(source,tomoshi,work,output))
    workers=available_workers() if workers is None else workers
    if type(workers) is not int or workers not in (1,2):raise ValueError('workers must be 1 or 2')
    # Historical benchmark callers must prove both full source archives before
    # using their original date. The production CLI has no implicit age bypass.
    if frozen is not None:public_sources.check(source,frozen=frozen)
    if output.exists() or output.is_symlink():raise FileExistsError(output)
    output.parent.mkdir(parents=True,exist_ok=True);work.mkdir(parents=True,exist_ok=True)
    master=work/'master.sqlite';example=work/'examples.sqlite';phase={}
    started=time.perf_counter();reuse={k:False for k in ('master','examples','chinese')}
    cache=LayerCache(layer_cache,source,tomoshi) if layer_cache is not None else None
    core_cache=ExportCache(export_cache,export_identity(source,tomoshi)) if export_cache is not None else None
    with tempfile.TemporaryDirectory(prefix='catalog-build-',dir=output.parent) as stage:
        stage=Path(stage);chinese=stage/'chinese.sqlite';public=stage/'public'
        def measured(name,fn,*args,**kwargs):
            t=time.perf_counter();result=fn(*args,**kwargs);phase[name]=time.perf_counter()-t;return result
        if cache is None:
            master_counts=measured('master_build',vocab.build,source/'JMdict_NG.gz',master,expected_entries,replace=True,workers=workers)
        else:
            master,master_counts,reuse['master']=measured('master_build',cache.use,'master',
                lambda db:vocab.build(source/'JMdict_NG.gz',db,expected_entries,workers=workers),expected_entries)
        def build_examples():
            if cache is None:return example,examples.build(master,source/'JMdict_e_NG_examp.gz',example,replace=True),False
            return cache.use('examples',lambda db:examples.build(master,source/'JMdict_e_NG_examp.gz',db),master_counts['entries'])
        t=time.perf_counter()
        if workers==2:
            # Spawn a separate interpreter, not a fork with inherited SQLite handles.
            # Both jobs read the completed master; only their separate outputs are writable.
            with concurrent.futures.ProcessPoolExecutor(max_workers=1,mp_context=multiprocessing.get_context('spawn')) as pool:
                future=pool.submit(prepare_chinese_layer,master,tomoshi,chinese,cache)
                example,example_counts,reuse['examples']=measured('examples_build',build_examples)
                chinese,alignment,tomoshi_seconds,reuse['chinese']=future.result()
        else:
            example,example_counts,reuse['examples']=measured('examples_build',build_examples)
            chinese,alignment,tomoshi_seconds,reuse['chinese']=prepare_chinese_layer(master,tomoshi,chinese,cache)
        phase['tomoshi_total']=tomoshi_seconds
        phase['examples_and_tomoshi_wall']=time.perf_counter()-t
        core_state={}
        manifest=measured('public_export_excluding_tomoshi',catalog._export,master,public,example,tomoshi,
                          prepared_chinese=chinese,index_workers=workers,core_cache=core_cache,core_state=core_state,
                          japanese_sources=japanese_sources)
        summary=measured('seal',public_catalog.seal,public,producer,workers=workers,frozen=frozen)
        if core_cache is not None and not core_state['hit']:
            measured('export_cache_save',core_cache.store_sealed,public,producer,frozen=frozen)
        # Test/benchmark-only observer; not callable through the CLI. Its work is
        # deliberately excluded from the production performance measurement.
        phase['cold_build_total']=time.perf_counter()-started
        if inspect_databases is not None:inspect_databases(master,example,chinese)
        if output.exists() or output.is_symlink():raise FileExistsError(output)
        public.rename(output)
    return {'workers':workers,'layer_reuse':reuse,'export_cache_reuse':core_state['hit'],
            'export_cache_key':core_cache.key if core_cache is not None else None,
            'phase_seconds':{k:round(v,3) for k,v in phase.items()},
            'master_counts':master_counts,'example_counts':example_counts,**alignment,
            'manifest':manifest,'summary':summary}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path);p.add_argument('tomoshi',type=Path)
    p.add_argument('work',type=Path);p.add_argument('output',type=Path);p.add_argument('producer')
    p.add_argument('--workers',type=int,choices=(1,2));p.add_argument('--layer-cache',type=Path)
    p.add_argument('--export-cache',type=Path);p.add_argument('--japanese-sources',type=Path);a=p.parse_args()
    print(json.dumps(build(a.source,a.tomoshi,a.work,a.output,a.producer,workers=a.workers,
                           layer_cache=a.layer_cache,export_cache=a.export_cache,japanese_sources=a.japanese_sources),ensure_ascii=False))

if __name__=='__main__':main()
