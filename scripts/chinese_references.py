"""Entry-level Chinese references. Never assign an unresolved source sense to a master sense."""
import json
from collections import defaultdict

FILENAME='chinese-references.json'
STATUSES=('unmatched','ambiguous','restricted_review')

def collect(db,master=None,source=None):
    if (master is None)!=(source is None):raise ValueError('candidate matching requires both sources')
    groups=defaultdict(list)
    sql="""SELECT l.ent_seq,t.source_sense,t.status,t.glosses_json,t.review_status
           FROM translations t JOIN entry_links l USING(source_id)
           WHERE l.method='id_and_form' AND l.ent_seq IS NOT NULL
             AND l.source_id=CAST(l.ent_seq AS TEXT)
             AND t.master_sense IS NULL
             AND t.status IN ('unmatched','ambiguous','restricted_review')
           ORDER BY l.ent_seq,t.source_sense"""
    for eid,source_sense,status,raw,review_status in db.execute(sql):
        texts=[g['text'] for g in json.loads(raw) if g['text'].strip()]
        if texts:
            ref={'sourceSense':source_sense,'status':status,'glosses':texts}
            if review_status=='ai_revised_unreviewed':ref['reviewStatus']=review_status
            groups[eid].append(ref)
    if master is not None:
        # Validation and transport operate without the XML parser installed.
        if __package__:
            from . import chinese as ch
            from .chinese_sense_match import proposals
        else:
            import chinese as ch
            from chinese_sense_match import proposals
        codes={'&'+k+';':v for k,v in master.execute('SELECT code,description FROM entity_codes')}
        for eid,refs in groups.items():
            if not any(r['status']=='unmatched' for r in refs):continue
            sid=str(eid)
            raw=source.execute('SELECT data FROM entries WHERE id=?',(sid,)).fetchone()
            if raw is None:raise ValueError('missing candidate source')
            data=json.loads(raw[0])
            if str(data.get('id'))!=sid or ch.identity(master,sid,data)!=(eid,'id_and_form'):
                raise ValueError('candidate identity mismatch')
            previous={i:(status,no) for i,status,no in db.execute('SELECT source_sense,status,master_sense FROM translations WHERE source_id=?',(sid,))}
            senses=[];pos=[]
            for s in data['senses']:
                sig,pos=ch.source_signature(s,pos);senses.append((s,sig))
            found=proposals(senses,ch.master_signatures(master,eid,codes),previous)
            for ref in refs:
                p=found.get(ref['sourceSense'])
                if p is None:continue
                shared=sorted(set(p.get('sharedGlosses',p['sourceGlosses'])))
                if len(shared)<(2 if p['tier']=='overlap_review' else 1):continue
                ref['candidate']={'sense':p['target'],'method':p['tier'],'sharedGlosses':shared}
    return [{'id':eid,'references':refs} for eid,refs in groups.items()]

def validate(rows):
    if not isinstance(rows,list):raise ValueError('Chinese references must be an array')
    ids=set();previous=0
    for row in rows:
        if not isinstance(row,dict) or set(row)!={'id','references'}:raise ValueError('invalid Chinese reference entry fields')
        eid=row['id'];refs=row['references']
        if type(eid) is not int or eid<=previous or not isinstance(refs,list) or not refs:raise ValueError('invalid Chinese reference entry ID')
        previous=eid;ids.add(eid);last=-1;targets=set()
        for ref in refs:
            required={'sourceSense','status','glosses'}
            if not isinstance(ref,dict) or not required<=set(ref) or not set(ref)<=required|{'candidate','reviewStatus'}:raise ValueError('invalid Chinese reference fields')
            if 'reviewStatus' in ref and ref['reviewStatus']!='ai_revised_unreviewed':raise ValueError('invalid Chinese reference review status')
            sense=ref['sourceSense'];texts=ref['glosses']
            if type(sense) is not int or sense<=last or ref['status'] not in STATUSES:raise ValueError('invalid Chinese reference sense or status')
            if not isinstance(texts,list) or not texts or not all(isinstance(t,str) and t.strip() for t in texts):raise ValueError('invalid Chinese reference gloss')
            if 'candidate' in ref:
                c=ref['candidate']
                if ref['status']!='unmatched' or not isinstance(c,dict) or set(c)!={'sense','method','sharedGlosses'}:raise ValueError('invalid Chinese candidate fields')
                target,method,shared=c['sense'],c['method'],c['sharedGlosses']
                if type(target) is not int or target<=0 or target in targets or method not in ('normalized_equal','overlap_review'):raise ValueError('invalid Chinese candidate target')
                if not isinstance(shared,list) or not all(isinstance(t,str) and t.strip() for t in shared) or shared!=sorted(set(shared)) or len(shared)<(2 if method=='overlap_review' else 1):raise ValueError('invalid Chinese candidate evidence')
                targets.add(target)
            last=sense
    return ids
