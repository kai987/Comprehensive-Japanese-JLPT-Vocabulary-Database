"""Chinese references with explicit, review-only sense placement evidence."""
import json,re
from collections import defaultdict
try:
    from .chinese_sense_match import METHODS, normalize_gloss, normalize_notes
    from .chinese_gloss_variants import valid_gloss_pairs
except ImportError:
    from chinese_sense_match import METHODS, normalize_gloss, normalize_notes
    from chinese_gloss_variants import valid_gloss_pairs

FILENAME='chinese-references.json'
STATUSES=('unmatched','ambiguous','restricted_review')
DIALECT=re.compile(r'^&(bra|hob|ksb|ktb|kyb|kyu|nab|osb|rkb|thb|tsb|tsug);$')

def matching_contexts(master,eid):
    result=defaultdict(lambda:{'notes':[],'dial':[],'restrictions':[]})
    for no,tag,value in master.execute("SELECT ordinal,tag,value FROM annotations WHERE ent_seq=? AND scope='sense' AND tag IN ('s_inf','dial','stagk','stagr') ORDER BY ordinal,rowid",(eid,)):
        if tag in ('stagk','stagr'):result[no]['restrictions'].append({'type':tag,'value':value})
        else:result[no]['notes' if tag=='s_inf' else 'dial'].append(value)
    return dict(result)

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
            found=proposals(senses,ch.master_signatures(master,eid,codes),previous,
                contexts=matching_contexts(master,eid),source_entry=data,
                master_pairs=master.execute('SELECT form,reading FROM search_pairs WHERE ent_seq=?',(eid,)).fetchall())
            for ref in refs:
                p=found.get(ref['sourceSense'])
                if p is None:continue
                shared=sorted(set(p.get('sharedGlosses',p['sourceGlosses'])))
                if len(shared)<(2 if p['tier']=='overlap_review' else 0 if p['tier']=='spelling_review' else 1):continue
                ref['candidate']={'sense':p['target'],'method':p['tier'],'sharedGlosses':shared}
                for key in ('restrictions','sourcePairs','sharedNotes','glossPairs'):
                    if key in p:ref['candidate'][key]=p[key]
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
                if not isinstance(c,dict) or not {'sense','method','sharedGlosses'}<=set(c):raise ValueError('invalid Chinese candidate fields')
                target,method,shared=c['sense'],c['method'],c['sharedGlosses']
                if type(target) is not int or target<=0 or target in targets or not isinstance(method,str) or method not in METHODS:raise ValueError('invalid Chinese candidate target')
                extra={'restrictions','sourcePairs'} if method=='restricted_exact' else {'sharedNotes'} if method=='notes_equal' else {'glossPairs'} if method=='spelling_review' else set()
                valid_status=('restricted_review','unmatched') if method=='restricted_exact' else ('ambiguous',) if method=='notes_equal' else ('unmatched',)
                if set(c)!={'sense','method','sharedGlosses'}|extra or ref['status'] not in valid_status:raise ValueError('invalid Chinese candidate fields')
                minimum=2 if method=='overlap_review' else 0 if method=='spelling_review' else 1
                if not normalized_strings(shared,minimum):raise ValueError('invalid Chinese candidate evidence')
                if method=='notes_equal' and not normalized_strings(c['sharedNotes']):raise ValueError('invalid Chinese candidate notes')
                if method=='restricted_exact' and not valid_scope(c):raise ValueError('invalid Chinese candidate restrictions')
                if method=='spelling_review' and not valid_spelling_evidence(c):raise ValueError('invalid Chinese candidate spelling evidence')
                targets.add(target)
            last=sense
    return ids

def normalized_strings(values,minimum=1):
    return (isinstance(values,list) and len(values)>=minimum and
            all(isinstance(t,str) and t and t==normalize_gloss(t) for t in values) and
            values==sorted(set(values)))

def valid_spelling_evidence(candidate):
    pairs=candidate.get('glossPairs')
    return (valid_gloss_pairs(pairs) and candidate['sharedGlosses']==
            sorted({p['source'] for p in pairs if p['source']==p['target']}))

def valid_scope(candidate):
    restrictions,pairs=candidate.get('restrictions'),candidate.get('sourcePairs')
    if not isinstance(restrictions,list) or not restrictions or not isinstance(pairs,list) or not pairs:return False
    if any(not isinstance(r,dict) or set(r)!={'type','value'} or r['type'] not in ('stagk','stagr') or not isinstance(r['value'],str) or not r['value'].strip() for r in restrictions):return False
    if len({(r['type'],r['value']) for r in restrictions})!=len(restrictions):return False
    if any(not isinstance(p,dict) or set(p)!={'form','reading'} or any(not isinstance(p[k],str) or not p[k].strip() for k in ('form','reading')) for p in pairs):return False
    actual=[(p['form'],p['reading']) for p in pairs]
    if actual!=sorted(set(actual)):return False
    forms={r['value'] for r in restrictions if r['type']=='stagk'}
    readings={r['value'] for r in restrictions if r['type']=='stagr'}
    return (all((not forms or f in forms) and (not readings or r in readings) for f,r in actual) and
            forms<={f for f,_ in actual} and readings<={r for _,r in actual})

def candidate_fits_entry(candidate,sense,entry):
    """Validate published scope against the actual target, independent of UI."""
    english={normalize_gloss(g.get('text','')) for g in sense.get('glosses',[]) if g.get('lang')=='eng' and g.get('text','').strip()}
    if not english or not set(candidate['sharedGlosses'])<=english:return False
    if candidate['method'] in ('normalized_equal','metadata_review','restricted_exact','notes_equal') and set(candidate['sharedGlosses'])!=english:return False
    if any(DIALECT.fullmatch(note) for note in sense.get('notes',[])):return False
    if candidate['method']=='restricted_exact':
        if not valid_scope(candidate) or candidate['restrictions']!=sense.get('restrictions',[]):return False
        known={(p['form'],p['reading']) for p in entry.get('pairs',[])}
        return all((p['form'],p['reading']) in known for p in candidate['sourcePairs'])
    if sense.get('restrictions'):return False
    if candidate['method']=='spelling_review':
        if not valid_spelling_evidence(candidate):return False
        if any(g.get('kind') is not None and not isinstance(g['kind'],str)
               for g in sense.get('glosses',[]) if g.get('lang')=='eng'):return False
        target_pairs=[(g.get('kind') or '',normalize_gloss(g.get('text',''))) for g in sense.get('glosses',[])
                      if g.get('lang')=='eng']
        return (len(target_pairs)==len(set(target_pairs))==len(candidate['glossPairs']) and
                {(p['kind'],p['target']) for p in candidate['glossPairs']}==set(target_pairs))
    if candidate['method']=='notes_equal':
        # All entity-coded annotations are separate from the usage-note proof.
        notes=[s for s in sense.get('notes',[]) if not (s.startswith('&') and s.endswith(';'))]
        return normalize_notes(notes)==tuple(candidate['sharedNotes'])
    return True
