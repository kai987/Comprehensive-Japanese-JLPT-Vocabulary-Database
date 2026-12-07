"""Real JMdict baseline/profile and bounded Python parser/writer pipeline experiment.

No production modifications. All modes preserve the current XML parser, source
order, schema, FK enforcement, count checks, index creation and integrity_check.
"""
import argparse, contextlib, gzip, hashlib, json, multiprocessing, os, queue, resource, sqlite3, statistics, subprocess, sys, threading, time, traceback
from collections import defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts import vocab

BASELINE='860c976cc4887df6e5f0d2f429ce486ffc1384b1'
SOURCE_SHA='18bcfffb78a3d3d00b2d54280aa9569bceb712dd251e4cf1b0214f03c392df66'
ENTRIES=219427
MODES=('serial','thread','process')
BATCH_ROWS=20000
QUEUE_BATCHES=2

def fingerprint(path):
    with contextlib.closing(sqlite3.connect(path)) as db:
        if db.execute('PRAGMA foreign_key_check').fetchone() or db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
            raise ValueError('independent database integrity check failed')
        schema=list(db.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type,name"))
        enc=json.JSONEncoder(ensure_ascii=False,separators=(',',':')).encode
        tables={}
        for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
            if not name.isidentifier():raise ValueError('unexpected table')
            h=hashlib.sha256();count=0
            for row in db.execute('SELECT * FROM "'+name+'" ORDER BY rowid'):
                h.update(enc(row).encode());h.update(b'\n');count+=1
            tables[name]={'rows':count,'sha256':h.hexdigest()}
        return {'schema_sha256':hashlib.sha256(enc(schema).encode()).hexdigest(),
                'tables':tables,'sqlite_source_id':db.execute('SELECT sqlite_source_id()').fetchone()[0]}

def parse_source(source,writer):
    # Copied verbatim from the pinned production builder's parsing block.
    with gzip.open(source,'rb') as f:
        events=vocab.entry_events(f)
        root=None
        for event,e in events:
            if root is None:
                root=e
                if event!='start' or e.getparent() is not None or e.tag!='JMdict' or e.get('version')!='1.10': raise ValueError('expected JMdict NG 1.10')
                dtd=e.getroottree().docinfo.internalDTD
                if dtd is not None:
                    writer.executemany('INSERT INTO entity_codes VALUES(?,?)',[(x.name,x.content or '') for x in dtd.iterentities()])
                writer.executemany('INSERT INTO metadata VALUES(?,?)',[('schema_version','1'),('created',e.get('created','')),('xml_version',e.get('version','')),('sha256',vocab.digest(source)),('source','JMdict NG / EDRDG'),('source_url','https://www.edrdg.org/jmdict/j_jmdict.html')])
            if event=='end' and e.tag=='entry':
                vocab.insert(writer,e); e.clear()
                while e.getprevious() is not None: del e.getparent()[0]

    writer.flush()

def consume(out,items,result,stop):
    db=None;times=defaultdict(float);counts=None;rows=0;batches=0
    try:
        t=time.perf_counter()
        db=sqlite3.connect(out);db.executescript(vocab.SCHEMA);db.execute('PRAGMA synchronous=OFF')
        times['setup']=time.perf_counter()-t
        while not stop.is_set():
            t=time.perf_counter()
            try:batch=items.get(timeout=.2)
            except queue.Empty:
                times['wait_for_batches']+=time.perf_counter()-t;continue
            times['wait_for_batches']+=time.perf_counter()-t
            if batch is None:break
            t=time.perf_counter()
            for sql,records in zip(vocab.INSERT_SQL,batch):
                if records:db.executemany(sql,records);rows+=len(records)
            times['write_batches']+=time.perf_counter()-t;batches+=1
        if stop.is_set():raise RuntimeError('producer aborted')
        t=time.perf_counter()
        db.executescript(vocab.INDEXES);times['index_and_commit']=time.perf_counter()-t
        t=time.perf_counter()
        counts=vocab.stats(db)
        if counts['entries']!=ENTRIES:raise ValueError('entry count mismatch')
        if db.execute('PRAGMA foreign_key_check').fetchone() or db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
            raise ValueError('SQLite integrity failed')
        times['stats_and_integrity']=time.perf_counter()-t
        t=time.perf_counter();db.commit();db.close();db=None;times['close']=time.perf_counter()-t
        result.put(('ok',{'counts':counts,'rows':rows,'batches':batches,'writer_seconds':dict(times)}))
    except BaseException:
        if db is not None:db.close()
        result.put(('error',traceback.format_exc()))

class PipelineBatch(vocab.InsertBatch):
    def __init__(self,items,worker,stop):
        super().__init__(None,BATCH_ROWS)
        self.items=items;self.worker=worker;self.stop=stop;self.wait_seconds=0.;self.batches=0;self.rows=0
    def send(self,value):
        start=time.perf_counter()
        while not self.stop.is_set():
            if not self.worker.is_alive():raise RuntimeError('SQLite writer exited early')
            try:
                self.items.put(value,timeout=.2)
                self.wait_seconds+=time.perf_counter()-start
                return
            except queue.Full:continue
        raise RuntimeError('pipeline aborted')
    def flush(self):
        if not self.size:return
        # Transfer ownership; never clear a queued list or share a writable DB.
        old=self.buffers
        self.send(old)
        self.rows+=self.size;self.batches+=1
        self.buffers=[[] for _ in vocab.INSERT_SQL];self.size=0

def rss_kib(pid):
    try:
        for line in Path(f'/proc/{pid}/status').read_text().splitlines():
            if line.startswith('VmRSS:'):return int(line.split()[1])
    except (OSError,ValueError):pass
    return 0

class MemorySample:
    def __init__(self):
        self.child=None;self.peak=0;self.stop=threading.Event()
    def __enter__(self):
        def poll():
            while not self.stop.is_set():
                total=rss_kib(os.getpid())+(rss_kib(self.child) if self.child else 0)
                self.peak=max(self.peak,total);self.stop.wait(.10)
        self.thread=threading.Thread(target=poll,daemon=True);self.thread.start();return self
    def __exit__(self,*_):
        self.stop.set();self.thread.join()

def pipeline(mode,source,out,sample):
    if mode=='thread':
        items=queue.Queue(maxsize=QUEUE_BATCHES);result=queue.Queue(maxsize=1);stop=threading.Event()
        worker=threading.Thread(target=consume,args=(out,items,result,stop),daemon=True)
    else:
        ctx=multiprocessing.get_context('spawn')
        items=ctx.Queue(maxsize=QUEUE_BATCHES);result=ctx.Queue(maxsize=1);stop=ctx.Event()
        worker=ctx.Process(target=consume,args=(out,items,result,stop),daemon=True)
    worker.start()
    if mode=='process':sample.child=worker.pid
    writer=PipelineBatch(items,worker,stop);start=time.perf_counter()
    success=False
    try:
        parse_source(source,writer)
        elapsed=time.perf_counter()-start
        writer.send(None)
        while True:
            try:status,data=result.get(timeout=1);break
            except queue.Empty:
                if not worker.is_alive():raise RuntimeError('writer exited without a report')
        worker.join()
        if status!='ok':raise RuntimeError(data)
        if data['rows']!=writer.rows or data['batches']!=writer.batches:raise ValueError('lost batch')
        success=True
        return data['counts'],{'producer_parse_including_queue_seconds':elapsed,
              'producer_queue_seconds':writer.wait_seconds,'rows':writer.rows,'batches':writer.batches,
              'writer_seconds':data['writer_seconds']}
    finally:
        if not success:
            stop.set()
            if mode=='process' and worker.is_alive():worker.terminate()
            worker.join(timeout=5)
        if mode=='process':
            if not success:items.cancel_join_thread()
            items.close();result.close()
            if success:items.join_thread()
        if not success:out.unlink(missing_ok=True)

def profile(source,out):
    """Coarse exclusive phase timers on actual current serial build."""
    times=defaultdict(float);calls=defaultdict(int);original=vocab.InsertBatch
    connect=sqlite3.connect;stats=vocab.stats;digest=vocab.digest
    class TimedBatch(original):
        def flush(self):
            if not self.size:return
            t=time.perf_counter()
            try:return super().flush()
            finally:times['sqlite_batch_write']+=time.perf_counter()-t;calls['flush']+=1
    class TimedDB:
        def __init__(self,db):self.db=db
        def executescript(self,sql):
            k='index_and_commit' if sql==vocab.INDEXES else 'schema'
            t=time.perf_counter()
            try:return self.db.executescript(sql)
            finally:times[k]+=time.perf_counter()-t
        def execute(self,sql,*args):
            if sql in ('PRAGMA foreign_key_check','PRAGMA integrity_check'):
                t=time.perf_counter()
                rows=self.db.execute(sql,*args).fetchall()
                times[sql]+=time.perf_counter()-t
                class Cursor:
                    def fetchone(self):return rows[0] if rows else None
                return Cursor()
            return self.db.execute(sql,*args)
        def __getattr__(self,key):return getattr(self.db,key)
    def timed_stats(db):
        t=time.perf_counter()
        try:return stats(db)
        finally:times['stats']+=time.perf_counter()-t
    def timed_digest(path):
        t=time.perf_counter()
        try:return digest(path)
        finally:times['source_hash']+=time.perf_counter()-t
    vocab.InsertBatch=TimedBatch;sqlite3.connect=lambda *a,**k:TimedDB(connect(*a,**k))
    vocab.stats=timed_stats;vocab.digest=timed_digest
    t=time.perf_counter()
    try:counts=vocab.build(source,out,ENTRIES)
    finally:vocab.InsertBatch=original;sqlite3.connect=connect;vocab.stats=stats;vocab.digest=digest
    total=time.perf_counter()-t
    times['parse_normalize_buffer_and_other']=max(0.,total-sum(times.values()))
    return counts,{'exclusive_coarse_phase_seconds':dict(times),'flush_count':calls['flush'],'instrumented_total':total}

def single(mode,source,out):
    start=time.perf_counter()
    with MemorySample() as sample:
        if mode=='serial':counts=vocab.build(source,out,ENTRIES);detail={}
        elif mode=='profile':counts,detail=profile(source,out)
        else:counts,detail=pipeline(mode,source,out,sample)
    elapsed=time.perf_counter()-start
    own_peak=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
    child_peak=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss/1024
    evidence=fingerprint(out)
    return {'mode':mode,'seconds':round(elapsed,3),'sampled_combined_rss_mib':round(sample.peak/1024,2),
            'parent_peak_rss_mib':round(own_peak,2),'child_peak_rss_mib':round(child_peak,2),
            'counts':counts,'detail':detail,'evidence':evidence}

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--source',type=Path,required=True);p.add_argument('--work',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--single',choices=(*MODES,'profile'));a=p.parse_args()
    if a.single:
        a.output.write_text(json.dumps(single(a.single,a.source,a.work),ensure_ascii=False));return
    if vocab.digest(a.source)!=SOURCE_SHA:raise ValueError('wrong source SHA-256')
    a.work.mkdir(parents=True,exist_ok=True);runs={k:[] for k in MODES};reference=None
    def trial(mode):
        nonlocal reference
        db=a.work/'trial.sqlite';report=a.work/'trial.json'
        subprocess.run([sys.executable,__file__,'--source',str(a.source),'--work',str(db),'--output',str(report),'--single',mode],check=True)
        row=json.loads(report.read_text());evidence=row.pop('evidence')
        if reference is None:reference=evidence
        elif evidence!=reference:raise ValueError('database mismatch: '+mode)
        print('TRIAL',json.dumps(row,ensure_ascii=False),flush=True)
        db.unlink();report.unlink();return row
    for i in range(3):
        for mode in MODES[i:]+MODES[:i]:runs[mode].append(trial(mode))
    prof=trial('profile')
    medians={k:{field:round(statistics.median(x[field] for x in v),3) for field in ('seconds','sampled_combined_rss_mib','parent_peak_rss_mib','child_peak_rss_mib')} for k,v in runs.items()}
    base=medians['serial']['seconds'];memory=medians['serial']['sampled_combined_rss_mib']
    for row in medians.values():row['reduction_percent']=round(100*(base-row['seconds'])/base,2)
    eligible=[k for k in MODES[1:] if medians[k]['reduction_percent']>=10 and medians[k]['sampled_combined_rss_mib']<=memory+96]
    report={'scope':'same-runner real master build; three rotated trials per mode plus instrumented serial profile; independent table hashes excluded from timings',
            'baseline_commit':BASELINE,'source_sha256':SOURCE_SHA,'equivalent':True,'batch_rows':BATCH_ROWS,'queued_batches':QUEUE_BATCHES,
            'admission':{'minimum_master_reduction_percent':10,'maximum_added_sampled_rss_mib':96},
            'recommendation':min(eligible,key=lambda k:medians[k]['seconds']) if eligible else 'retain_serial',
            'medians':medians,'runs':runs,'profile':prof,'reference':reference,
            'memory_note':'100 ms sampled sum of RSS; shared pages can be counted twice and short peaks may be missed. Individual process high-water marks also recorded.'}
    a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
