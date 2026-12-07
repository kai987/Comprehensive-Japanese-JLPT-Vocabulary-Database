"""V1.7: fail-closed snapshot comparison and non-destructive exam review migration."""
import argparse,csv,json,sqlite3,shutil,tempfile,os
from contextlib import closing
from pathlib import Path
try:
    from .frequencies import ro,norm,digest
except ImportError:
    from frequencies import ro,norm,digest

def integrity(db):
    if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or db.execute('PRAGMA foreign_key_check').fetchone():
        raise ValueError('SQLite integrity failed')

def metadata(db): return dict(db.execute('SELECT key,value FROM metadata'))

def compare(old,new,sample=None):
    with closing(ro(old)) as a, closing(ro(new)) as b:
        integrity(a); integrity(b); ma,mb=metadata(a),metadata(b)
        a.execute('ATTACH DATABASE ? AS candidate',(Path(new).resolve().as_uri()+'?mode=ro',))
        counts={
            'old':a.execute('SELECT count(*) FROM main.entries').fetchone()[0],
            'new':a.execute('SELECT count(*) FROM candidate.entries').fetchone()[0],
            'added':a.execute('SELECT count(*) FROM candidate.entries n LEFT JOIN main.entries o USING(ent_seq) WHERE o.ent_seq IS NULL').fetchone()[0],
            'removed':a.execute('SELECT count(*) FROM main.entries o LEFT JOIN candidate.entries n USING(ent_seq) WHERE n.ent_seq IS NULL').fetchone()[0],
            'changed':a.execute('SELECT count(*) FROM main.entries o JOIN candidate.entries n USING(ent_seq) WHERE o.raw_xml!=n.raw_xml').fetchone()[0]}
        counts['unchanged']=counts['old']-counts['removed']-counts['changed']
        reasons=[]
        if not counts['old'] or counts['new']<0.95*counts['old']: reasons.append('entry count below 95% of baseline')
        if mb['created']<ma['created']: reasons.append('snapshot date regressed')
        if ma.get('xml_version')!=mb.get('xml_version'): reasons.append('dictionary XML version changed; inspect importer')
        report={'old':ma,'new':mb,'counts':counts,'sample':None,'reasons':reasons,'safe_to_consider':False,'policy':'no replacement; changed/removed ent_seq require review; rebuild dependent sidecars'}
        if sample:
            stats={k:{'total':0,'before':0,'after':0,'lost':0,'gained':0,'newly_ambiguous':0} for k in 'ABC'}; seen=set(); lost=[]; ambiguous=[]
            with open(sample,encoding='utf-8-sig',newline='') as f:
                for row in csv.DictReader(f):
                    wid,word,reading=row['word_id'],row['lemma'],row['reading_hiragana']
                    if not wid or wid in seen or not word or not reading: raise ValueError('invalid sample row')
                    seen.add(wid)
                    def ids(db): return {r[0] for r in db.execute('SELECT DISTINCT ent_seq FROM search_pairs WHERE form_key=? AND reading_key=?',(norm(word),norm(reading)))}
                    x,y=ids(a),ids(b); gone=bool(x and not y); more=len(x)<=1 and len(y)>1
                    if gone: lost.append(wid)
                    if more: ambiguous.append(wid)
                    for k in 'ABC':
                        flag=row['sample_'+k]
                        if flag not in ('0','1'): raise ValueError('invalid sample membership')
                        if flag=='1':
                            v=stats[k]; v['total']+=1;v['before']+=bool(x);v['after']+=bool(y);v['lost']+=gone;v['gained']+=bool(y and not x);v['newly_ambiguous']+=more
            if not seen: raise ValueError('sample empty')
            if lost: reasons.append('previously matched sample words lost')
            report['sample']={'sha256':digest(sample),'rows':len(seen),'groups':stats,'lost_word_ids':lost,'newly_ambiguous_word_ids':ambiguous}
        report['safe_to_consider']=not reasons
        return report

EVENT="""SELECT e.id,e.session,e.question,e.option_no,e.role,w.lemma,w.reading,w.pos,w.suru,e.evidence,e.evidence_class,e.source_url,e.review_flag FROM events e JOIN words w ON e.word_id=w.word_id"""

def migrate_reviews(old,new,output):
    """Create a fresh copy only if every prior review has exactly one unchanged event and no conflicts."""
    old,new,output=map(Path,(old,new,output))
    if output.exists(): raise FileExistsError(output)
    if not output.parent.exists(): output.parent.mkdir(parents=True)
    fd,tmp=tempfile.mkstemp(dir=output.parent,suffix='.sqlite.tmp');os.close(fd)
    report={'migrated':0,'already_present':0,'conflicts':[],'output_created':False}
    try:
        with closing(ro(old)) as a,closing(ro(new)) as src,closing(sqlite3.connect(tmp)) as b:
            integrity(a);integrity(src);src.backup(b);b.execute('PRAGMA foreign_keys=ON')
            targets={}
            for r in b.execute(EVENT):targets.setdefault(r[1:],[]).append(r[0])
            old_events={r[0]:r[1:] for r in a.execute(EVENT)}
            for r in a.execute('SELECT event_id,status,evidence_url,note,reviewed_at FROM event_reviews ORDER BY event_id'):
                key=old_events.get(r[0]);ids=targets.get(key,[])
                if len(ids)!=1:
                    report['conflicts'].append({'old_event_id':r[0],'reason':'missing_or_ambiguous_unchanged_event','candidate_ids':ids});continue
                existing=b.execute('SELECT status,evidence_url,note,reviewed_at FROM event_reviews WHERE event_id=?',(ids[0],)).fetchone()
                if existing:
                    if tuple(existing)==r[1:]:report['already_present']+=1
                    else:report['conflicts'].append({'old_event_id':r[0],'new_event_id':ids[0],'reason':'different_existing_review'})
                else:b.execute('INSERT INTO event_reviews VALUES(?,?,?,?,?)',(ids[0],*r[1:]));report['migrated']+=1
            if report['conflicts']:
                report['migrated']=0;b.rollback();return report
            integrity(b);b.commit()
        if output.exists():raise FileExistsError(output)
        os.replace(tmp,output);report['output_created']=True;return report
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def main():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='command',required=True)
    c=s.add_parser('compare');c.add_argument('old');c.add_argument('new');c.add_argument('--sample')
    m=s.add_parser('migrate-reviews');m.add_argument('old');m.add_argument('new');m.add_argument('output')
    a=p.parse_args();report=compare(a.old,a.new,a.sample) if a.command=='compare' else migrate_reviews(a.old,a.new,a.output)
    print(json.dumps(report,ensure_ascii=False,indent=2));raise SystemExit(0 if report.get('safe_to_consider',report.get('output_created',False)) else 2)
if __name__=='__main__': main()
