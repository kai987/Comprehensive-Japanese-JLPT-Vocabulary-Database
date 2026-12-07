"""Real-source local API stress, exact baseline/candidate output comparison."""
import argparse, hashlib, json, resource, sqlite3, statistics, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
BASE='81a90dfed9fcadbc422eebbb2ec3755f714e4a99'
def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,separators=(',',':'),sort_keys=True).encode()).hexdigest()
def med(xs):return round(statistics.median(xs),3)

def run_one(repo,master,priority,out):
    sys.path.insert(0,str(repo))
    from scripts.catalog import Catalog
    from scripts.pos_index import POS_GROUPS
    from scripts.kana_index import GROUPS
    with closing(sqlite3.connect(master)) as db:
        terms=[r[0] for r in db.execute("SELECT form_key FROM search_pairs WHERE form_key<>'' ORDER BY ent_seq,form,reading LIMIT 96")]
    calls=[]
    for i in range(1200):
        group=GROUPS[i%len(GROUPS)] if i%3 else 'all'
        level=('','N1','N2','N3','N4','N5')[i%6]
        pos=('',*POS_GROUPS)[(i//6)%18]
        if i%4==0:calls.append(('search',terms[i%len(terms)][:2],'',60,level,pos))
        elif i%4==1:calls.append(('browse',group,level,1+i%7,pos))
        elif i%4==2:calls.append(('browse','all',level,1+i%7,pos))
        else:calls.append(('search',terms[i%len(terms)],'',60,'',pos))
    c=Catalog(master,priority=priority)
    # Warm just the common full indices, not every filter combination.
    start=time.perf_counter();c.kana_rows();c.pos_rows();warm=time.perf_counter()-start
    def execute(call):
        t=time.perf_counter();method,*args=call
        value=getattr(c,method)(*args)
        return digest(value),(time.perf_counter()-t)*1000
    t=time.perf_counter()
    with ThreadPoolExecutor(max_workers=8) as pool:rows=list(pool.map(execute,calls))
    duration=time.perf_counter()-t;latencies=sorted(x[1] for x in rows)
    report={'queries':len(calls),'threads':8,'warm_index_seconds':round(warm,3),'wall_seconds':round(duration,3),
            'median_ms':med(latencies),'p95_ms':round(latencies[int(.95*(len(latencies)-1))],3),
            'peak_rss_mib':round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,2),
            'output_hashes':[x[0] for x in rows]}
    out.write_text(json.dumps(report,ensure_ascii=False))
def main():
    if len(sys.argv)>1 and sys.argv[1]=='--single':
        _,_,repo,master,priority,out=sys.argv;run_one(Path(repo),Path(master),Path(priority),Path(out));return
    p=argparse.ArgumentParser();p.add_argument('--master',type=Path,required=True);p.add_argument('--catalog',type=Path,required=True)
    p.add_argument('--baseline',type=Path,required=True);p.add_argument('--work',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    a.work.mkdir(parents=True,exist_ok=True);priority=a.work/'priority.sqlite'
    m=json.loads((a.catalog/'manifest.json').read_text())
    with closing(sqlite3.connect(priority)) as db:
        db.executescript('CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT);CREATE TABLE level_records(resolved_ent_seq INTEGER,level TEXT);CREATE INDEX level_idx ON level_records(level,resolved_ent_seq);')
        db.execute('INSERT INTO metadata VALUES(?,?)',('master_source_sha256',m['snapshot']))
        for level in ('N1','N2','N3','N4','N5'):
            rows=json.loads((a.catalog/m['version']/'levels'/f'{level}.json').read_text())
            db.executemany('INSERT INTO level_records VALUES(?,?)',[(row[0],level) for row in rows])
        db.commit()
    results={}
    for label,repo in [('baseline',a.baseline),('candidate',ROOT)]:
        out=a.work/f'{label}.json'
        subprocess.run([sys.executable,__file__,'--single',str(repo.resolve()),str(a.master.resolve()),str(priority.resolve()),str(out)],check=True)
        results[label]=json.loads(out.read_text())
    ref=results['baseline'].pop('output_hashes');got=results['candidate'].pop('output_hashes')
    if ref!=got:raise ValueError('local API output mismatch')
    report={'baseline':BASE,'scope':'real JMdict master, priority fixture derived from verified public community levels, 1200 deterministic mixed browse/search requests, eight concurrent callers',
            'equivalent':True,'result_digest':digest(ref),'runs':results,'wall_reduction_percent':round(100*(1-results['candidate']['wall_seconds']/results['baseline']['wall_seconds']),2)}
    a.output.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
if __name__=='__main__':main()
