"""JMdict NG local database builder, search and coverage CLI."""
import argparse, csv, gzip, hashlib, json, os, sqlite3, tempfile, unicodedata
from pathlib import Path
from functools import lru_cache
import multiprocessing, queue, traceback
from lxml import etree as ET

LANG = '{http://www.w3.org/XML/1998/namespace}lang'
SCHEMA = '''
PRAGMA foreign_keys=ON;
CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE entity_codes(code TEXT PRIMARY KEY,description TEXT NOT NULL);
CREATE TABLE entries(ent_seq INTEGER PRIMARY KEY,raw_xml TEXT NOT NULL);
CREATE TABLE forms(ent_seq INTEGER REFERENCES entries,ordinal INTEGER,form TEXT NOT NULL,PRIMARY KEY(ent_seq,ordinal));
CREATE TABLE readings(ent_seq INTEGER REFERENCES entries,ordinal INTEGER,reading TEXT NOT NULL,no_kanji INTEGER NOT NULL,PRIMARY KEY(ent_seq,ordinal));
CREATE TABLE senses(ent_seq INTEGER REFERENCES entries,sense_no INTEGER,PRIMARY KEY(ent_seq,sense_no));
CREATE TABLE glosses(ent_seq INTEGER,sense_no INTEGER,ordinal INTEGER,lang TEXT NOT NULL,kind TEXT,text TEXT NOT NULL,FOREIGN KEY(ent_seq,sense_no) REFERENCES senses,PRIMARY KEY(ent_seq,sense_no,ordinal));
CREATE TABLE annotations(ent_seq INTEGER REFERENCES entries,scope TEXT,ordinal INTEGER,tag TEXT,value TEXT,attrs_json TEXT);
CREATE TABLE xrefs(ent_seq INTEGER,sense_no INTEGER,ordinal INTEGER,type TEXT,dict TEXT,target_seq TEXT,target_sense TEXT,target_form TEXT,target_reading TEXT,label TEXT,FOREIGN KEY(ent_seq,sense_no) REFERENCES senses,PRIMARY KEY(ent_seq,sense_no,ordinal));
CREATE TABLE search_pairs(ent_seq INTEGER REFERENCES entries,form TEXT,reading TEXT,form_key TEXT,reading_key TEXT,PRIMARY KEY(ent_seq,form,reading));
'''
INDEXES = '''
CREATE INDEX search_form ON search_pairs(form_key,reading_key);
CREATE INDEX annotations_entry ON annotations(ent_seq,scope,ordinal);
CREATE INDEX xref_target ON xrefs(target_seq);
'''
TABLES = ('entries','forms','readings','senses','glosses','annotations','xrefs','search_pairs','entity_codes')

KATA_TO_HIRA={code:code-96 for code in range(ord('ァ'),ord('ヶ')+1)}

@lru_cache(maxsize=8192)
def norm(s):
    return unicodedata.normalize('NFKC',s.strip()).translate(KATA_TO_HIRA)

def text_content(node):
    # Unresolved DTD entities and mixed content remain on the original itertext path.
    return (node.text or '') if len(node)==0 else ''.join(node.itertext())

def entry_events(stream):
    """Filter callback traffic, not XML content. Retain the tree and unresolved entities."""
    events=ET.iterparse(stream,events=('start','end'),tag=('JMdict','entry'),
                        resolve_entities=False,load_dtd=False,no_network=True)
    for event,node in events:
        yield event,node


def digest(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()

# Flush in foreign-key dependency order. Each table retains source row order.
INSERT_TABLES=(('metadata',2),('entity_codes',2),('entries',2),('forms',3),
               ('readings',4),('search_pairs',5),('senses',2),('glosses',6),
               ('xrefs',10),('annotations',6))
INSERT_SQL=tuple('INSERT INTO '+t+' VALUES('+','.join('?' for _ in range(n))+')' for t,n in INSERT_TABLES)
INSERT_IDS={sql:i for i,sql in enumerate(INSERT_SQL)}
DEFAULT_BATCH_ROWS=20000

class InsertBatch:
    """Bounded insert-only buffer for a single build transaction."""
    def __init__(self,db,limit=DEFAULT_BATCH_ROWS):
        if type(limit) is not int or limit<1:raise ValueError('invalid insert batch size')
        self.db=db;self.limit=limit;self.buffers=[[] for _ in INSERT_SQL];self.size=0
    def execute(self,sql,args=()):
        self.buffers[INSERT_IDS[sql]].append(tuple(args));self.size+=1
        if self.size>=self.limit:self.flush()
    def executemany(self,sql,rows):
        idx=INSERT_IDS[sql]
        # Generated INSERT groups are already tuples; use C-level list.extend
        # while retaining the exact global row limit across all tables.
        if not isinstance(rows,(list,tuple)):
            for row in rows:self.execute(sql,row)
            return
        start=0
        while start<len(rows):
            count=min(self.limit-self.size,len(rows)-start)
            self.buffers[idx].extend(rows[start:start+count])
            self.size+=count;start+=count
            if self.size==self.limit:self.flush()
    def add_entry_groups(self,groups):
        """Append a complete entry's table groups with one capacity check."""
        count=sum(map(len,groups))
        if count<=self.limit-self.size:
            for buffer,rows in zip(self.buffers[2:],groups):
                if rows:buffer.extend(rows)
            self.size+=count
            if self.size==self.limit:self.flush()
        else:
            # Preserve the exact original per-table flush order for entries
            # crossing a batch boundary, including entries larger than a batch.
            for sql,rows in zip(INSERT_SQL[2:],groups):
                if rows:self.executemany(sql,rows)
    def flush(self):
        for sql,rows in zip(INSERT_SQL,self.buffers):
            if rows:self.db.executemany(sql,rows);rows.clear()
        self.size=0

_ANNOTATION_JSON=json.JSONEncoder(ensure_ascii=False,sort_keys=True).encode

def annotation_row(eid,scope,i,x):
    attrib=x.attrib
    attrs=_ANNOTATION_JSON(dict(attrib)) if attrib else '{}'
    return (eid,scope,i,x.tag,text_content(x),attrs)

def annotate(db,eid,scope,i,x):
    db.execute('INSERT INTO annotations VALUES(?,?,?,?,?,?)',annotation_row(eid,scope,i,x))

def insert(db,e):
    eid=int(e.findtext('ent_seq'))
    entry_row=(eid,ET.tostring(e,encoding='unicode',with_tail=False))
    batched=isinstance(db,InsertBatch)
    if not batched:db.execute(INSERT_SQL[2],entry_row)
    forms=[];form_rows=[];reading_rows=[];annotations=[]
    for i,k in enumerate(e.findall('k_ele'),1):
        form=k.findtext('keb');forms.append(form);form_rows.append((eid,i,form))
        for x in k:
            if x.tag!='keb':annotations.append(annotation_row(eid,'form',i,x))
    pairs=set()
    for i,r in enumerate(e.findall('r_ele'),1):
        reading=r.findtext('reb');no_kanji=False;restrictions=[]
        # Keep annotation order while collecting restrictions and the no-kanji flag.
        for x in r:
            tag=x.tag
            if tag=='reb':continue
            if tag=='re_nokanji':no_kanji=True;continue
            if tag=='re_restr':restrictions.append(x.text)
            annotations.append(annotation_row(eid,'reading',i,x))
        if restrictions and not set(restrictions).issubset(forms):raise ValueError(f'invalid reading restriction: {eid}')
        reading_rows.append((eid,i,reading,int(no_kanji)))
        reading_key=norm(reading)
        pairs.add((eid,reading,reading,reading_key,reading_key))
        if not no_kanji:
            for form in restrictions or forms:
                pairs.add((eid,form,reading,reading_key if form==reading else norm(form),reading_key))
    sense_rows=[];gloss_rows=[];xref_rows=[]
    for i,s in enumerate(e.findall('sense'),1):
        sense_rows.append((eid,i));j=0;k=0
        # Gloss and xref ordinals are independent; annotation order remains XML order.
        for x in s:
            tag=x.tag
            if tag=='gloss':
                j+=1
                gloss_rows.append((eid,i,j,x.get(LANG,'eng'),x.get('g_type'),text_content(x)))
            elif tag=='xref':
                k+=1
                xref_rows.append((eid,i,k,x.get('type'),x.get('dict'),x.get('seq'),x.get('sno'),x.get('xk'),x.get('xr'),text_content(x)))
            elif tag!='example':annotations.append(annotation_row(eid,'sense',i,x))
    for x in e:
        if x.tag not in ('ent_seq','k_ele','r_ele','sense'):annotations.append(annotation_row(eid,'entry',0,x))
    groups=(form_rows,reading_rows,sorted(pairs),sense_rows,gloss_rows,xref_rows,annotations)
    if batched:db.add_entry_groups(((entry_row,),*groups))
    else:
        # Keep the existing generic insert sink contract for tooling and callers.
        for sql,rows in zip(INSERT_SQL[3:],groups):
            if rows:db.executemany(sql,rows)

def stats(db):
    return {t:db.execute(f'SELECT count(*) FROM {t}').fetchone()[0] for t in TABLES}

def parse_source(source,writer):
    """Shared XML parser for serial and process builds; preserves source row order."""
    with gzip.open(source,'rb') as f:
        events=entry_events(f)
        root=None
        for event,e in events:
            if root is None:
                root=e
                if event!='start' or e.getparent() is not None or e.tag!='JMdict' or e.get('version')!='1.10': raise ValueError('expected JMdict NG 1.10')
                dtd=e.getroottree().docinfo.internalDTD
                if dtd is not None:
                    writer.executemany('INSERT INTO entity_codes VALUES(?,?)',[(x.name,x.content or '') for x in dtd.iterentities()])
                writer.executemany('INSERT INTO metadata VALUES(?,?)',[('schema_version','1'),('created',e.get('created','')),('xml_version',e.get('version','')),('sha256',digest(source)),('source','JMdict NG / EDRDG'),('source_url','https://www.edrdg.org/jmdict/j_jmdict.html')])
            if event=='end' and e.tag=='entry':
                insert(writer,e); e.clear()
                while e.getprevious() is not None: del e.getparent()[0]

    writer.flush()

def finish_database(db,expected_entries):
    db.executescript(INDEXES);result=stats(db)
    if not result['entries'] or (expected_entries is not None and result['entries']!=expected_entries):
        raise ValueError(f'entry count mismatch: {result}')
    if db.execute('PRAGMA foreign_key_check').fetchone() or db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
        raise ValueError('SQLite integrity failed')
    db.commit()
    return result

def open_build_database(temp):
    db=sqlite3.connect(temp)
    try:
        db.executescript(SCHEMA);db.execute('PRAGMA synchronous=OFF')
        return db
    except BaseException:
        db.close();raise

def _consume_batches(temp,items,result,expected_entries):
    """Single database owner in a spawned interpreter; never publish partial files."""
    db=None;rows=0;batches=0
    try:
        db=open_build_database(temp)
        while True:
            batch=items.get()
            if batch is None:break
            if len(batch)!=len(INSERT_SQL):raise ValueError('invalid insert batch')
            for sql,records in zip(INSERT_SQL,batch):
                if records:db.executemany(sql,records);rows+=len(records)
            batches+=1
        counts=finish_database(db,expected_entries)
        db.close();db=None
        result.send(('ok',counts,rows,batches))
    except BaseException as e:
        if db is not None:db.close()
        # Send data rather than arbitrary exception objects; preserve the known
        # validation/constraint error classes on the caller's side.
        result.send(('error',type(e).__name__,str(e),traceback.format_exc()))
    finally:result.close()

def _receive_writer(result,worker):
    if result.poll():return result.recv()
    if not worker.is_alive():
        if result.poll():return result.recv()
        raise RuntimeError(f'SQLite writer exited without a report (exit={worker.exitcode})')
    return None

def _raise_writer(report):
    kind,message,detail=report[1:]
    cls={'IntegrityError':sqlite3.IntegrityError,'OperationalError':sqlite3.OperationalError,
         'ValueError':ValueError}.get(kind,RuntimeError)
    raise cls(f'SQLite writer: {message}\n{detail}')

class ProcessInsertBatch(InsertBatch):
    """At most two queued batches plus the active producer and consumer batches."""
    def __init__(self,items,result,worker,limit):
        super().__init__(None,limit)
        self.items=items;self.result=result;self.worker=worker;self.rows=0;self.batches=0
    def send(self,value):
        while True:
            report=_receive_writer(self.result,self.worker)
            if report is not None:
                if report[0]=='error':_raise_writer(report)
                raise RuntimeError('SQLite writer finished before end of stream')
            try:self.items.put(value,timeout=.2);return
            except queue.Full:continue
    def flush(self):
        if not self.size:return
        # The queue's feeder may serialize asynchronously. Transfer ownership,
        # never mutate or clear lists after putting them onto the queue.
        self.send(self.buffers)
        self.rows+=self.size;self.batches+=1
        self.buffers=[[] for _ in INSERT_SQL];self.size=0

def _build_process(source,temp,expected_entries,batch_rows):
    ctx=multiprocessing.get_context('spawn')
    items=ctx.Queue(maxsize=2)
    receiver,sender=ctx.Pipe(duplex=False)
    worker=ctx.Process(target=_consume_batches,args=(temp,items,sender,expected_entries))
    started=False;success=False
    try:
        worker.start();started=True;sender.close()
        writer=ProcessInsertBatch(items,receiver,worker,batch_rows)
        parse_source(source,writer)
        writer.send(None)
        while True:
            if receiver.poll(.2):
                report=receiver.recv();break
            report=_receive_writer(receiver,worker)
            if report is not None:break
        if report[0]=='error':_raise_writer(report)
        if report[0]!='ok':raise RuntimeError('invalid SQLite writer report')
        _,counts,rows,batches=report
        worker.join(timeout=10)
        if worker.is_alive() or worker.exitcode!=0:raise RuntimeError('SQLite writer did not exit successfully')
        if (rows,batches)!=(writer.rows,writer.batches):raise ValueError('SQLite writer lost batch')
        # A committed DB is not returned to the caller before successful
        # completion, count checks, and the independent FK/integrity checks.
        success=True
        return counts
    finally:
        sender.close();receiver.close()
        if started:
            if not success and worker.is_alive():
                worker.terminate();worker.join(timeout=5)
                if worker.is_alive():worker.kill()
            worker.join()
            worker.close()
        if not success:items.cancel_join_thread()
        items.close()
        if success:items.join_thread()

def build(source,output,expected_entries=None,replace=False,*,batch_rows=DEFAULT_BATCH_ROWS,workers=1):
    source,output=Path(source),Path(output)
    if type(workers) is not int or workers not in (1,2):raise ValueError('workers must be 1 or 2')
    if type(batch_rows) is not int or batch_rows<1:raise ValueError('invalid insert batch size')
    if source.resolve()==output.resolve():raise ValueError('source equals output')
    if output.exists() and not replace:raise FileExistsError(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    fd,temp=tempfile.mkstemp(dir=output.parent,suffix='.sqlite.tmp');os.close(fd)
    db=None
    try:
        if workers==2:
            result=_build_process(source,temp,expected_entries,batch_rows)
        else:
            db=open_build_database(temp)
            parse_source(source,InsertBatch(db,batch_rows))
            result=finish_database(db,expected_entries)
            db.close();db=None
        if output.exists() and not replace:raise FileExistsError(output)
        os.replace(temp,output);return result
    finally:
        if db is not None:db.close()
        for suffix in ('','-journal','-wal','-shm'):
            Path(temp+suffix).unlink(missing_ok=True)

def connect(path):
    return sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)

def lookup(db,form,reading=None):
    sql='SELECT DISTINCT ent_seq FROM search_pairs WHERE form_key=?'; args=[norm(form)]
    if reading: sql+=' AND reading_key=?'; args.append(norm(reading))
    return [r[0] for r in db.execute(sql+' ORDER BY ent_seq',args)]

def entry(db,eid):
    if not db.execute('SELECT 1 FROM entries WHERE ent_seq=?',(eid,)).fetchone(): return None
    return {'ent_seq':eid,'forms':[r[0] for r in db.execute('SELECT form FROM forms WHERE ent_seq=? ORDER BY ordinal',(eid,))],'readings':[r[0] for r in db.execute('SELECT reading FROM readings WHERE ent_seq=? ORDER BY ordinal',(eid,))],'glosses':[dict(zip(('sense_no','language','text'),r)) for r in db.execute('SELECT sense_no,lang,text FROM glosses WHERE ent_seq=? ORDER BY sense_no,ordinal',(eid,))]}

def coverage(db,sample):
    groups={g:{'total':0,'matched':0,'ambiguous':0} for g in 'ABC'}; missing=[]; ambiguous=[]; seen=set()
    with open(sample,encoding='utf-8-sig',newline='') as f:
        for r in csv.DictReader(f):
            wid,form,reading=r['word_id'],r['lemma'],r['reading_hiragana']
            if wid in seen or not wid or not form or not reading: raise ValueError(f'invalid sample: {wid}')
            seen.add(wid); ids=lookup(db,form,reading)
            if not ids: missing.append(wid)
            if len(ids)>1: ambiguous.append(wid)
            for g in 'ABC':
                flag=r['sample_'+g]
                if flag not in ('0','1'): raise ValueError(f'invalid sample flag: {wid}')
                if flag=='1':
                    groups[g]['total']+=1; groups[g]['matched']+=bool(ids); groups[g]['ambiguous']+=len(ids)>1
    return {'sample_sha256':digest(sample),'unique_sample_rows':len(seen),'groups':groups,'missing_ids':missing,'ambiguous_ids':ambiguous,'method':'NFKC/kana-normalized form + reading; entry candidates, not verified sense/POS or alternate-form inference'}

def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='cmd',required=True)
    b=sub.add_parser('build'); b.add_argument('source'); b.add_argument('output'); b.add_argument('--expected-entries',type=int); b.add_argument('--replace',action='store_true');b.add_argument('--workers',type=int,choices=(1,2),default=1)
    q=sub.add_parser('lookup'); q.add_argument('database'); q.add_argument('form',nargs='?'); q.add_argument('--reading'); q.add_argument('--id',type=int)
    c=sub.add_parser('coverage'); c.add_argument('database'); c.add_argument('sample'); c.add_argument('--expect-c',nargs=2,type=int,metavar=('MATCHED','TOTAL'))
    s=sub.add_parser('stats'); s.add_argument('database')
    a=p.parse_args()
    if a.cmd=='build': result=build(a.source,a.output,a.expected_entries,a.replace,workers=a.workers)
    else:
        with connect(a.database) as db:
            if a.cmd=='lookup':
                if a.id is None and not a.form: p.error('lookup requires form or --id')
                result=[entry(db,i) for i in ([a.id] if a.id is not None else lookup(db,a.form,a.reading))]
            elif a.cmd=='stats': result={'metadata':dict(db.execute('SELECT key,value FROM metadata')),'counts':stats(db)}
            else:
                result=coverage(db,a.sample)
                if a.expect_c and a.expect_c!=[result['groups']['C'][k] for k in ('matched','total')]: raise SystemExit(json.dumps(result,ensure_ascii=False))
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__': main()
