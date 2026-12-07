"""Same-runner full-source SQLite batch/cache tuning, with exact table equality.

Uses the accepted production parser and transaction logic without changing
production defaults. Tests one variable at a time and a combined candidate.
All runs use identical schema/index/FK/integrity checks.
"""
import argparse, contextlib, hashlib, importlib.util, json, resource, sqlite3, statistics, subprocess, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts import vocab

BASELINE='8beb97f47e27a3741af537a433055972af44f57c'
SOURCE_SHA='18bcfffb78a3d3d00b2d54280aa9569bceb712dd251e4cf1b0214f03c392df66'
ENTRIES=219427
CONFIGS={
 'control':(20000,0,0),
 'batch_5000':(5000,0,0),
 'batch_80000':(80000,0,0),
 'cache_16m':(20000,16384,0),
 'cache_64m':(20000,65536,0),
 'cache_64m_temp_memory':(20000,65536,1),
 'batch_80000_cache_64m':(80000,65536,0),
}
def fingerprint(db):
    schema=list(db.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type,name"))
    tables={}
    enc=json.JSONEncoder(ensure_ascii=False,separators=(',',':')).encode
    for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
        if not name.isidentifier():raise ValueError('unexpected table')
        h=hashlib.sha256();count=0
        for row in db.execute('SELECT * FROM "'+name+'" ORDER BY rowid'):
            h.update(enc(row).encode());h.update(b'\n');count+=1
        tables[name]={'rows':count,'sha256':h.hexdigest()}
    return {'schema_sha256':hashlib.sha256(enc(schema).encode()).hexdigest(),'tables':tables}

def single(mode,source,out):
    batch,cache,temp=CONFIGS[mode];original_connect=sqlite3.connect
    settings={}
    def tuned_connect(*a,**k):
        db=original_connect(*a,**k)
        try:
            if cache:db.execute(f'PRAGMA cache_size=-{cache}')
            if temp:db.execute('PRAGMA temp_store=MEMORY')
            settings.update({x:db.execute('PRAGMA '+x).fetchone()[0] for x in ('cache_size','temp_store','page_size','journal_mode')})
            return db
        except BaseException:db.close();raise
    start=time.perf_counter()
    sqlite3.connect=tuned_connect
    try:counts=vocab.build(source,out,expected_entries=ENTRIES,batch_rows=batch)
    finally:sqlite3.connect=original_connect
    elapsed=time.perf_counter()-start
    rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
    with contextlib.closing(original_connect(out)) as db:
        evidence=fingerprint(db)
        engine=db.execute('SELECT sqlite_source_id()').fetchone()[0]
    return {'mode':mode,'batch_rows':batch,'cache_kib_requested':cache,'temp_memory':bool(temp),'effective_pragmas':settings,
            'seconds':round(elapsed,3),'peak_build_rss_mib':round(rss,2),'db_bytes':out.stat().st_size,
            'sqlite_source_id':engine,'counts':counts,'evidence':evidence}

def main():
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--work',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--single',choices=CONFIGS)
    a=p.parse_args()
    if a.single:
        r=single(a.single,a.source,a.work)
        a.output.write_text(json.dumps(r,ensure_ascii=False));return
    if vocab.digest(a.source)!=SOURCE_SHA:raise ValueError('wrong source SHA-256')
    a.work.mkdir(parents=True,exist_ok=True);runs={k:[] for k in CONFIGS};reference=None;engine=None
    # Two screening repetitions in reverse order, then 3 alternating
    # repetitions of control and best admissible configuration.
    def trial(mode,stage):
        nonlocal reference,engine
        db=a.work/'trial.sqlite';report=a.work/'trial.json'
        subprocess.run([sys.executable,__file__,'--source',str(a.source),'--work',str(db),'--output',str(report),'--single',mode],check=True)
        row=json.loads(report.read_text());evidence=row.pop('evidence')
        if reference is None:reference=evidence;engine=row['sqlite_source_id']
        elif evidence!=reference or row['sqlite_source_id']!=engine:raise RuntimeError('database mismatch: '+mode)
        row['stage']=stage;runs[mode].append(row)
        print('TRIAL',json.dumps(row,ensure_ascii=False),flush=True);db.unlink();report.unlink()
        return row
    modes=list(CONFIGS)
    for order in (modes,list(reversed(modes))):
        for mode in order:trial(mode,'screen')
    def med(mode,stage,field):return statistics.median(r[field] for r in runs[mode] if r['stage']==stage)
    base=med('control','screen','seconds');base_rss=med('control','screen','peak_build_rss_mib')
    screening={mode:{'seconds':round(med(mode,'screen','seconds'),3),'rss_mib':round(med(mode,'screen','peak_build_rss_mib'),2)} for mode in modes}
    # Limit additional master-process peak RSS to 96 MiB, and require 3%
    # screen improvement before investing in a confirmation run.
    eligible=[m for m in modes if m!='control' and screening[m]['rss_mib']<=base_rss+96 and screening[m]['seconds']<=base*.97]
    best=min(eligible,key=lambda m:screening[m]['seconds']) if eligible else None
    confirmation=None;recommendation='retain_control'
    if best:
        for i in range(3):
            for mode in (['control',best] if i%2==0 else [best,'control']):trial(mode,'confirm')
        c=med('control','confirm','seconds');b=med(best,'confirm','seconds')
        rss=med(best,'confirm','peak_build_rss_mib');control_rss=med('control','confirm','peak_build_rss_mib')
        improvement=100*(c-b)/c
        confirmation={'mode':best,'control_seconds':round(c,3),'candidate_seconds':round(b,3),
                      'reduction_percent':round(improvement,2),'control_rss_mib':round(control_rss,2),'candidate_rss_mib':round(rss,2)}
        if improvement>=3 and rss<=control_rss+96:recommendation=best
    report={'scope':'actual full JMdict master build, same runner; each trial a fresh process/database; timing excludes independent table hash comparison',
            'base_commit':BASELINE,'source_sha256':SOURCE_SHA,'equivalent':True,'sqlite_source_id':engine,
            'configurations':CONFIGS,'screening_medians':screening,'confirmation':confirmation,'recommendation':recommendation,
            'admission':{'minimum_confirmed_reduction_percent':3,'maximum_added_peak_rss_mib':96},
            'reference':reference,'runs':runs}
    a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
