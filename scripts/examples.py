"""V1.1: build a version-bound example sidecar without mutating the master."""
import argparse, csv, gzip, json, os, sqlite3, tempfile
from collections import defaultdict
from pathlib import Path
from lxml import etree as ET
try:
    from .vocab import LANG, connect, digest, lookup, norm, entry_events, text_content
except ImportError:
    from vocab import LANG, connect, digest, lookup, norm, entry_events, text_content

SCHEMA = '''
PRAGMA foreign_keys=ON;
CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE examples(id INTEGER PRIMARY KEY,source_type TEXT NOT NULL,source_id TEXT NOT NULL,japanese TEXT NOT NULL,english TEXT NOT NULL,UNIQUE(source_type,source_id,japanese,english));
CREATE TABLE sense_examples(ent_seq INTEGER NOT NULL,source_sense INTEGER NOT NULL,ordinal INTEGER NOT NULL,master_sense INTEGER,example_id INTEGER REFERENCES examples NOT NULL,ex_text TEXT NOT NULL,alignment TEXT NOT NULL,candidates TEXT NOT NULL,restrictions TEXT NOT NULL,raw_xml TEXT NOT NULL,PRIMARY KEY(ent_seq,source_sense,ordinal));
CREATE INDEX example_entry ON sense_examples(ent_seq,master_sense);
'''

def key(gloss,pos,forms,readings):
    return (tuple(sorted(gloss)),tuple(sorted(pos)),tuple(sorted(forms)),tuple(sorted(readings)))

def master_signatures(db,eid):
    gloss=defaultdict(list); ann=defaultdict(lambda:defaultdict(list)); out=defaultdict(list)
    for i,kind,text in db.execute("SELECT sense_no,kind,text FROM glosses WHERE ent_seq=? AND lang='eng'",(eid,)):
        gloss[i].append((kind or '',text))
    for i,tag,value in db.execute("SELECT ordinal,tag,value FROM annotations WHERE ent_seq=? AND scope='sense' AND tag IN ('pos','stagk','stagr')",(eid,)):
        ann[i][tag].append(value)
    pos=[]
    for (i,) in db.execute('SELECT sense_no FROM senses WHERE ent_seq=? ORDER BY sense_no',(eid,)):
        a=ann[i]; pos=a['pos'] or pos
        if gloss[i]: out[key(gloss[i],pos,a['stagk'],a['stagr'])].append(i)
    return out

def source_signature(s,pos):
    pos=[text_content(x) for x in s.findall('pos')] or pos
    restrict={'forms':[x.text for x in s.findall('stagk')],'readings':[x.text for x in s.findall('stagr')]}
    gloss=[(x.get('g_type',''),text_content(x)) for x in s.findall('gloss') if x.get(LANG,'eng')=='eng']
    return key(gloss,pos,restrict['forms'],restrict['readings']),pos,restrict

def build(master,source,output,replace=False):
    output=Path(output); source=Path(source); master=Path(master)
    if output.resolve() in (master.resolve(),source.resolve()): raise ValueError('output aliases input')
    if output.exists() and not replace: raise FileExistsError(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=output.parent,suffix='.sqlite.tmp'); os.close(fd)
    db=None; m=None
    try:
        m=connect(master); meta=dict(m.execute('SELECT key,value FROM metadata')); remaining={r[0] for r in m.execute('SELECT ent_seq FROM entries')}
        db=sqlite3.connect(tmp); db.executescript(SCHEMA); db.execute('PRAGMA synchronous=OFF')
        count=0; raw=0; sense_rows=[]
        with gzip.open(source,'rb') as f:
            root=None
            for event,e in entry_events(f):
                if root is None:
                    root=e
                    if event!='start' or e.getparent() is not None or e.tag!='JMdict' or e.get('version')!=meta['xml_version'] or e.get('created')!=meta['created']: raise ValueError('snapshot/version mismatch')
                    db.executemany('INSERT INTO metadata VALUES(?,?)',[('schema_version','1.1'),('created',meta['created']),('master_source_sha256',meta['sha256']),('source_sha256',digest(source)),('alignment','English gloss + effective POS + restrictions; unique exact signature only')])
                if event!='end' or e.tag!='entry': continue
                eid=int(e.findtext('ent_seq'))
                if eid not in remaining: raise ValueError(f'unknown or duplicate ent_seq {eid}')
                remaining.remove(eid); count+=1
                if e.find('.//example') is not None:
                    signatures=master_signatures(m,eid); pos=[]
                    for i,s in enumerate(e.findall('sense'),1):
                        signature,pos,restrict=source_signature(s,pos); candidates=signatures.get(signature,[])
                        alignment='aligned' if len(candidates)==1 else ('ambiguous' if candidates else 'unresolved')
                        target=candidates[0] if len(candidates)==1 else None
                        for j,x in enumerate(s.findall('example'),1):
                            src=x.find('ex_srce'); typ=src.get('exsrc_type','') if src is not None else ''; sid=(src.text or '') if src is not None else ''
                            ja='\n'.join(''.join(y.itertext()) for y in x.findall('ex_sent') if y.get(LANG)=='jpn'); en='\n'.join(''.join(y.itertext()) for y in x.findall('ex_sent') if y.get(LANG)=='eng')
                            cur=db.execute('INSERT OR IGNORE INTO examples(source_type,source_id,japanese,english) VALUES(?,?,?,?)',(typ,sid,ja,en))
                            exid=cur.lastrowid if cur.rowcount==1 else db.execute('SELECT id FROM examples WHERE source_type=? AND source_id=? AND japanese=? AND english=?',(typ,sid,ja,en)).fetchone()[0]
                            sense_rows.append((eid,i,j,target,exid,x.findtext('ex_text') or '',alignment,json.dumps(candidates),json.dumps(restrict,ensure_ascii=False),ET.tostring(x,encoding='unicode',with_tail=False)));raw+=1
                            if len(sense_rows)>=4096:
                                db.executemany('INSERT INTO sense_examples VALUES(?,?,?,?,?,?,?,?,?,?)',sense_rows);sense_rows.clear()
                e.clear()
                while e.getprevious() is not None: del e.getparent()[0]
        if sense_rows:db.executemany('INSERT INTO sense_examples VALUES(?,?,?,?,?,?,?,?,?,?)',sense_rows)
        if remaining or not count or not raw: raise ValueError('incomplete snapshot or no examples')
        result={'entries_checked':count,'example_records':raw,'unique_examples':db.execute('SELECT count(*) FROM examples').fetchone()[0],'source_ids':db.execute("SELECT count(DISTINCT source_type||':'||source_id) FROM examples WHERE source_id<>''").fetchone()[0],'bilingual_records':db.execute("SELECT count(*) FROM sense_examples s JOIN examples e ON s.example_id=e.id WHERE e.japanese<>'' AND e.english<>''").fetchone()[0],'alignment':dict(db.execute('SELECT alignment,count(*) FROM sense_examples GROUP BY alignment')),'entries_with_examples':db.execute('SELECT count(DISTINCT ent_seq) FROM sense_examples').fetchone()[0]}
        if db.execute('PRAGMA foreign_key_check').fetchone() or db.execute('PRAGMA integrity_check').fetchone()[0]!='ok': raise ValueError('integrity failure')
        db.commit(); db.close(); db=None
        if output.exists() and not replace: raise FileExistsError(output)
        os.replace(tmp,output); return result
    finally:
        if db is not None: db.close()
        if m is not None: m.close()
        if os.path.exists(tmp): os.unlink(tmp)

def coverage(master,examples,sample):
    groups={g:{'total':0,'entry_match':0,'source_example':0,'aligned_example':0} for g in 'ABC'}
    with connect(master) as m, connect(examples) as x, open(sample,encoding='utf-8-sig',newline='') as f:
        if dict(m.execute('SELECT key,value FROM metadata'))['sha256']!=dict(x.execute('SELECT key,value FROM metadata'))['master_source_sha256']: raise ValueError('sidecar/master mismatch')
        for r in csv.DictReader(f):
            ids=lookup(m,r['lemma'],r['reading_hiragana']); src=False; aligned=False
            for eid in ids:
                for state,restr in x.execute("SELECT s.alignment,s.restrictions FROM sense_examples s JOIN examples e ON s.example_id=e.id WHERE ent_seq=? AND e.japanese<>'' AND e.english<>''",(eid,)):
                    restr=json.loads(restr)
                    if restr['readings'] and norm(r['reading_hiragana']) not in map(norm,restr['readings']): continue
                    if restr['forms'] and norm(r['lemma']) not in map(norm,restr['forms']): continue
                    src=True; aligned|=state=='aligned'
            for g in 'ABC':
                if r['sample_'+g]=='1':
                    a=groups[g]; a['total']+=1; a['entry_match']+=bool(ids); a['source_example']+=src; a['aligned_example']+=aligned
    return {'sample_sha256':digest(sample),'groups':groups,'method':'candidate entry + source sense form/reading restrictions; aligned only with unique exact master signature; no exam-sense verification'}

def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='cmd',required=True)
    b=sub.add_parser('build'); b.add_argument('master'); b.add_argument('source'); b.add_argument('output'); b.add_argument('--replace',action='store_true')
    c=sub.add_parser('coverage'); c.add_argument('master'); c.add_argument('examples'); c.add_argument('sample')
    a=p.parse_args(); print(json.dumps(build(a.master,a.source,a.output,a.replace) if a.cmd=='build' else coverage(a.master,a.examples,a.sample),ensure_ascii=False,indent=2))

if __name__=='__main__': main()
