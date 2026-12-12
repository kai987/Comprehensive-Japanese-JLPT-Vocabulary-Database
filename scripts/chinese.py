"""V1.5: private Chinese translations and usage notes with conservative sense alignment."""
import argparse, json, os, sqlite3, tempfile
from collections import Counter, defaultdict
from contextlib import closing
from itertools import islice
from functools import lru_cache
from pathlib import Path
try:
    from .frequencies import digest, ro
    from .vocab import norm
    from .priority import tomoshi_pairs
    from .chinese_corrections import CorrectionSet, load as load_corrections
except ImportError:
    from frequencies import digest, ro
    from vocab import norm
    from priority import tomoshi_pairs
    from chinese_corrections import CorrectionSet, load as load_corrections

NOTE_TABLES=('zh_variant_note','word_relations_analysis','verb_pairs_note','cn_contrast')
DDL='''
CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE source_tables(name TEXT PRIMARY KEY,license TEXT NOT NULL,source_db TEXT NOT NULL,attribution TEXT NOT NULL);
CREATE TABLE entry_links(source_id TEXT PRIMARY KEY,ent_seq INTEGER,method TEXT NOT NULL);
CREATE TABLE translations(source_id TEXT NOT NULL REFERENCES entry_links,source_sense INTEGER NOT NULL,master_sense INTEGER,status TEXT NOT NULL,candidate_senses_json TEXT NOT NULL,glosses_json TEXT NOT NULL,source_json TEXT NOT NULL,review_status TEXT NOT NULL DEFAULT 'source_unreviewed',PRIMARY KEY(source_id,source_sense));
CREATE INDEX translation_master ON translations(source_id,master_sense);
CREATE TABLE correction_audit(source_id TEXT NOT NULL,source_sense INTEGER NOT NULL,status TEXT NOT NULL CHECK(status IN ('applied','stale_source','identity_unresolved','missing_source')),expected_hash TEXT NOT NULL,actual_hash TEXT,reason TEXT NOT NULL,method TEXT NOT NULL,review_status TEXT NOT NULL,PRIMARY KEY(source_id,source_sense));
CREATE TABLE notes(id INTEGER PRIMARY KEY,source_table TEXT NOT NULL REFERENCES source_tables,source_key TEXT NOT NULL,locale TEXT NOT NULL,source_json TEXT NOT NULL,review_status TEXT NOT NULL DEFAULT 'source_unreviewed',UNIQUE(source_table,source_key,locale));
CREATE TABLE note_links(note_id INTEGER NOT NULL REFERENCES notes,ordinal INTEGER NOT NULL,source_entry_id TEXT NOT NULL,ent_seq INTEGER,method TEXT NOT NULL,PRIMARY KEY(note_id,ordinal));
CREATE INDEX note_master ON note_links(ent_seq);
'''

_JSON_ENCODE=json.JSONEncoder(ensure_ascii=False,sort_keys=True).encode

def js(x): return _JSON_ENCODE(x)

@lru_cache(maxsize=4096)
def canonical_tags(values):
    return tuple(sorted(set(values)))
def canonical_pairs(pairs): return {(norm(f),norm(r)) for f,r in pairs}

def source_signature(s,previous_pos):
    pos=s.get('pos') or previous_pos
    glosses=tuple(sorted((g.get('gloss_type') or '',g['text']) for g in s.get('glosses',[]) if g.get('lang')=='eng'))
    return (glosses,canonical_tags(tuple(pos)),canonical_tags(tuple(s.get('field',[]))),canonical_tags(tuple(s.get('misc',[])))),pos

def signatures_from_rows(annotation_rows,gloss_rows,sense_rows,codes):
    annotations=defaultdict(lambda:defaultdict(list)); gloss=defaultdict(list)
    for no,tag,value in annotation_rows:
        annotations[no][tag].append(codes.get(value,value))
    for no,kind,text in gloss_rows:
        gloss[no].append((kind or '',text))
    result=defaultdict(list);pos=()
    for (no,) in sense_rows:
        a=annotations.get(no,{})
        if a.get('pos'):pos=canonical_tags(tuple(a['pos']))
        if g:=gloss.get(no):
            sig=(tuple(sorted(g)),pos,canonical_tags(tuple(a.get('field',()))),canonical_tags(tuple(a.get('misc',()))))
            result[sig].append((no,bool(a.get('stagk') or a.get('stagr'))))
    return result

def master_signatures(m,eid,codes):
    return signatures_from_rows(
        m.execute("SELECT ordinal,tag,value FROM annotations WHERE ent_seq=? AND scope='sense' AND tag IN ('pos','field','misc','stagk','stagr')",(eid,)),
        m.execute("SELECT sense_no,kind,text FROM glosses WHERE ent_seq=? AND lang='eng'",(eid,)),
        m.execute('SELECT sense_no FROM senses WHERE ent_seq=? ORDER BY sense_no',(eid,)),codes)

ALIGN_BATCH_ENTRIES=256

def grouped_rows(db,sql,ids):
    """SQL is internal; only integer entry IDs are bound as parameters."""
    groups=defaultdict(list)
    for row in db.execute(sql.format(','.join('?' for _ in ids)),ids):
        groups[row[0]].append(tuple(row[1:]))
    return groups

def master_batch(m,ids,codes):
    pairs=grouped_rows(m,'SELECT ent_seq,form,reading FROM search_pairs WHERE ent_seq IN ({})',ids)
    annotations=grouped_rows(m,"SELECT ent_seq,ordinal,tag,value FROM annotations WHERE ent_seq IN ({}) AND scope='sense' AND tag IN ('pos','field','misc','stagk','stagr')",ids)
    gloss=grouped_rows(m,"SELECT ent_seq,sense_no,kind,text FROM glosses WHERE ent_seq IN ({}) AND lang='eng'",ids)
    senses=grouped_rows(m,'SELECT ent_seq,sense_no FROM senses WHERE ent_seq IN ({}) ORDER BY ent_seq,sense_no',ids)
    return pairs,annotations,gloss,senses

def align(signature,master):
    if not signature[0]: return 'no_english',None,[]
    found=master.get(signature,[]); ids=[n for n,_ in found]
    if not found: return 'unmatched',None,ids
    if len(found)>1: return 'ambiguous',None,ids
    if found[0][1]: return 'restricted_review',None,ids
    return 'aligned_candidate',ids[0],ids

def identity(m,sid,data):
    eid=int(sid); pairs=m.execute('SELECT form,reading FROM search_pairs WHERE ent_seq=?',(eid,)).fetchall()
    return identity_from_pairs(eid,data,pairs)

def identity_from_pairs(eid,data,pairs):
    if not pairs: return None,'missing_entry'
    if canonical_pairs(pairs)&canonical_pairs(tomoshi_pairs(data)): return eid,'id_and_form'
    return None,'identity_conflict'

def import_translations(db,m,t,*,batch_entries=ALIGN_BATCH_ENTRIES,correction_rows=None):
    if type(batch_entries) is not int or not 1<=batch_entries<=256:raise ValueError('invalid alignment batch size')
    corrections=CorrectionSet(load_corrections() if correction_rows is None else correction_rows)
    codes={'&'+k+';':v for k,v in m.execute('SELECT code,description FROM entity_codes')}; links={}; counts=Counter(); statuses=Counter(); seen=0
    source=t.execute("SELECT e.id,e.data,z.data FROM entries e LEFT JOIN zh_defs z ON e.id=z.entry_id AND z.locale='zh-CN' ORDER BY e.id")
    while chunk:=list(islice(source,batch_entries)):
        ids=tuple(dict.fromkeys(int(sid) for sid,_,_ in chunk))
        pairs,annotations,gloss,sense_rows=master_batch(m,ids,codes)
        entry_rows=[]; translation_rows=[]
        for sid,raw,zraw in chunk:
            if zraw is None: raise ValueError(f'missing Chinese record: {sid}')
            data=json.loads(raw); z=json.loads(zraw); senses=data['senses']; translated=z['senses']; seen+=1
            if str(data.get('id'))!=sid or set(translated)!={str(i) for i in range(len(senses))}: raise ValueError(f'source sense identity mismatch: {sid}')
            candidate=int(sid)
            eid,method=identity_from_pairs(candidate,data,pairs.get(candidate,())); links[sid]=eid; counts[method]+=1
            entry_rows.append((sid,eid,method))
            target=signatures_from_rows(annotations.get(eid,()),gloss.get(eid,()),sense_rows.get(eid,()),codes) if eid is not None else {}
            pos=[]
            for i,s in enumerate(senses):
                sig,pos=source_signature(s,pos); tr=translated[str(i)]; glosses=tr.get('glosses',[])
                if not isinstance(glosses,list) or any(not isinstance(g,dict) or not isinstance(g.get('text'),str) for g in glosses): raise ValueError(f'unsupported gloss: {sid}/{i}')
                glosses,review_status=corrections.apply(data,i,tr,eid is not None and method=='id_and_form')
                status,no,cands=align(sig,target) if eid is not None else (method,None,[])
                if not any(g['text'].strip() for g in glosses): status,no='empty_translation',None
                statuses[status]+=1
                translation_rows.append((sid,i,no,status,js(cands) if cands else '[]',js(glosses),js(tr),review_status))
        db.executemany('INSERT INTO entry_links VALUES(?,?,?)',entry_rows)
        db.executemany('INSERT INTO translations(source_id,source_sense,master_sense,status,candidate_senses_json,glosses_json,source_json,review_status) VALUES(?,?,?,?,?,?,?,?)',translation_rows)
    if seen!=t.execute("SELECT count(*) FROM zh_defs WHERE locale='zh-CN'").fetchone()[0]: raise ValueError('Chinese source entry count mismatch')
    db.executemany('INSERT INTO correction_audit VALUES(?,?,?,?,?,?,?,?)',corrections.finish())
    return links,dict(counts),dict(statuses)

def import_notes(db,m,t,links):
    counts=Counter(); linked=Counter()
    for table in NOTE_TABLES:
        if table=='cn_contrast':
            for cn,summary,items,pitfall,tokens,locale in t.execute('SELECT cn,summary,items,pitfall,pitfall_tokens,locale FROM cn_contrast'):
                data={'summary':summary,'items':json.loads(items),'pitfall':pitfall,'pitfall_tokens':json.loads(tokens) if tokens else None}
                nid=db.execute('INSERT INTO notes(source_table,source_key,locale,source_json) VALUES(?,?,?,?)',(table,cn,locale,js(data))).lastrowid; counts[table]+=1
                for i,item in enumerate(data['items']):
                    sid=str(item.get('entry_id') or ''); eid=links.get(sid); method='unresolved'
                    if eid is not None and item.get('ja') and item.get('reading'):
                        hit=m.execute('SELECT 1 FROM search_pairs WHERE ent_seq=? AND form_key=? AND reading_key=?',(eid,norm(item['ja']),norm(item['reading']))).fetchone()
                        if hit: method='id_and_form'; linked[table]+=1
                        else: eid=None; method='identity_conflict'
                    else: eid=None
                    db.execute('INSERT INTO note_links VALUES(?,?,?,?,?)',(nid,i,sid,eid,method))
        else:
            for sid,locale,raw in t.execute(f'SELECT entry_id,locale,data FROM {table}'):
                data=json.loads(raw); eid=links.get(sid); method='id_and_form' if eid is not None else 'unresolved'
                nid=db.execute('INSERT INTO notes(source_table,source_key,locale,source_json) VALUES(?,?,?,?)',(table,sid,locale,js(data))).lastrowid; counts[table]+=1; linked[table]+=eid is not None
                db.execute('INSERT INTO note_links VALUES(?,?,?,?,?)',(nid,0,sid,eid,method))
    return dict(counts),dict(linked)

def sample_coverage(db,exams):
    has={r[0] for r in db.execute("SELECT DISTINCT l.ent_seq FROM translations t JOIN entry_links l USING(source_id) WHERE t.status='aligned_candidate'")}; notes={r[0] for r in db.execute('SELECT DISTINCT ent_seq FROM note_links WHERE ent_seq IS NOT NULL')}; result=Counter(total=0,unique_word=0,unique_with_translation=0,any_candidate_with_translation=0,unique_with_note=0)
    for (wid,) in exams.execute('SELECT word_id FROM words'):
        ids=[r[0] for r in exams.execute('SELECT ent_seq FROM candidates WHERE word_id=?',(wid,))]; result['total']+=1; result['unique_word']+=len(ids)==1; result['any_candidate_with_translation']+=bool(has.intersection(ids)); result['unique_with_translation']+=len(ids)==1 and ids[0] in has; result['unique_with_note']+=len(ids)==1 and ids[0] in notes
    return dict(result)

def build(master,tomoshi,exam_db,output,replace=False):
    master,tomoshi,exam_db,output=map(Path,(master,tomoshi,exam_db,output)); output.parent.mkdir(parents=True,exist_ok=True)
    if output.resolve() in {p.resolve() for p in (master,tomoshi,exam_db)}: raise ValueError('output equals input')
    if output.exists() and not replace: raise FileExistsError(output)
    fd,tmp=tempfile.mkstemp(dir=output.parent,suffix='.sqlite.tmp'); os.close(fd); db=None
    try:
        db=sqlite3.connect(tmp); db.execute('PRAGMA foreign_keys=ON'); db.execute('PRAGMA synchronous=OFF'); db.executescript(DDL)
        with closing(ro(master)) as m, closing(ro(tomoshi)) as t, closing(ro(exam_db)) as ex:
            mh=m.execute("SELECT value FROM metadata WHERE key='sha256'").fetchone()[0]
            if ex.execute("SELECT value FROM metadata WHERE key='master_source_sha256'").fetchone()[0]!=mh: raise ValueError('exam/master snapshot mismatch')
            for name in ('entries','zh_defs',*NOTE_TABLES):
                license=t.execute('SELECT license,source_db,attribution FROM table_licenses WHERE table_name=?',(name,)).fetchone()
                if not license: raise ValueError(f'missing table license: {name}')
                db.execute('INSERT INTO source_tables VALUES(?,?,?,?)',(name,*license))
            links,entries,statuses=import_translations(db,m,t); note_counts,note_links=import_notes(db,m,t,links)
            report={'entry_links':entries,'sense_statuses':statuses,'notes':note_counts,'linked_note_records_or_items':note_links,'sample':sample_coverage(db,ex),'master_source_sha256':mh,'tomoshi_db_sha256':digest(tomoshi),'exam_db_sha256':digest(exam_db)}
        db.executemany('INSERT INTO metadata VALUES(?,?)',[(k,report[k]) for k in ('master_source_sha256','tomoshi_db_sha256','exam_db_sha256')]+[('schema_version','1.5')]);
        if db.execute('PRAGMA foreign_key_check').fetchone() or db.execute('PRAGMA integrity_check').fetchone()[0]!='ok': raise ValueError('SQLite integrity failed')
        db.commit(); db.close(); db=None
        if output.exists() and not replace: raise FileExistsError(output)
        os.replace(tmp,output); return report
    finally:
        if db is not None: db.close()
        if os.path.exists(tmp): os.unlink(tmp)

def lookup_translations(db,eid):
    db.row_factory=sqlite3.Row
    translations=[dict(r) for r in db.execute("SELECT t.master_sense,t.glosses_json,t.review_status,t.source_id,t.source_sense FROM translations t JOIN entry_links l USING(source_id) WHERE l.ent_seq=? AND t.status='aligned_candidate' ORDER BY t.master_sense",(eid,))]
    for r in translations: r['glosses']=json.loads(r.pop('glosses_json'))
    return translations

def lookup(db,eid):
    translations=lookup_translations(db,eid)
    notes=[dict(r) for r in db.execute('SELECT DISTINCT n.id,n.source_table,n.source_key,n.locale,n.source_json,n.review_status FROM notes n JOIN note_links l ON n.id=l.note_id WHERE l.ent_seq=? ORDER BY n.source_table,n.id',(eid,))]
    for r in notes: r['data']=json.loads(r.pop('source_json'))
    return {'ent_seq':eid,'translations':translations,'notes':notes,'warning':'source-derived, not independently reviewed; example translations not aligned'}

def lookup_many(db,ids):
    """Public export only: group two sidecar queries by entry, preserving lookup order."""
    ids=tuple(ids)
    if not ids:return {}
    if len(ids)>512 or len(set(ids))!=len(ids) or any(type(i) is not int for i in ids):
        raise ValueError('invalid lookup batch IDs')
    placeholder=','.join('?' for _ in ids)
    result={}
    def add(sql,kind,raw_key,decoded_key):
        cur=db.execute(sql.format(placeholder),ids)
        keys=[x[0] for x in cur.description[1:]]
        for row in cur:
            eid=row[0]
            item=dict(zip(keys,row[1:]))
            item[decoded_key]=json.loads(item.pop(raw_key))
            result.setdefault(eid,{'translations':[],'notes':[]})[kind].append(item)
    add("SELECT l.ent_seq,t.master_sense,t.glosses_json,t.review_status,t.source_id,t.source_sense FROM translations t JOIN entry_links l USING(source_id) WHERE l.ent_seq IN ({}) AND t.status='aligned_candidate' ORDER BY l.ent_seq,t.master_sense,l.rowid,t.rowid",'translations','glosses_json','glosses')
    add("SELECT DISTINCT l.ent_seq,n.id,n.source_table,n.source_key,n.locale,n.source_json,n.review_status FROM notes n JOIN note_links l ON n.id=l.note_id WHERE l.ent_seq IN ({}) ORDER BY l.ent_seq,n.source_table,n.id",'notes','source_json','data')
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__); s=p.add_subparsers(dest='cmd',required=True); b=s.add_parser('build')
    for k in ('master','tomoshi','exam_db','output'): b.add_argument(k)
    b.add_argument('--replace',action='store_true'); q=s.add_parser('lookup'); q.add_argument('database'); q.add_argument('ent_seq',type=int); a=p.parse_args()
    if a.cmd=='build': r=build(a.master,a.tomoshi,a.exam_db,a.output,a.replace)
    else:
        with closing(ro(a.database)) as db: r=lookup(db,a.ent_seq)
    print(json.dumps(r,ensure_ascii=False,indent=2))

if __name__=='__main__': main()
