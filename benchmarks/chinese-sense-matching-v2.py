"""Audit the exact production snapshot. No changes to published alignment or DB."""
import json,os,sqlite3,sys
from collections import Counter,defaultdict
from contextlib import closing
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import layer_cache as lc, chinese as ch
from chinese_sense_match_v2 import proposals
root=Path(os.environ['RUNNER_TEMP'])
keys={'master':'24da71592e693d172938738545fc26ada4276b8c59f6cf32c8c9c12c386863db',
      'chinese':'7b7c3eebace442d734682aaab67ede6a665cbf55439337cba552051368fd5ea8'}
def sealed(kind):
    folder=root/'catalog-layers'/kind/keys[kind]
    info=json.loads((folder/lc.MANIFEST).read_text());db=folder/lc.DB
    assert info['key']==keys[kind]==lc.fingerprint(info['identity'])
    assert info['database']==lc.file_info(db) and info['report_sha256']==lc.fingerprint(info['report'])
    lc.verify_database(db,info['identity'],info['report'],219427 if kind=='master' else None)
    return db,info
master,mi=sealed('master');side,ci=sealed('chinese')
tomoshi=root/'vocab'/'tomoshi.db'
assert ci['identity']['master']==mi['key'] and ci['identity']['source']==lc.file_info(tomoshi)['sha256']
out=root/'matching-v2';out.mkdir(exist_ok=True)
with closing(ch.ro(master)) as m,closing(ch.ro(side)) as z,closing(ch.ro(tomoshi)) as t:
    codes={'&'+k+';':v for k,v in m.execute('SELECT code,description FROM entity_codes')}
    levels=dict(z.execute('SELECT ent_seq,level FROM public_levels'))
    aligned={r[0] for r in z.execute("SELECT DISTINCT l.ent_seq FROM translations t JOIN entry_links l USING(source_id) WHERE t.status='aligned_candidate'")}
    ref_entries={r[0] for r in z.execute("SELECT DISTINCT l.ent_seq FROM translations t JOIN entry_links l USING(source_id) WHERE l.method='id_and_form' AND t.status IN ('unmatched','ambiguous','restricted_review')")}
    candidates=[];counts=Counter();level_counts=defaultdict(Counter);unmatched_fields=Counter();sample=None
    ids=[r[0] for r in z.execute("SELECT DISTINCT l.ent_seq FROM translations t JOIN entry_links l USING(source_id) WHERE l.method='id_and_form' AND t.status='unmatched' ORDER BY l.ent_seq")]
    for eid in ids:
        sid=str(eid);source=t.execute("SELECT data FROM entries WHERE id=?",(sid,)).fetchone()
        assert source is not None
        raw=json.loads(source[0]);assert str(raw['id'])==sid
        assert ch.identity(m,sid,raw)==(eid,'id_and_form')
        old={i:(status,no) for i,status,no in z.execute("SELECT source_sense,status,master_sense FROM translations WHERE source_id=?",(sid,))}
        source_senses=[];pos=[]
        for i,s in enumerate(raw['senses']):
            sig,pos=ch.source_signature(s,pos);source_senses.append((s,sig))
            if old[i][0]=='unmatched':
                unmatched_fields.update(k for k,v in s.items() if v)
                counts['unmatched_senses']+=1;level_counts[levels.get(eid,'unclassified')]['unmatched_senses']+=1
        target=ch.master_signatures(m,eid,codes)
        found=proposals(source_senses,target,old)
        for i,p in found.items():
            assert old[i]==('unmatched',None)
            texts=json.loads(z.execute('SELECT glosses_json FROM translations WHERE source_id=? AND source_sense=?',(sid,i)).fetchone()[0])
            if not any(g['text'].strip() for g in texts):continue
            row={'entry':eid,'level':levels.get(eid,''),'sourceSense':i,'sourceChinese':[g['text'] for g in texts if g['text'].strip()],**p}
            candidates.append(row);counts[p['tier']]+=1;level_counts[levels.get(eid,'unclassified')][p['tier']]+=1
            if eid==1400800:sample=row
    # Every previously aligned sense remains unchanged by definition; controls
    # exercise the ranking against known exact matches with one gloss withheld.
    control=Counter();examples=[]
    rows=z.execute("SELECT l.ent_seq,t.source_sense,t.master_sense FROM translations t JOIN entry_links l USING(source_id) WHERE t.status='aligned_candidate' ORDER BY l.ent_seq,t.source_sense")
    eligible=0
    for eid,i,no in rows:
        if eid%97!=0:continue
        raw=json.loads(t.execute('SELECT data FROM entries WHERE id=?',(str(eid),)).fetchone()[0]);ss=[];pos=[]
        for s in raw['senses']:
            sig,pos=ch.source_signature(s,pos);ss.append((s,sig))
        sig=ss[i][1]
        if len(set(sig[0]))<3:continue
        old={j:(status,target) for j,status,target in z.execute('SELECT source_sense,status,master_sense FROM translations WHERE source_id=?',(str(eid),))}
        if old.get(i)!=('aligned_candidate',no):continue
        # Remove one exact English gloss to simulate dictionary edits, not a
        # human-labelled validation of the truly unmatched cases.
        altered=(tuple(sorted(set(sig[0])))[1:],*sig[1:])
        ss[i]=(ss[i][0],altered);old[i]=('unmatched',None);eligible+=1
        got=proposals(ss,ch.master_signatures(m,eid,codes),old).get(i)
        if got:
            key='correct_candidate' if got['target']==no else 'wrong_candidate'
            control[key]+=1
            if key=='wrong_candidate':examples.append({'entry':eid,'sourceSense':i,'expected':no,'got':got})
        else:control['abstained']+=1
        if eligible>=400:break
    assert counts['unmatched_senses']==ci['report']['translation_statuses']['sense_statuses']['unmatched']
    assert sample is not None and sample['target']==1 and sample['tier']=='overlap_review'
    all_ids={r['entry'] for r in candidates};normalized_ids={r['entry'] for r in candidates if r['tier']=='normalized_equal'}
    report={'scope':'Exact verified production snapshots; candidate-only matching experiment; no database or public output modified',
     'source':mi['identity']['source'],'tomoshi':ci['identity']['source'],'entries':219427,'unmatched_entries':len(ids),
     'counts':dict(counts),'candidate_entries':len(all_ids),'normalized_entries':len(normalized_ids),
     'normalized_without_aligned':len(normalized_ids-aligned),'proposal_without_aligned':len(all_ids-aligned),
     'reference_entries':len(ref_entries),'already_aligned_entries':len(aligned),'level_counts':{k:dict(v) for k,v in sorted(level_counts.items())},
     'populated_source_fields':dict(unmatched_fields),'sample':sample,
     'synthetic_positive_control':{'eligible':eligible,**control,'wrong_examples':examples},
     'admission':'Normalized equality is only an eligibility screen; review all resulting candidates. Overlap proposals never automatically become aligned. Synthetic positive controls do not estimate real-world precision.'}
    (out/'summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    (out/'candidates.json').write_text(json.dumps(candidates,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(report,ensure_ascii=False,indent=2))
