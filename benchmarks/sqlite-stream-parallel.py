"""Isolated full-source comparison: current Python vs a bounded Rust pipe.
No production code changes. Use the real current vocab.insert, identical SQLite
and source snapshots; no disk-based row stream and no dropped validation.
"""
import argparse, concurrent.futures, contextlib, gzip, hashlib, importlib.util, json, os, resource, shutil, sqlite3, statistics, struct, subprocess, sys, time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts import vocab, examples, catalog, public_catalog

BASELINE='f1409d0c48a4013e551eaadfa4095711e67439ba'
SOURCE_SHA='18bcfffb78a3d3d00b2d54280aa9569bceb712dd251e4cf1b0214f03c392df66'
EXAMPLES_SHA='0c27a0f4e78d48dc5951664859caf95e7ed8ac51f764497b86305f94e0d89d20'
ENTRIES=219427
IDS={sql:i for i,sql in enumerate(vocab.INSERT_SQL)}
U32=struct.Struct('<I'); I64=struct.Struct('<q')

def load_benchmark():
    spec=importlib.util.spec_from_file_location('data_build',ROOT/'benchmarks/data-build-performance.py')
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    return mod
bench=load_benchmark()

class PipeSink:
    def __init__(self,stream,limit=1024*1024):
        self.stream=stream;self.limit=limit;self.buffer=bytearray();self.rows=0;self.bytes=0
    def flush(self):
        if self.buffer:
            self.stream.write(self.buffer);self.bytes+=len(self.buffer);self.buffer.clear()
    def execute(self,sql,args=()):
        b=self.buffer;b.append(IDS[sql])
        for value in args:
            if value is None:b.append(0)
            elif type(value) is int:b.append(1);b.extend(I64.pack(value))
            elif isinstance(value,str):
                data=value.encode('utf-8');b.append(2);b.extend(U32.pack(len(data)));b.extend(data)
            else:raise TypeError(type(value))
        self.rows+=1
        if len(b)>=self.limit:self.flush()
    def executemany(self,sql,rows):
        for row in rows:self.execute(sql,row)
    def finish(self):
        self.flush();self.stream.write(b'\xff');self.bytes+=1;self.stream.flush()

def hybrid(source,out,rust):
    sql_dir=out.parent/'sql';sql_dir.mkdir()
    (sql_dir/'schema.sql').write_text(vocab.SCHEMA,encoding='utf-8')
    (sql_dir/'indexes.sql').write_text(vocab.INDEXES,encoding='utf-8')
    partial=out.with_suffix('.partial.sqlite')
    started=time.perf_counter()
    with subprocess.Popen([str(rust),'-',str(partial),str(sql_dir)],stdin=subprocess.PIPE,stdout=subprocess.PIPE) as p:
        try:
            sink=PipeSink(p.stdin);n=0;root=None
            with gzip.open(source,'rb') as f:
                for event,e in vocab.entry_events(f):
                    if root is None:
                        root=e
                        if event!='start' or e.getparent() is not None or e.tag!='JMdict' or e.get('version')!='1.10':raise ValueError('invalid root')
                        dtd=e.getroottree().docinfo.internalDTD
                        if dtd is not None:sink.executemany(vocab.INSERT_SQL[1],[(x.name,x.content or '') for x in dtd.iterentities()])
                        sink.executemany(vocab.INSERT_SQL[0],[('schema_version','1'),('created',e.get('created','')),('xml_version',e.get('version','')),('sha256',vocab.digest(source)),('source','JMdict NG / EDRDG'),('source_url','https://www.edrdg.org/jmdict/j_jmdict.html')])
                    if event=='end' and e.tag=='entry':
                        vocab.insert(sink,e);n+=1;e.clear()
                        while e.getprevious() is not None:del e.getparent()[0]
            if n!=ENTRIES:raise ValueError('entry count mismatch')
            sink.finish();p.stdin.close()
            producer_elapsed=time.perf_counter()-started
            result=json.loads(p.stdout.read())
            if p.wait()!=0:raise RuntimeError('Rust writer failed')
            if result['rows']!=sink.rows:raise ValueError('stream row count mismatch')
            with contextlib.closing(sqlite3.connect(partial)) as db:
                if result['sqlite_source_id']!=db.execute('select sqlite_source_id()').fetchone()[0]:raise ValueError('different SQLite')
                counts=vocab.stats(db)
            if counts['entries']!=ENTRIES:raise ValueError('entry count mismatch')
            partial.replace(out)
            return counts,{**result,'producer_including_backpressure_seconds':round(producer_elapsed,3),'stream_bytes':sink.bytes,'intermediate_row_file_bytes':0}
        except BaseException:
            p.kill();p.wait();partial.unlink(missing_ok=True)
            raise

def prepare_chinese(master,tomoshi,out):
    with contextlib.closing(catalog.ro(master)) as m, contextlib.closing(sqlite3.connect(out)) as db:
        catalog.open_tomoshi(m,tomoshi,db)

def single(mode,source,tomoshi,work,rust,producer):
    work.mkdir(parents=True,exist_ok=False)
    master=work/'master.sqlite';ex=work/'examples.sqlite';out=work/'public';zh=work/'chinese.sqlite'
    phase={};detail={};evidence={}
    def measured(name,fn,*a):
        t=time.perf_counter();r=fn(*a);phase[name]=time.perf_counter()-t;return r
    if mode=='hybrid':
        counts,detail=measured('master_build',hybrid,source/'JMdict_NG.gz',master,rust)
    else:counts=measured('master_build',vocab.build,source/'JMdict_NG.gz',master,ENTRIES)
    if mode=='parallel':
        # Separate processes (not GIL-bound threads), each opens read-only master.
        # They do not share writable DBs; producer copies the finished sidecar
        # into the unchanged export function through SQLite backup.
        start=time.perf_counter()
        with concurrent.futures.ProcessPoolExecutor(max_workers=2) as pool:
            a=pool.submit(examples.build,master,source/'JMdict_e_NG_examp.gz',ex)
            b=pool.submit(prepare_chinese,master,tomoshi,zh)
            ex_counts=a.result();b.result()
        phase['examples_and_tomoshi_parallel']=time.perf_counter()-start
        old_open=catalog.open_tomoshi
        def existing_sidecar(m,t,db):
            with contextlib.closing(sqlite3.connect(zh)) as src:src.backup(db)
        catalog.open_tomoshi=existing_sidecar
        try:manifest=measured('public_export_after_parallel',catalog.export,master,out,ex,tomoshi)
        finally:catalog.open_tomoshi=old_open
    else:
        ex_counts=measured('examples_build',examples.build,master,source/'JMdict_e_NG_examp.gz',ex)
        old_open=catalog.open_tomoshi
        def preserve_sidecar(m,t,db):
            old_open(m,t,db)
            with contextlib.closing(sqlite3.connect(zh)) as dest:db.backup(dest)
        catalog.open_tomoshi=preserve_sidecar
        try:manifest=measured('public_export_including_tomoshi',catalog.export,master,out,ex,tomoshi)
        finally:catalog.open_tomoshi=old_open
    summary=measured('seal',public_catalog.seal,out,producer)
    total=sum(phase.values())
    # Fingerprinting deliberately excluded from timed phases.
    for name,path in [('master',master),('examples',ex),('chinese',zh)]:
        with contextlib.closing(sqlite3.connect(path)) as db:evidence[name]=bench.validate_db(db)
    evidence['public_files']=json.loads((out/public_catalog.INVENTORY).read_text())['files']
    evidence['manifest']=manifest;evidence['master_counts']=counts;evidence['example_counts']=ex_counts
    return {'mode':mode,'seconds':round(total,3),'phase_seconds':{k:round(v,3) for k,v in phase.items()},
            'peak_parent_rss_mib':round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,2),
            'peak_child_rss_mib':round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss/1024,2),
            'rust_detail':detail,'summary':summary,'evidence':evidence}

def main():
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--tomoshi',type=Path,required=True)
    p.add_argument('--work',type=Path,required=True);p.add_argument('--rust',type=Path,required=True);p.add_argument('--producer',required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--single',choices=('python','hybrid','parallel'));p.add_argument('--repeats',type=int,default=2)
    a=p.parse_args()
    if a.single:
        result=single(a.single,a.source,a.tomoshi,a.work,a.rust,a.producer)
        a.output.write_text(json.dumps(result,ensure_ascii=False));return
    for name,expected in [('JMdict_NG.gz',SOURCE_SHA),('JMdict_e_NG_examp.gz',EXAMPLES_SHA)]:
        if vocab.digest(a.source/name)!=expected:raise ValueError('wrong snapshot')
    a.work.mkdir(parents=True,exist_ok=True)
    modes=['python','hybrid','parallel'];runs={k:[] for k in modes};reference=None
    for i in range(a.repeats):
        for mode in modes[i%3:]+modes[:i%3]:
            w=a.work/f'{i}-{mode}';r=w.with_suffix('.json')
            subprocess.run([sys.executable,__file__,'--source',str(a.source),'--tomoshi',str(a.tomoshi),'--work',str(w),'--rust',str(a.rust),'--producer',a.producer,'--output',str(r),'--single',mode],check=True)
            item=json.loads(r.read_text());evidence=item.pop('evidence')
            if reference is None:reference=evidence
            elif evidence!=reference:raise ValueError('full database/public file mismatch: '+str([k for k in reference if reference[k]!=evidence.get(k)]))
            runs[mode].append(item);print('TRIAL',json.dumps(item),flush=True)
            shutil.rmtree(w);r.unlink()
    medians={k:{'seconds':round(statistics.median(x['seconds'] for x in v),3),
                'master_build_seconds':round(statistics.median(x['phase_seconds']['master_build'] for x in v),3)} for k,v in runs.items()}
    report={'scope':'same runner, current production Python parser/SQLite engine; bounded pipe vs Python; separate-process example/Tomoshi parallel preparation; includes sidecar backup overhead for all modes; excludes independent fingerprinting/network/deploy/compilation',
            'baseline_commit':BASELINE,'source_sha256':SOURCE_SHA,'equivalent':True,'public_files':len(reference['public_files']),'runs':runs,'medians':medians}
    a.output.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
if __name__=='__main__':main()
