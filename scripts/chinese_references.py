"""Entry-level Chinese references. Never assign an unresolved source sense to a master sense."""
import json
from collections import defaultdict

FILENAME='chinese-references.json'
STATUSES=('unmatched','ambiguous','restricted_review')

def collect(db):
    groups=defaultdict(list)
    sql="""SELECT l.ent_seq,t.source_sense,t.status,t.glosses_json
           FROM translations t JOIN entry_links l USING(source_id)
           WHERE l.method='id_and_form' AND l.ent_seq IS NOT NULL
             AND l.source_id=CAST(l.ent_seq AS TEXT)
             AND t.master_sense IS NULL
             AND t.status IN ('unmatched','ambiguous','restricted_review')
           ORDER BY l.ent_seq,t.source_sense"""
    for eid,source_sense,status,raw in db.execute(sql):
        texts=[g['text'] for g in json.loads(raw) if g['text'].strip()]
        if texts:
            groups[eid].append({'sourceSense':source_sense,'status':status,'glosses':texts})
    return [{'id':eid,'references':refs} for eid,refs in groups.items()]

def validate(rows):
    if not isinstance(rows,list):raise ValueError('Chinese references must be an array')
    ids=set();previous=0
    for row in rows:
        if not isinstance(row,dict) or set(row)!={'id','references'}:raise ValueError('invalid Chinese reference entry fields')
        eid=row['id'];refs=row['references']
        if type(eid) is not int or eid<=previous or not isinstance(refs,list) or not refs:raise ValueError('invalid Chinese reference entry ID')
        previous=eid;ids.add(eid);last=-1
        for ref in refs:
            if not isinstance(ref,dict) or set(ref)!={'sourceSense','status','glosses'}:raise ValueError('invalid Chinese reference fields')
            sense=ref['sourceSense'];texts=ref['glosses']
            if type(sense) is not int or sense<=last or ref['status'] not in STATUSES:raise ValueError('invalid Chinese reference sense or status')
            if not isinstance(texts,list) or not texts or not all(isinstance(t,str) and t.strip() for t in texts):raise ValueError('invalid Chinese reference gloss')
            last=sense
    return ids
