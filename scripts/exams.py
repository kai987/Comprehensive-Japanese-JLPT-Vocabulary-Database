"""V1.3: private, versioned JLPT evidence and exam-event sidecar."""
import argparse, csv, json, os, re, sqlite3, tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from contextlib import closing
from pathlib import Path
from openpyxl import load_workbook
try:
    from .frequencies import digest, norm, ro
except ImportError:
    from frequencies import digest, norm, ro

DDL='''
CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE words(word_id TEXT PRIMARY KEY,lemma TEXT NOT NULL,reading TEXT NOT NULL,pos TEXT NOT NULL,suru TEXT NOT NULL,a INTEGER NOT NULL,b INTEGER NOT NULL,c INTEGER NOT NULL,source_json TEXT NOT NULL);
CREATE TABLE candidates(word_id TEXT NOT NULL REFERENCES words,ent_seq INTEGER NOT NULL,PRIMARY KEY(word_id,ent_seq));
CREATE TABLE sessions(session TEXT PRIMARY KEY,target INTEGER NOT NULL,direct_count INTEGER NOT NULL,missing_count INTEGER NOT NULL,option_count INTEGER NOT NULL,source_json TEXT NOT NULL);
CREATE TABLE events(id INTEGER PRIMARY KEY,word_id TEXT NOT NULL REFERENCES words,session TEXT NOT NULL REFERENCES sessions,question INTEGER NOT NULL,option_no INTEGER NOT NULL,role TEXT NOT NULL CHECK(role IN ('direct','correct','distractor')),layer TEXT NOT NULL,evidence TEXT NOT NULL,evidence_class TEXT NOT NULL,source_url TEXT NOT NULL,review_flag TEXT NOT NULL,source_json TEXT NOT NULL,UNIQUE(session,question,option_no));
CREATE INDEX events_word ON events(word_id,session,role);
CREATE TABLE event_reviews(event_id INTEGER PRIMARY KEY REFERENCES events,status TEXT NOT NULL CHECK(status IN ('verified','rejected','needs_review')),evidence_url TEXT NOT NULL,note TEXT NOT NULL,reviewed_at TEXT NOT NULL);
'''
COUNT_KEYS=('direct_A_count','direct_B_count','correct_option_count','distractor_count')

def rows(book,sheet):
    it=iter(book[sheet].values); header=next(it)
    if len(set(header))!=len(header) or any(x is None for x in header): raise ValueError(f'invalid header: {sheet}')
    for row in it:
        if any(v is not None for v in row): yield dict(zip(header,row))

def as_json(r): return json.dumps(r,ensure_ascii=False,sort_keys=True)

def evidence_class(text):
    if text in ('目录＋本次逐题核对','本次逐题核对'): return 'reported_checked'
    if text=='目录顺序推算；未逐题复核': return 'catalog_inferred'
    if text in ('原Excel已核对；本次未全部复核','继承原Excel；未全部复核'): return 'inherited_unverified'
    return 'unknown'

def build(master,sample,workbook,output,replace=False,expect_v1=False):
    master,sample,workbook,output=map(Path,(master,sample,workbook,output))
    if output.resolve() in {p.resolve() for p in (master,sample,workbook)}: raise ValueError('output equals input')
    if output.exists() and not replace: raise FileExistsError(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=output.parent,suffix='.sqlite.tmp'); os.close(fd); db=book=None
    try:
        db=sqlite3.connect(tmp); db.execute('PRAGMA foreign_keys=ON'); db.executescript(DDL)
        book=load_workbook(workbook,read_only=True,data_only=True)
        words={}; totals=Counter(A=0,B=0,C=0,matched=0,ambiguous=0); counts=defaultdict(Counter); exam_dates=defaultdict(set); per_session=defaultdict(Counter); statuses=defaultdict(Counter)
        with closing(ro(master)) as md, open(sample,encoding='utf-8-sig',newline='') as f:
            snapshot=md.execute("SELECT value FROM metadata WHERE key='sha256'").fetchone()[0]
            for r in csv.DictReader(f):
                wid=r['word_id']; identity=(r['lemma'],r['reading_hiragana'],r['primary_pos'],r['suru_compatible'])
                if not wid or wid in words or not all(identity): raise ValueError('invalid word identity')
                flags=[int(r['sample_'+g]) for g in 'ABC']
                if flags not in ([0,0,1],[0,1,1],[1,1,1]): raise ValueError('invalid group flags')
                words[wid]=r; db.execute('INSERT INTO words VALUES(?,?,?,?,?,?,?,?,?)',(wid,*identity,*flags,as_json(r)))
                ids=[x[0] for x in md.execute('SELECT DISTINCT ent_seq FROM search_pairs WHERE form_key=? AND reading_key=? ORDER BY ent_seq',(norm(identity[0]),norm(identity[1])))]; db.executemany('INSERT INTO candidates VALUES(?,?)',[(wid,x) for x in ids])
                totals.update(dict(zip('ABC',flags))); totals['matched']+=bool(ids); totals['ambiguous']+=len(ids)>1
        seen=set()
        for r in rows(book,'统一去重词库'):
            wid=r['固定词汇ID']; w=words[wid]
            if wid in seen or (r['词汇原形'],r['读音（平假名）'],r['主词性'],r['サ变兼类'])!=(w['lemma'],w['reading_hiragana'],w['primary_pos'],w['suru_compatible']): raise ValueError('workbook/sample identity mismatch')
            if [r[g+'纳入'] for g in 'ABC']!=[int(w['sample_'+g]) for g in 'ABC']: raise ValueError('workbook/sample flags mismatch')
            seen.add(wid)
        if seen!=set(words): raise ValueError('workbook/sample word set mismatch')
        sessions={}
        for r in rows(book,'32回收集进度'):
            date=r['考试年月']; target=int(r['目标题数']); direct=int(r['直接记录数']); missing=int(r['未取得考点数']); options=int(r['选项位置数'])
            if not re.fullmatch(r'\d{4}-(07|12)',date) or date in sessions or target<1 or min(direct,missing,options)<0 or target!=direct+missing: raise ValueError('invalid session')
            sessions[date]=r; db.execute('INSERT INTO sessions VALUES(?,?,?,?,?,?)',(date,target,direct,missing,options,as_json(r)))
        for sheet,direct in [('直接考点明细',True),('词汇选项明细',False)]:
            for r in rows(book,sheet):
                wid=r['固定词汇ID']; w=words[wid]; date=r['考试年月']; q=int(r['题号（参考）'] if direct else r['题号']); opt=0 if direct else int(r['选项序号']); layer=r['来源层'] if direct else 'C'
                if (r['词汇原形'],r['读音'],r['主词性'],r['サ变兼类'])!=(w['lemma'],w['reading_hiragana'],w['primary_pos'],w['suru_compatible']): raise ValueError('event identity mismatch')
                if not 1<=q<=int(sessions[date]['目标题数']) or (direct and layer not in ('A','B')) or (not direct and not 1<=opt<=4): raise ValueError('invalid event position')
                role='direct' if direct else {'正确':'correct','干扰':'distractor'}[r['答案身份']]; evidence=r['证据状态']; cls=evidence_class(evidence); url=r['来源URL'] or ''; flag=r.get('待复核标记') or ''
                db.execute('INSERT INTO events(word_id,session,question,option_no,role,layer,evidence,evidence_class,source_url,review_flag,source_json) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(wid,date,q,opt,role,layer,evidence,cls,url,flag,as_json(r)))
                statuses[role][cls]+=1; per_session[date][role]+=1
                if direct: counts[wid]['direct_B_count']+=1; counts[wid]['direct_A_count']+=layer=='A'; exam_dates[wid].add(date); per_session[date]['A']+=layer=='A'
                else: counts[wid]['correct_option_count' if role=='correct' else 'distractor_count']+=1
        for wid,w in words.items():
            if any(counts[wid][k]!=int(w[k]) for k in COUNT_KEYS) or len(exam_dates[wid])!=int(w['exam_count']): raise ValueError(f'word event counts mismatch: {wid}')
            c=counts[wid]; expected=[bool(c['direct_A_count']),bool(c['direct_B_count']),bool(sum(c.values()))]
            if expected!=[bool(int(w['sample_'+g])) for g in 'ABC']: raise ValueError('sample flags/event mismatch')
        for date,r in sessions.items():
            c=per_session[date]
            if (c['direct'],c['A'],c['correct']+c['distractor'])!=(r['直接记录数'],r['目录考点数'],r['选项位置数']): raise ValueError(f'session counts mismatch: {date}')
            missing=set(range(1,int(r['目标题数'])+1))-{x[0] for x in db.execute("SELECT question FROM events WHERE session=? AND role='direct'",(date,))}
            if missing!={int(x) for x in (r['未取得题号'] or '').split(',') if x}: raise ValueError(f'missing question positions mismatch: {date}')
        report={'groups':dict(totals),'sessions':len(sessions),'target':sum(r['目标题数'] for r in sessions.values()),'direct':sum(c['direct'] for c in per_session.values()),'options':sum(c['correct']+c['distractor'] for c in per_session.values()),'missing':sum(r['未取得考点数'] for r in sessions.values()),'evidence_by_role':dict(statuses),'independently_verified':0,'sample_sha256':digest(sample),'workbook_sha256':digest(workbook),'master_source_sha256':snapshot}
        if expect_v1 and (totals['A'],totals['B'],totals['C'],totals['matched'],totals['ambiguous'],report['sessions'],report['direct'],report['options'],report['missing'])!=(514,524,579,578,14,32,589,84,211): raise ValueError('fixed v1 baseline mismatch')
        db.executemany('INSERT INTO metadata VALUES(?,?)',[(k,str(report[k])) for k in ('sample_sha256','workbook_sha256','master_source_sha256')]+[('schema_version','1.3')]);
        if db.execute('PRAGMA foreign_key_check').fetchone() or db.execute('PRAGMA integrity_check').fetchone()[0]!='ok': raise ValueError('SQLite integrity failed')
        db.commit(); db.close(); db=None
        if output.exists() and not replace: raise FileExistsError(output)
        os.replace(tmp,output); return report
    finally:
        if book is not None: book.close()
        if db is not None: db.close()
        if os.path.exists(tmp): os.unlink(tmp)

def lookup(db,wid):
    db.row_factory=sqlite3.Row; word=db.execute('SELECT * FROM words WHERE word_id=?',(wid,)).fetchone()
    if word is None: return None
    return {'word':dict(word),'candidates':[r[0] for r in db.execute('SELECT ent_seq FROM candidates WHERE word_id=? ORDER BY ent_seq',(wid,))],'events':[dict(r) for r in db.execute('SELECT e.*,r.status AS review_status,r.evidence_url AS review_evidence,r.note AS review_note,r.reviewed_at FROM events e LEFT JOIN event_reviews r ON r.event_id=e.id WHERE e.word_id=? ORDER BY e.session,e.question,e.option_no',(wid,))]}

def review(database,event_id,word_id,status,evidence_url,note):
    if status not in ('verified','rejected','needs_review') or not evidence_url.startswith(('https://','http://')) or not note.strip(): raise ValueError('review requires status, evidence URL and note')
    db=sqlite3.connect(Path(database).resolve().as_uri()+'?mode=rw',uri=True)
    try:
        db.execute('PRAGMA foreign_keys=ON'); db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT word_id FROM events WHERE id=?',(event_id,)).fetchone()!=(word_id,): raise ValueError('event identity mismatch')
        now=datetime.now(timezone.utc).isoformat()
        db.execute('INSERT INTO event_reviews VALUES(?,?,?,?,?) ON CONFLICT(event_id) DO UPDATE SET status=excluded.status,evidence_url=excluded.evidence_url,note=excluded.note,reviewed_at=excluded.reviewed_at',(event_id,status,evidence_url,note,now)); db.commit()
        return {'event_id':event_id,'word_id':word_id,'status':status,'reviewed_at':now,'method':'manual assertion supplied by reviewer, not automated verification'}
    finally: db.close()

def main():
    p=argparse.ArgumentParser(description=__doc__); s=p.add_subparsers(dest='cmd',required=True)
    b=s.add_parser('build'); b.add_argument('master'); b.add_argument('sample'); b.add_argument('workbook'); b.add_argument('output'); b.add_argument('--replace',action='store_true'); b.add_argument('--expect-v1',action='store_true')
    q=s.add_parser('lookup'); q.add_argument('database'); q.add_argument('word_id')
    r=s.add_parser('review'); r.add_argument('database'); r.add_argument('event_id',type=int); r.add_argument('word_id'); r.add_argument('status',choices=('verified','rejected','needs_review')); r.add_argument('evidence_url'); r.add_argument('note')
    a=p.parse_args()
    if a.cmd=='build': result=build(a.master,a.sample,a.workbook,a.output,a.replace,a.expect_v1)
    elif a.cmd=='review': result=review(a.database,a.event_id,a.word_id,a.status,a.evidence_url,a.note)
    else:
        with closing(ro(a.database)) as db: result=lookup(db,a.word_id)
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__': main()
