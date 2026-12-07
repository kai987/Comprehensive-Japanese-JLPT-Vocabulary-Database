"""V1.4: local level provenance and evidence-weighted learning priorities."""
import argparse, csv, io, json, math, os, sqlite3, tempfile, zipfile
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
try:
    from .frequencies import digest, norm, ro, lookup as freq_lookup
except ImportError:
    from frequencies import digest, norm, ro, lookup as freq_lookup

DDL='''
CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE sources(source TEXT PRIMARY KEY,sha256 TEXT NOT NULL,license TEXT NOT NULL,description TEXT NOT NULL);
CREATE TABLE level_records(source TEXT NOT NULL REFERENCES sources,source_id TEXT NOT NULL,level TEXT NOT NULL,form TEXT,reading TEXT,pos TEXT,method TEXT NOT NULL,resolved_ent_seq INTEGER,source_json TEXT NOT NULL,PRIMARY KEY(source,source_id));
CREATE TABLE level_candidates(source TEXT NOT NULL,source_id TEXT NOT NULL,ent_seq INTEGER NOT NULL,PRIMARY KEY(source,source_id,ent_seq),FOREIGN KEY(source,source_id) REFERENCES level_records);
CREATE INDEX level_resolved ON level_records(resolved_ent_seq);
CREATE TABLE priorities(kind TEXT NOT NULL,subject_id TEXT NOT NULL,ent_seq INTEGER,tier TEXT NOT NULL,score REAL NOT NULL,features_json TEXT NOT NULL,PRIMARY KEY(kind,subject_id));
CREATE INDEX priorities_order ON priorities(kind,tier,score DESC,subject_id);
'''
WEIGHTS={'reported_checked':0.8,'catalog_inferred':0.4,'inherited_unverified':0.25,'unknown':0.0}
LEVELS={'N1':1.0,'N2':0.7,'N3':0.45,'N4':0.25,'N5':0.1,'6.上級後半':1.0,'5.上級前半':0.85,'4.中級後半':0.6,'3.中級前半':0.4,'2.初級後半':0.2,'1.初級前半':0.1}

def js(v): return json.dumps(v,ensure_ascii=False,sort_keys=True)

def candidates(master,form,reading):
    return [r[0] for r in master.execute('SELECT DISTINCT ent_seq FROM search_pairs WHERE form_key=? AND reading_key=? ORDER BY ent_seq',(norm(form),norm(reading)))]

def tomoshi_pairs(data):
    forms=[x['text'] for x in data.get('kanji',[])]; result=set()
    for k in data.get('kana',[]):
        reading=k['text']; restrictions=k.get('restricted_to') or forms
        result.add((reading,reading))
        if 'word containing no kanji' not in k.get('info',[]): result.update((f,reading) for f in restrictions if f in forms)
    return result

def add_record(db,source,sid,level,form,reading,pos,method,ids,resolved,raw):
    if not sid or level not in LEVELS or (resolved is not None and resolved not in ids): raise ValueError('invalid level record')
    db.execute('INSERT INTO level_records VALUES(?,?,?,?,?,?,?,?,?)',(source,sid,level,form,reading,pos,method,resolved,js(raw)))
    db.executemany('INSERT INTO level_candidates VALUES(?,?,?)',[(source,sid,i) for i in sorted(set(ids))])

def import_levels(db,master,tomoshi,jev,shikken):
    with closing(ro(tomoshi)) as t:
        license=t.execute("SELECT license,attribution FROM table_licenses WHERE table_name='vocab_jlpt'").fetchone()
        if not license: raise ValueError('missing Tomoshi table license')
        db.execute('INSERT INTO sources VALUES(?,?,?,?)',('Tomoshi',digest(tomoshi),license[0],license[1]))
        for sid,level,source,raw in t.execute('SELECT v.entry_id,v.level,v.source,e.data FROM vocab_jlpt v LEFT JOIN entries e ON e.id=v.entry_id ORDER BY v.entry_id'):
            if not raw: raise ValueError('Tomoshi level has no source entry')
            data=json.loads(raw); eid=int(sid); pairs=tomoshi_pairs(data)
            if str(data.get('id'))!=sid or level not in LEVELS or not pairs: raise ValueError('invalid Tomoshi identity or level')
            ids=sorted({i for f,k in pairs for i in candidates(master,f,k)})
            resolved=eid if eid in ids else None
            method='id_and_form' if resolved else ('id_conflict' if ids else 'unmatched')
            db.execute('INSERT INTO level_records VALUES(?,?,?,?,?,?,?,?,?)',('Tomoshi',sid,level,None,None,None,method,resolved,js({'source':source,'pairs':sorted(pairs)})))
            db.executemany('INSERT INTO level_candidates VALUES(?,?,?)',[('Tomoshi',sid,i) for i in ids])
    db.execute('INSERT INTO sources VALUES(?,?,?,?)',('JEV',digest(jev),'research/education only; redistribution discouraged','日本語教育語彙表 Ver1.1; goi.zip/readme.txt'))
    with zipfile.ZipFile(jev) as z, z.open('goi1.1.csv') as f:
        for r in csv.DictReader(io.TextIOWrapper(f,encoding='cp932',newline='')):
            form,reading,level=r['標準的な表記'],r['読み'],r['語彙の難易度']; ids=candidates(master,form,reading)
            add_record(db,'JEV',r['No'],level,form,reading,r['品詞1'],'unique_candidate' if len(ids)==1 else ('ambiguous' if ids else 'unmatched'),ids,ids[0] if len(ids)==1 else None,r)
    db.execute('INSERT INTO sources VALUES(?,?,?,?)',('Shikken',digest(shikken),'CC BY-SA 4.0','Shikken JLPT N1 word list; JMdict attribution; source CSV header'))
    with open(shikken,encoding='utf-8-sig',newline='') as f:
        for r in csv.DictReader(x for x in f if x.strip() and not x.startswith('#')):
            form,reading=r['word'],r['reading']; ids=candidates(master,form,reading)
            add_record(db,'Shikken',r['rank'],'N1',form,reading,None,'unique_candidate' if len(ids)==1 else ('ambiguous' if ids else 'unmatched'),ids,ids[0] if len(ids)==1 else None,{'rank':r['rank'],'word':form,'reading':reading})

def month_index(s):
    y,m=map(int,s.split('-'))
    if not 1<=m<=12 or y<1: raise ValueError('invalid reference month')
    return y*12+m

def event_weight(e):
    if e['review']=='rejected': return 0.0
    if e['review']=='verified': return 1.0
    value=WEIGHTS.get(e['evidence_class'],0.0)
    return min(value,0.25) if e['review']=='needs_review' or e['review_flag']=='需原题确认' else value

def calculate(events,tags,freq,reference):
    active=[e for e in events if e['session']<=reference and e['review']!='rejected']; direct=[e for e in active if e['role']=='direct']; pos={(e['session'],e['question']) for e in direct}
    options=[e for e in active if e['role']!='direct' and (e['session'],e['question']) not in pos]
    verified_direct=sum(e['review']=='verified' for e in direct); verified_option=sum(e['review']=='verified' for e in active if e['role']!='direct')
    dw=sum(event_weight(e) for e in direct); ow=sum(event_weight(e)*(1 if e['role']=='correct' else 0.5) for e in options)
    recent=max((event_weight(e)*math.exp(-(month_index(reference)-month_index(e['session']))/36) for e in direct),default=0.0)
    level=max((LEVELS.get(x['level'],0) for x in tags),default=0.0)
    pmw=freq['pmw']; fp=math.log1p(pmw)/math.log1p(100) if pmw is not None else 0.0
    components={'direct':40*min(1,dw/3),'recency':20*recent,'options':15*min(1,ow/3),'frequency':15*min(1,fp),'level':10*level}
    if verified_direct>=2: tier='S'
    elif verified_direct: tier='A'
    elif verified_option: tier='B'
    elif active: tier='P'
    elif level>=0.85 and pmw is not None and pmw>=1: tier='C'
    else: tier='D'
    return tier,round(sum(components.values()),6),{'components':components,'direct_records':len(direct),'weighted_direct':dw,'option_records':len(options),'verified_direct':verified_direct,'verified_option':verified_option,'level_tags':tags,'frequency_proxy':freq,'reference':reference,'provisional':tier=='P'}

def freq_proxy(freq,pairs):
    for unit in ('LUW','SUW'):
        records={x['id']:x for f,r in pairs for x in freq_lookup(freq,unit,f,r,strict_form=True)}
        if records: return {'unit':unit,'pmw':max(x['pmw'] for x in records.values()),'candidate_count':len(records),'method':'max candidate pmw; surface proxy, not sense frequency'}
    return {'unit':None,'pmw':None,'candidate_count':0,'method':'missing, not zero corpus frequency'}

def collect(exams):
    by_word=defaultdict(list); by_entry=defaultdict(list); word_info={}
    for wid,lemma,reading in exams.execute('SELECT word_id,lemma,reading FROM words'):
        ids=[r[0] for r in exams.execute('SELECT ent_seq FROM candidates WHERE word_id=?',(wid,))]; word_info[wid]=(lemma,reading,ids)
    for row in exams.execute('SELECT e.word_id,e.session,e.question,e.role,e.evidence_class,e.review_flag,r.status FROM events e LEFT JOIN event_reviews r ON e.id=r.event_id'):
        wid,*v=row; event=dict(zip(('session','question','role','evidence_class','review_flag','review'),v)); by_word[wid].append(event)
        ids=word_info[wid][2]
        if len(ids)==1: by_entry[ids[0]].append(event)
    return word_info,by_word,by_entry

def build(master,exam_db,frequency_db,tomoshi,jev,shikken,output,replace=False,reference='2026-07',cutoff='2024-12'):
    paths=list(map(Path,(master,exam_db,frequency_db,tomoshi,jev,shikken))); output=Path(output)
    if output.resolve() in {p.resolve() for p in paths}: raise ValueError('output equals input')
    if output.exists() and not replace: raise FileExistsError(output)
    if month_index(cutoff)>=month_index(reference): raise ValueError('cutoff must precede reference')
    output.parent.mkdir(parents=True,exist_ok=True); fd,tmp=tempfile.mkstemp(dir=output.parent,suffix='.sqlite.tmp'); os.close(fd); db=None
    try:
        db=sqlite3.connect(tmp); db.execute('PRAGMA foreign_keys=ON'); db.executescript(DDL)
        with closing(ro(master)) as m, closing(ro(exam_db)) as ex, closing(ro(frequency_db)) as freq:
            mh=m.execute("SELECT value FROM metadata WHERE key='sha256'").fetchone()[0]; eh=ex.execute("SELECT value FROM metadata WHERE key='master_source_sha256'").fetchone()[0]
            if mh!=eh: raise ValueError('exam/master snapshot mismatch')
            import_levels(db,m,tomoshi,jev,shikken)
            tags=defaultdict(list)
            for source,sid,level,eid,method in db.execute('SELECT source,source_id,level,resolved_ent_seq,method FROM level_records WHERE resolved_ent_seq IS NOT NULL ORDER BY source,source_id'):
                tags[eid].append({'source':source,'source_id':sid,'level':level,'method':method})
            words,events,entry_events=collect(ex); held=[]
            for eid in sorted(set(tags)|set(entry_events)):
                pairs=m.execute('SELECT DISTINCT form,reading FROM search_pairs WHERE ent_seq=?',(eid,)).fetchall(); proxy=freq_proxy(freq,pairs)
                tier,score,features=calculate(entry_events[eid],tags[eid],proxy,reference)
                db.execute('INSERT INTO priorities VALUES(?,?,?,?,?,?)',('dictionary',str(eid),eid,tier,score,js(features)))
                train=[e for e in entry_events[eid] if e['session']<=cutoff]
                if tags[eid] or train:
                    _,s,_=calculate(train,tags[eid],proxy,cutoff); held.append((eid,s,proxy['pmw'] or 0.0))
            for wid,(form,reading,ids) in words.items():
                eid=ids[0] if len(ids)==1 else None; proxy=freq_proxy(freq,[(form,reading)])
                tier,score,features=calculate(events[wid],tags[eid] if eid is not None else [],proxy,reference); features['candidate_ent_seqs']=ids
                db.execute('INSERT INTO priorities VALUES(?,?,?,?,?,?)',('exam',wid,eid,tier,score,js(features)))
            actual=[eid for eid,ev in entry_events.items() for e in ev if cutoff<e['session']<=reference and e['role']=='direct' and e['review']!='rejected']; truth=set(actual); eligible={eid for eid,_,_ in held}; target=truth&eligible
            metrics={}
            for key,index in [('weighted',1),('frequency_only',2)]:
                ranking=[r[0] for r in sorted(held,key=lambda r:(-r[index],r[0]))]; metrics[key]={str(k):len(target&set(ranking[:k])) for k in (100,500,1000,3000)}
            report={'source_rows':dict(db.execute('SELECT source,count(*) FROM level_records GROUP BY source')),'mapping_status':[dict(zip(('source','method','count'),r)) for r in db.execute('SELECT source,method,count(*) FROM level_records GROUP BY source,method ORDER BY source,method')],'priorities':dict(db.execute('SELECT kind,count(*) FROM priorities GROUP BY kind')),'tiers':[dict(zip(('kind','tier','count'),r)) for r in db.execute('SELECT kind,tier,count(*) FROM priorities GROUP BY kind,tier ORDER BY kind,tier')],'holdout':{'cutoff':cutoff,'reference':reference,'candidate_pool':len(held),'unique_target':len(truth),'eligible_target':len(target),'resolved_direct_positions':len(actual),'hits_at_k':metrics,'limitation':'retrospective diagnostic; contemporary level/frequency snapshots and provisional exam evidence; not prediction'},'master_source_sha256':mh,'exam_db_sha256':digest(exam_db),'frequency_db_sha256':digest(frequency_db),'reference':reference}
        db.executemany('INSERT INTO metadata VALUES(?,?)',[(k,str(report[k])) for k in ('master_source_sha256','exam_db_sha256','frequency_db_sha256','reference')]+[('schema_version','1.4')]);
        if db.execute('PRAGMA foreign_key_check').fetchone() or db.execute('PRAGMA integrity_check').fetchone()[0]!='ok': raise ValueError('SQLite integrity failed')
        db.commit(); db.close(); db=None
        if output.exists() and not replace: raise FileExistsError(output)
        os.replace(tmp,output); return report
    finally:
        if db is not None: db.close()
        if os.path.exists(tmp): os.unlink(tmp)

def main():
    p=argparse.ArgumentParser(description=__doc__); s=p.add_subparsers(dest='cmd',required=True); b=s.add_parser('build')
    for x in ('master','exam_db','frequency_db','tomoshi','jev','shikken','output'): b.add_argument(x)
    b.add_argument('--replace',action='store_true'); b.add_argument('--reference',default='2026-07'); b.add_argument('--cutoff',default='2024-12')
    q=s.add_parser('lookup'); q.add_argument('database'); q.add_argument('kind',choices=('exam','dictionary')); q.add_argument('subject_id')
    a=p.parse_args()
    if a.cmd=='build': r=build(a.master,a.exam_db,a.frequency_db,a.tomoshi,a.jev,a.shikken,a.output,a.replace,a.reference,a.cutoff)
    else:
        with closing(ro(a.database)) as db:
            db.row_factory=sqlite3.Row; row=db.execute('SELECT * FROM priorities WHERE kind=? AND subject_id=?',(a.kind,a.subject_id)).fetchone(); r=dict(row) if row else None
            if r: r['features']=json.loads(r.pop('features_json'))
    print(json.dumps(r,ensure_ascii=False,indent=2))

if __name__=='__main__': main()
