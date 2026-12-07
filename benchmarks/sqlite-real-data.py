"""Experimental full-source comparison. Production builder is imported unchanged."""
import argparse,contextlib,gzip,hashlib,json,os,resource,sqlite3,statistics,struct,subprocess,sys,time
from collections import defaultdict
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import vocab
from lxml import etree as ET

TABLES=('metadata','entity_codes','entries','forms','readings','search_pairs','senses','glosses','xrefs','annotations')
WIDTHS=(2,2,2,3,4,5,2,6,10,6)
SQL=tuple('INSERT INTO '+t+' VALUES('+','.join('?' for _ in range(n))+')' for t,n in zip(TABLES,WIDTHS))
IDS={s:i for i,s in enumerate(SQL)}
EXPECTED_SHA='18bcfffb78a3d3d00b2d54280aa9569bceb712dd251e4cf1b0214f03c392df66'
EXPECTED_ENTRIES=219427
BATCH_LIMIT=20000

def encode(row):
    out=bytearray()
    for value in row:
        if value is None:out.append(0)
        elif type(value) is int:out.append(1);out.extend(struct.pack('<q',value))
        elif isinstance(value,str):
            data=value.encode('utf-8');out.append(2);out.extend(struct.pack('<I',len(data)));out.extend(data)
        else:raise TypeError(type(value))
    return out

def rows(path):
    with open(path,'rb',buffering=1024*1024) as f:
        def read(n):
            b=f.read(n)
            if len(b)!=n:raise ValueError('truncated row stream')
            return b
        while tag:=f.read(1):
            i=tag[0];row=[]
            for _ in range(WIDTHS[i]):
                t=read(1)[0]
                if t==0:row.append(None)
                elif t==1:row.append(struct.unpack('<q',read(8))[0])
                elif t==2:row.append(read(struct.unpack('<I',read(4))[0]).decode('utf-8'))
                else:raise ValueError('invalid row field')
            yield i,tuple(row)

def verify_source(source):
    digest=vocab.digest(source)
    if digest!=EXPECTED_SHA:raise ValueError('wrong source snapshot: '+digest)
    return digest

class BatchConnection:
    """Only experimental INSERT transport changes; dependencies flush in FK order."""
    def __init__(self,db):
        self.db=db;self.buffers=[[] for _ in SQL];self.size=0
    def flush(self):
        for sql,items in zip(SQL,self.buffers):
            if items:self.db.executemany(sql,items);items.clear()
        self.size=0
    def execute(self,sql,args=()):
        if sql in IDS:
            self.buffers[IDS[sql]].append(tuple(args));self.size+=1
            if self.size>=BATCH_LIMIT:self.flush()
            return None
        self.flush();return self.db.execute(sql,args)
    def executemany(self,sql,seq):
        if sql not in IDS:
            self.flush();return self.db.executemany(sql,seq)
        for row in seq:self.execute(sql,row)
    def executescript(self,sql):
        self.flush();return self.db.executescript(sql)
    def commit(self):self.flush();return self.db.commit()
    def __getattr__(self,name):return getattr(self.db,name)

def fingerprint(path):
    with contextlib.closing(sqlite3.connect(path)) as db:
        source_id=db.execute('SELECT sqlite_source_id()').fetchone()[0]
        schema=db.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type,name").fetchall()
        counts={};hashes={}
        for table in TABLES:
            h=hashlib.sha256();n=0
            for row in db.execute('SELECT * FROM '+table+' ORDER BY rowid'):
                h.update(encode(row));n+=1
            hashes[table]=h.hexdigest();counts[table]=n
        return {'counts':counts,'table_sha256':hashes,'schema_sha256':hashlib.sha256(json.dumps(schema,ensure_ascii=False,separators=(',',':')).encode()).hexdigest(),'sqlite_source_id':source_id}

def metric(start):
    return {'seconds':round(time.perf_counter()-start,3),'peak_rss_mib':round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,2)}

def raw(mode,source,out):
    connect=sqlite3.connect
    timings=defaultdict(float);calls=defaultdict(int)
    insert=vocab.insert;stats=vocab.stats;digest=vocab.digest
    class Profile:
        def __init__(self,db):self.db=db
        def execute(self,sql,args=()):
            if sql in IDS:k='insert_sqlite_calls'
            elif 'integrity_check' in sql or 'foreign_key_check' in sql:k='integrity_query_execute'
            else:k='other_sqlite_execute'
            t=time.perf_counter()
            try:
                result=self.db.execute(sql,args)
                if k=='integrity_query_execute':
                    # Execute the exact original fetchone outside this timer; count
                    # this stage as query dispatch, not the full check.
                    return result
                return result
            finally:timings[k]+=time.perf_counter()-t;calls[k]+=1
        def executemany(self,sql,seq):
            t=time.perf_counter()
            try:return self.db.executemany(sql,seq)
            finally:timings['insert_sqlite_calls']+=time.perf_counter()-t;calls['insert_sqlite_calls']+=1
        def executescript(self,sql):
            k='create_indexes_and_commit' if sql==vocab.INDEXES else 'create_schema'
            t=time.perf_counter()
            try:return self.db.executescript(sql)
            finally:timings[k]+=time.perf_counter()-t;calls[k]+=1
        def __getattr__(self,name):return getattr(self.db,name)
    def timed_insert(db,e):
        t=time.perf_counter()
        try:return insert(db,e)
        finally:timings['entry_processing_including_sqlite']+=time.perf_counter()-t;calls['entry_processing_including_sqlite']+=1
    def timed_stats(db):
        t=time.perf_counter()
        try:return stats(db)
        finally:timings['count_tables']+=time.perf_counter()-t
    def timed_digest(p):
        t=time.perf_counter()
        try:return digest(p)
        finally:timings['source_sha256']+=time.perf_counter()-t
    if mode=='python_batch':sqlite3.connect=lambda *a,**k:BatchConnection(connect(*a,**k))
    elif mode=='python_profile':
        sqlite3.connect=lambda *a,**k:Profile(connect(*a,**k))
        vocab.insert=timed_insert;vocab.stats=timed_stats;vocab.digest=timed_digest
    start=time.perf_counter()
    try:counts=vocab.build(source,out,EXPECTED_ENTRIES)
    finally:sqlite3.connect=connect;vocab.insert=insert;vocab.stats=stats;vocab.digest=digest
    result=metric(start);result['counts']=counts
    if mode=='python_profile':
        result['phase_seconds']={k:round(v,3) for k,v in timings.items()}
        result['phase_calls']=dict(calls)
        result['phase_note']='Instrumented build only; per-call timings include measurement overhead and entry processing includes SQLite calls. Integrity execute excludes cursor fetch.'
    result['fingerprint']=fingerprint(out)
    return result

class Capture:
    def __init__(self,f):self.f=f;self.count=0
    def execute(self,sql,args=()):
        self.f.write(bytes([IDS[sql]]));self.f.write(encode(args));self.count+=1
    def executemany(self,sql,seq):
        for row in seq:self.execute(sql,row)

def capture(source,stream,sql_dir):
    start=time.perf_counter();n=0
    sql_dir.mkdir(parents=True,exist_ok=True)
    (sql_dir/'schema.sql').write_text(vocab.SCHEMA,encoding='utf-8')
    (sql_dir/'indexes.sql').write_text(vocab.INDEXES,encoding='utf-8')
    with stream.open('wb',buffering=1024*1024) as out,gzip.open(source,'rb') as f:
        sink=Capture(out);root=None
        for event,e in ET.iterparse(f,events=('start','end'),resolve_entities=False,load_dtd=False,no_network=True):
            if root is None:
                root=e
                if e.tag!='JMdict' or e.get('version')!='1.10':raise ValueError('not NG 1.10')
                dtd=e.getroottree().docinfo.internalDTD
                if dtd is not None:sink.executemany(SQL[1],[(x.name,x.content or '') for x in dtd.iterentities()])
                sink.executemany(SQL[0],[('schema_version','1'),('created',e.get('created','')),('xml_version',e.get('version','')),('sha256',vocab.digest(source)),('source','JMdict NG / EDRDG'),('source_url','https://www.edrdg.org/jmdict/j_jmdict.html')])
            if event=='end' and e.tag=='entry':
                vocab.insert(sink,e);n+=1;e.clear()
                while e.getprevious() is not None:del e.getparent()[0]
    if n!=EXPECTED_ENTRIES:raise ValueError('unexpected source size')
    return {**metric(start),'entries':n,'rows':sink.count,'stream_bytes':stream.stat().st_size}

def replay(mode,stream,out):
    start=time.perf_counter()
    with contextlib.closing(sqlite3.connect(out)) as db:
        db.executescript(vocab.SCHEMA);db.execute('PRAGMA synchronous=OFF')
        writer=BatchConnection(db) if mode=='replay_python_batch' else db
        t=time.perf_counter();n=0
        for i,row in rows(stream):writer.execute(SQL[i],row);n+=1
        if isinstance(writer,BatchConnection):writer.flush()
        db.commit();insert_seconds=time.perf_counter()-t
        t=time.perf_counter();db.executescript(vocab.INDEXES);index_seconds=time.perf_counter()-t
        t=time.perf_counter();counts=vocab.stats(db)
        if db.execute('PRAGMA foreign_key_check').fetchone() or db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('integrity failed')
        check_seconds=time.perf_counter()-t
    return {**metric(start),'rows':n,'insert_decode_commit_seconds':round(insert_seconds,3),'index_seconds':round(index_seconds,3),'count_integrity_seconds':round(check_seconds,3),'counts':counts,'fingerprint':fingerprint(out)}

def invoke(mode,source,out):
    return json.loads(subprocess.check_output([sys.executable,__file__,'--single',mode,str(source),str(out)],text=True))

def report(kind,source,work,rust=None):
    work.mkdir(parents=True,exist_ok=True);sha=verify_source(source);reference=None
    results=defaultdict(list);profile=None;prep=None;out=work/'db.sqlite'
    def accept(item):
        nonlocal reference
        f=item.pop('fingerprint')
        if reference is None:reference=f
        elif f!=reference:raise ValueError('schema or full-table hash differs')
        if f['counts']['entries']!=EXPECTED_ENTRIES:raise ValueError('entry count mismatch')
        out.unlink()
        return item
    if kind=='raw':
        for i in range(3):
            for mode in (['python_original','python_batch'] if i%2==0 else ['python_batch','python_original']):
                item=accept(invoke(mode,source,out));results[mode].append(item);print(mode,i,item['seconds'],flush=True)
        profile=accept(invoke('python_profile',source,out))
    else:
        stream=work/'rows.bin';sql_dir=work/'sql'
        prep=json.loads(subprocess.check_output([sys.executable,__file__,'--capture',str(source),str(stream),str(sql_dir)],text=True))
        print('Capture',prep,flush=True)
        for i in range(3):
            modes=['replay_python','replay_python_batch','replay_rust']
            for mode in modes[i:]+modes[:i]:
                if mode=='replay_rust':
                    # Native executable reports timed write/index/validation phases.
                    t=time.perf_counter()
                    raw_result=json.loads(subprocess.check_output([str(rust),str(stream),str(out),str(sql_dir)],text=True))
                    wall=time.perf_counter()-t
                    item={**raw_result,'seconds':round(wall,3),'fingerprint':fingerprint(out)}
                    if raw_result['sqlite_source_id']!=item['fingerprint']['sqlite_source_id']:raise ValueError('Rust/Python SQLite source mismatch')
                else:item=invoke(mode,stream,out)
                if item['rows']!=prep['rows']:raise ValueError('stream count mismatch')
                item=accept(item);results[mode].append(item);print(mode,i,item['seconds'],flush=True)
        stream.unlink()
    medians={k:{field:round(statistics.median(r[field] for r in items),3) for field in ('seconds','peak_rss_mib','insert_decode_commit_seconds','index_seconds','count_integrity_seconds') if all(field in r for r in items)} for k,items in results.items()}
    return {'scope':kind,'source_sha256':sha,'python':sys.version,'full_database_equivalent':True,'reference':reference,'runs':results,'median':medians,'instrumented_profile':profile,'capture':prep}

def main():
    if sys.argv[1]=='--single':
        _,_,mode,source,out=sys.argv
        result=replay(mode,Path(source),Path(out)) if mode.startswith('replay_') else raw(mode,Path(source),Path(out))
        print(json.dumps(result));return
    if sys.argv[1]=='--capture':
        print(json.dumps(capture(*map(Path,sys.argv[2:]))));return
    p=argparse.ArgumentParser();p.add_argument('kind',choices=('raw','replay'));p.add_argument('source',type=Path);p.add_argument('work',type=Path);p.add_argument('output',type=Path);p.add_argument('--rust',type=Path)
    a=p.parse_args();r=report(a.kind,a.source,a.work,a.rust)
    a.output.write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2))
if __name__=='__main__':main()
