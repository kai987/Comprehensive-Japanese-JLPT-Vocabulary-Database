"""BCCWJ 1.1 frequency sidecar; keep SUW and LUW independent."""
import argparse, csv, hashlib, io, json, math, os, sqlite3, tempfile, unicodedata, zipfile
from collections import Counter
from pathlib import Path
UNITS=('LUW','SUW')
PREFIX=['rank','lForm','lemma','pos','subLemma','wType','frequency','pmw']
DDL='''CREATE TABLE sources(unit TEXT PRIMARY KEY,filename TEXT,sha256 TEXT,header_json TEXT,records INTEGER,total_frequency INTEGER,incomplete INTEGER);
CREATE TABLE frequencies(id INTEGER PRIMARY KEY,unit TEXT NOT NULL REFERENCES sources(unit),rank INTEGER,lform TEXT,lemma TEXT,pos TEXT,sublemma TEXT,wtype TEXT,frequency INTEGER,pmw REAL,form_key TEXT,reading_key TEXT,extra_tsv TEXT);'''
INSERT='INSERT INTO frequencies(unit,rank,lform,lemma,pos,sublemma,wtype,frequency,pmw,form_key,reading_key,extra_tsv) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)'

def norm(s):
    return ''.join(chr(ord(c)-96) if 'ァ'<=c<='ヶ' else c for c in unicodedata.normalize('NFKC',s.strip()))

def digest(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for b in iter(lambda:f.read(1048576),b''): h.update(b)
    return h.hexdigest()

def ro(path):
    return sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)

def build(luw,suw,output,expected=None,replace=False):
    output=Path(output); inputs=[Path(luw),Path(suw)]
    if output.resolve() in [p.resolve() for p in inputs]: raise ValueError('output equals input')
    if output.exists() and not replace: raise FileExistsError(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=output.parent,suffix='.sqlite.tmp'); os.close(fd)
    db=None; report={}
    try:
        db=sqlite3.connect(tmp); db.execute('PRAGMA foreign_keys=ON'); db.execute('PRAGMA synchronous=OFF')
        db.executescript(DDL); db.execute('BEGIN')
        for unit,path in zip(UNITS,inputs):
            n=total=incomplete=0; batch=[]; sha=digest(path)
            with zipfile.ZipFile(path) as z:
                members=[i for i in z.infolist() if not i.is_dir() and i.filename.endswith('.tsv')]
                if len(members)!=1: raise ValueError('expected one TSV')
                with z.open(members[0]) as raw, io.TextIOWrapper(raw,encoding='utf-8-sig',newline='') as f:
                    header=f.readline().rstrip('\r\n').split('\t')
                    if header[:8]!=PREFIX or len(header)!=80 or len(set(header))!=80: raise ValueError('unexpected TSV schema')
                    db.execute('INSERT INTO sources VALUES(?,?,?,?,0,0,0)',(unit,path.name,sha,json.dumps(header)))
                    for line in f:
                        fields=line.rstrip('\r\n').split('\t',8)
                        if len(fields)!=9 or fields[8].count('\t')!=71: raise ValueError(f'bad row {unit}/{n+1}')
                        rank,reading,lemma,pos,sublemma,wtype,freq,pmw,tail=fields
                        rank,freq,pmw=int(rank),int(freq),float(pmw)
                        if rank<1 or freq<0 or not math.isfinite(pmw) or pmw<0: raise ValueError(f'invalid metric {unit}/{n+1}')
                        n+=1; total+=freq; incomplete+=not all((lemma,reading,pos))
                        batch.append((unit,rank,reading,lemma,pos,sublemma,wtype,freq,pmw,norm(lemma),norm(reading),tail))
                        if len(batch)>=10000: db.executemany(INSERT,batch); batch.clear()
                    if batch: db.executemany(INSERT,batch)
            if not n or (expected and n!=expected[unit]): raise ValueError(f'row count mismatch: {unit} {n}')
            db.execute('UPDATE sources SET records=?,total_frequency=?,incomplete=? WHERE unit=?',(n,total,incomplete,unit))
            report[unit]={'records':n,'total_frequency':total,'incomplete':incomplete,'sha256':sha,'columns':len(header)}
        db.execute('CREATE INDEX freq_identity ON frequencies(unit,form_key,reading_key)')
        if db.execute('PRAGMA foreign_key_check').fetchone() or db.execute('PRAGMA integrity_check').fetchone()[0]!='ok': raise ValueError('SQLite integrity failed')
        db.commit(); db.close(); db=None
        if output.exists() and not replace: raise FileExistsError(output)
        os.replace(tmp,output); return report
    finally:
        if db is not None: db.close()
        if os.path.exists(tmp): os.unlink(tmp)

def lookup(db,unit,form,reading,aliases=(),strict_form=False):
    if unit not in UNITS or not form or not reading: raise ValueError('unit/form/reading required')
    result=[]; seen=set(); primary=norm(form); allowed={form,*aliases}
    for key in dict.fromkeys([primary]+[norm(a) for a in aliases if a]):
        for row in db.execute('SELECT id,rank,lemma,lform,pos,sublemma,wtype,frequency,pmw FROM frequencies WHERE unit=? AND form_key=? AND reading_key=? ORDER BY rank,id',(unit,key,norm(reading))):
            if strict_form and row[2] not in allowed: continue
            if row[0] not in seen:
                seen.add(row[0]); result.append(dict(zip(('id','rank','lemma','reading','pos','sublemma','wtype','frequency','pmw'),row),match='primary' if (row[2]==form if strict_form else key==primary) else 'alias'))
    return result

def dictionary_lookup(db,master,eid):
    pairs=master.execute('SELECT DISTINCT form,reading FROM search_pairs WHERE ent_seq=?',(eid,)).fetchall()
    return {unit:sorted({r['id']:r for f,k in pairs for r in lookup(db,unit,f,k)}.values(),key=lambda r:(r['rank'],r['id'])) for unit in UNITS}

def coverage(db,sample,strict_form=True):
    groups={u:{g:Counter(total=0,primary=0,alias=0,missing=0,multiple=0) for g in 'ABC'} for u in UNITS}; seen=set()
    with open(sample,encoding='utf-8-sig',newline='') as f:
        for r in csv.DictReader(f):
            wid,form,reading=r['固定ID'],r['词汇原形'],r['读音']; aliases=r['同词条异写候选'].split(' / ')
            if not wid or wid in seen or not form or not reading: raise ValueError('invalid sample row')
            seen.add(wid)
            for u in UNITS:
                rows=lookup(db,u,form,reading,aliases,strict_form)
                status='primary' if any(x['match']=='primary' for x in rows) else ('alias' if rows else 'missing')
                for g in 'ABC':
                    flag=r['样本'+g]
                    if flag not in ('0','1'): raise ValueError('invalid sample flag')
                    if flag=='1':
                        d=groups[u][g]; d['total']+=1; d[status]+=1; d['multiple']+=len(rows)>1
    return {'sample_sha256':digest(sample),'groups':groups,'method':('exact lemma' if strict_form else 'NFKC/kana normalized lemma')+' + normalized reading, fixed prior alias list; candidate coverage, POS/sense not verified'}

def main():
    p=argparse.ArgumentParser(description=__doc__); s=p.add_subparsers(dest='cmd',required=True)
    b=s.add_parser('build'); b.add_argument('luw'); b.add_argument('suw'); b.add_argument('output'); b.add_argument('--replace',action='store_true'); b.add_argument('--expect-v1-1',action='store_true')
    c=s.add_parser('coverage'); c.add_argument('database'); c.add_argument('sample'); c.add_argument('--normalize-form',action='store_true')
    q=s.add_parser('lookup'); q.add_argument('database'); q.add_argument('unit',choices=UNITS); q.add_argument('form'); q.add_argument('reading'); q.add_argument('--alias',action='append',default=[])
    e=s.add_parser('entry'); e.add_argument('database'); e.add_argument('master'); e.add_argument('ent_seq',type=int)
    a=p.parse_args()
    if a.cmd=='build': r=build(a.luw,a.suw,a.output,{'LUW':2434721,'SUW':185136} if a.expect_v1_1 else None,a.replace)
    else:
        with ro(a.database) as db:
            if a.cmd=='coverage': r=coverage(db,a.sample,not a.normalize_form)
            elif a.cmd=='lookup': r=lookup(db,a.unit,a.form,a.reading,a.alias)
            else:
                with ro(a.master) as master: r=dictionary_lookup(db,master,a.ent_seq)
    print(json.dumps(r,ensure_ascii=False,indent=2))

if __name__=='__main__': main()
