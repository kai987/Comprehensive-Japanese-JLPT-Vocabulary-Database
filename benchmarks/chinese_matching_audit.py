"""Independent, complete verification of Chinese reference candidates.

No production matching, signature, identity, or normalization code is imported.
The frozen legacy policy remains available to reverse only proved candidate
changes in comparison copies; source translations and database rows are never
changed by this verifier.
"""
import copy
import hashlib
import json
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from contextlib import closing
from fractions import Fraction
from pathlib import Path

try:
    from .chinese_correction_audit import encode, require
except ImportError:
    from chinese_correction_audit import encode, require

LEGACY='legacy-v1'
V2='candidates-v2'
V3='candidates-v3'
CURRENT=V3
REFERENCE_STATUSES={'unmatched','ambiguous','restricted_review'}
KNOWN_SOURCE_FIELDS={'pos','glosses','field','misc','notes'}
OPTIONAL_POS=frozenset(("nouns which may take the genitive case particle 'no'", "adverb taking the 'to' particle"))
OPTIONAL_MISC=frozenset(('word usually written using kana alone','onomatopoeic or mimetic word'))
NOUN='noun (common) (futsuumeishi)'
ADVERB='adverb (fukushi)'
MARGIN=Fraction(1,5)
V3_OPTIONAL_MISC=OPTIONAL_MISC|frozenset(('abbreviation','idiomatic expression','yojijukugo','proverb'))
EXPRESSION='expressions (phrases, clauses, etc.)'
SURU='noun or participle which takes the aux. verb suru'


def normalized_text(text):
    return re.sub(r'\s+',' ',unicodedata.normalize('NFC',text)).strip()


def notes_tuple(value):
    if value is None:return ()
    if isinstance(value,str):value=[value]
    if not isinstance(value,list) or any(not isinstance(t,str) for t in value):return None
    return tuple(sorted({normalized_text(t) for t in value if normalized_text(t)}))


def normalized_signature(signature,*,legacy=False):
    pairs={(kind,normalized_text(text)) for kind,text in signature[0]}
    if not legacy:pairs={p for p in pairs if p[1]}
    return (tuple(sorted(pairs)),*signature[1:])


def source_allowed(raw):
    return not any(value for key,value in raw.items() if key not in KNOWN_SOURCE_FIELDS)


def compatible_metadata(left,right):
    if left[2]!=right[2]:return False
    lp,rp=set(left[1]),set(right[1]);lm,rm=set(left[3]),set(right[3])
    if not (lp^rp)<=OPTIONAL_POS or not (lm^rm)<=OPTIONAL_MISC:return False
    if not lp-OPTIONAL_POS or lp-OPTIONAL_POS!=rp-OPTIONAL_POS:return False
    for optional,core in (("nouns which may take the genitive case particle 'no'",NOUN),
                          ("adverb taking the 'to' particle",ADVERB)):
        if optional in lp^rp and not (core in lp and core in rp):return False
    return True


def compatible_metadata_v3(left,right):
    if left[2]!=right[2]:return False
    lp,rp=set(left[1]),set(right[1]);delta=lp^rp
    if not lp or not rp or not delta<=OPTIONAL_POS|{EXPRESSION,SURU}:return False
    if not (set(left[3])^set(right[3]))<=V3_OPTIONAL_MISC:return False
    for optional,core in (("nouns which may take the genitive case particle 'no'",NOUN),
                          ("adverb taking the 'to' particle",ADVERB)):
        if optional in delta and not (core in lp and core in rp):return False
    omitted=set(OPTIONAL_POS)
    if EXPRESSION in delta:omitted.add(EXPRESSION)
    if SURU in delta:
        if NOUN not in lp or NOUN not in rp:return False
        omitted.add(SURU)
    return bool(lp-omitted) and lp-omitted==rp-omitted


def original_pairs(entry):
    forms={item['text'] for item in entry.get('kanji',[])};result=set()
    for item in entry.get('kana',[]):
        reading=item['text'];result.add((reading,reading))
        if 'word containing no kanji' not in item.get('info',[]):
            result.update((form,reading) for form in (item.get('restricted_to') or forms) if form in forms)
    return result


def identity_key(text):
    return unicodedata.normalize('NFKC',text.strip()).translate({code:code-96 for code in range(ord('ァ'),ord('ヶ')+1)})


def restricted_evidence(entry,target,pairs):
    restrictions=target['restrictions']
    forms={row['text'] for row in entry.get('kanji',[])}
    readings={row['text'] for row in entry.get('kana',[])}
    if not restrictions:return None
    if any(row['value'] not in (forms if row['type']=='stagk' else readings) for row in restrictions):return None
    stagk={r['value'] for r in restrictions if r['type']=='stagk'}
    stagr={r['value'] for r in restrictions if r['type']=='stagr'}
    supported=sorted((f,r) for f,r in original_pairs(entry)&set(pairs)
                     if (not stagk or f in stagk) and (not stagr or r in stagr))
    if not supported:return None
    if any(not any(value==(f if kind=='stagk' else r) for f,r in supported)
           for kind,value in ((x['type'],x['value']) for x in restrictions)):return None
    return {'restrictions':copy.deepcopy(restrictions),
            'sourcePairs':[{'form':f,'reading':r} for f,r in supported]}


def legacy_candidates(sources,targets,previous):
    """Independent transcription of the frozen v1 policy, including its limits."""
    source_sigs=[normalized_signature(s['signature'],legacy=True) for s in sources]
    target_sigs=[normalized_signature(t['signature'],legacy=True) for t in targets]
    reserved={no for status,no in previous.values() if status=='aligned_candidate' and no is not None}
    proposals={}
    for i,source in enumerate(sources):
        sig=source_sigs[i]
        if previous.get(i,('',None))[0]!='unmatched' or not source_allowed(source['raw']):continue
        if not sig[0] or not sig[1] or source_sigs.count(sig)>1:continue
        equal=[j for j,t in enumerate(target_sigs) if t==sig]
        if equal:
            if len(equal)==1:
                target=targets[equal[0]]
                if not target['restrictions'] and target['number'] not in reserved:
                    proposals[i]={'sense':target['number'],'method':'normalized_equal',
                                  'sharedGlosses':sorted({text for _,text in sig[0]})}
            continue
        left=set(sig[0]);scores=[]
        for j,right_sig in enumerate(target_sigs):
            if right_sig[1:]!=sig[1:] or not right_sig[0]:continue
            right=set(right_sig[0]);shared=left&right
            if len(shared)<2 or 2*len(shared)<len(left) or 2*len(shared)<len(right):continue
            scores.append((Fraction(len(shared),len(left|right)),targets[j]['number'],j,shared))
        scores.sort(key=lambda row:(-row[0],row[1]))
        if not scores:continue
        score,number,j,shared=scores[0]
        if targets[j]['restrictions'] or number in reserved or (len(scores)>1 and score-scores[1][0]<MARGIN):continue
        proposals[i]={'sense':number,'method':'overlap_review','sharedGlosses':sorted({text for _,text in shared})}
    counts=Counter(p['sense'] for p in proposals.values())
    return {i:p for i,p in proposals.items() if counts[p['sense']]==1 and len(p['sharedGlosses'])>=(2 if p['method']=='overlap_review' else 1)}


def unique_winner(scores):
    if not scores:return None
    ranked=sorted(scores,key=lambda row:(-row[0],row[1]))
    if len(ranked)>1 and ranked[0][0]-ranked[1][0]<MARGIN:return None
    return ranked[0][1]


def v2_candidates(entry,sources,targets,previous,pairs):
    """Frozen published v2 policy; new policies must not alter this function."""
    source_sigs=[normalized_signature(s['signature']) for s in sources]
    target_sigs=[normalized_signature(t['signature']) for t in targets]
    source_sets=[set(sig[0]) for sig in source_sigs];target_sets=[set(sig[0]) for sig in target_sigs]
    source_notes=[notes_tuple(s['raw'].get('notes')) for s in sources]
    target_notes=[notes_tuple(t['notes']) for t in targets]
    source_texts=[{text for _,text in values} for values in source_sets]
    target_texts=[{text for _,text in values} for values in target_sets]
    reserved={number for status,number in previous.values() if status=='aligned_candidate' and number is not None}
    forward=defaultdict(list);reverse=defaultdict(list)
    for i,left in enumerate(source_sets):
        for j,right in enumerate(target_sets):
            shared=left&right
            if not shared or not source_sigs[i][1] or not target_sigs[j][1]:continue
            same_metadata=source_sigs[i][1:]==target_sigs[j][1:]
            if not same_metadata and not (left==right and compatible_metadata(source_sigs[i],target_sigs[j])):continue
            score=Fraction(len(shared),len(left|right))
            forward[i].append((score,j));reverse[j].append((score,i))
    chosen_source={i:unique_winner(scores) for i,scores in forward.items()}
    chosen_target={j:unique_winner(scores) for j,scores in reverse.items()}
    result={}
    # Explanatory notes disambiguate identical full signatures independently of
    # Jaccard margins. Every competing source and target remains in the group.
    for i,source in enumerate(sources):
        if previous.get(i,('',None))[0]!='ambiguous' or not source_allowed(source['raw']):continue
        sig=source_sigs[i]
        if not sig[0] or not sig[1]:continue
        same_sources=[n for n,s in enumerate(source_sigs) if s==sig]
        same_targets=[n for n,s in enumerate(target_sigs) if s==sig]
        if len(same_targets)<2 or any(not source_notes[n] for n in same_sources) or any(not target_notes[n] for n in same_targets):continue
        if any(targets[n]['restrictions'] or targets[n]['dialect'] for n in same_targets):continue
        equal=[n for n in same_targets if target_notes[n]==source_notes[i]]
        if len(equal)!=1:continue
        j=equal[0]
        # A compatible POS/misc variant with identical English is still a
        # negative competitor, even when it cannot choose a unique output.
        competing_sources=[n for score,n in reverse[j] if score==1]
        competing_targets=[n for score,n in forward[i] if score==1]
        if any(not source_notes[n] for n in competing_sources) or any(not target_notes[n] for n in competing_targets):continue
        if any(targets[n]['restrictions'] or targets[n]['dialect'] for n in competing_targets):continue
        if sum(source_notes[n]==target_notes[j] for n in competing_sources)!=1:continue
        if sum(target_notes[n]==source_notes[i] for n in competing_targets)!=1 or targets[j]['number'] in reserved:continue
        result[i]={'sense':targets[j]['number'],'method':'notes_equal',
                   'sharedGlosses':sorted(source_texts[i]),'sharedNotes':list(source_notes[i])}
    for i,j in chosen_source.items():
        if j is None or chosen_target.get(j)!=i:continue
        source=sources[i];target=targets[j];status=previous.get(i,('',None))[0]
        if status not in ('unmatched','restricted_review') or not source_allowed(source['raw']):continue
        if target['number'] in reserved or target['dialect'] or source_notes[i] is None or source_notes[i]!=target_notes[j]:continue
        # Scope left behind by a split/merge may belong to another sense. Text
        # comparison deliberately ignores gloss_type only for this rejection.
        if any((source_texts[i]-target_texts[j])&texts for n,texts in enumerate(target_texts) if n!=j):continue
        if any((target_texts[j]-source_texts[i])&texts for n,texts in enumerate(source_texts) if n!=i):continue
        left,right=source_sets[i],target_sets[j];shared=left&right
        same_metadata=source_sigs[i][1:]==target_sigs[j][1:];extra={}
        if left==right and same_metadata:
            if target['restrictions']:
                extra=restricted_evidence(entry,target,pairs)
                if extra is None:continue
                method='restricted_exact'
            else:method='normalized_equal'
        elif left==right and compatible_metadata(source_sigs[i],target_sigs[j]) and not target['restrictions']:
            method='metadata_review'
        elif same_metadata and not target['restrictions'] and 2*len(shared)>=len(left) and 2*len(shared)>=len(right):
            if left<=right:
                if len(left)==1 and (sum(bool(s) for s in source_sets)!=1 or sum(bool(s) for s in target_sets)!=1):continue
                method='gloss_subset_review'
            elif len({text for _,text in shared})>=2:method='overlap_review'
            else:continue
        else:continue
        if method!='restricted_exact' and status!='unmatched':continue
        result[i]={'sense':target['number'],'method':method,'sharedGlosses':sorted({text for _,text in shared}),**extra}
    counts=Counter(p['sense'] for p in result.values())
    return {i:p for i,p in result.items() if counts[p['sense']]==1}


def spelling_token_character(char):
    category=unicodedata.category(char)
    return category[0] in ('L','M','N') or category=='Pd' or char in "_'’"


def spelling_hyphen(text):
    return {'computer human interface':'computer-human interface',
            'room-service':'room service'}.get(text,text)


def spelling_ice_cream(text):
    pieces=[];end=0
    for match in re.finditer('icecream',text):
        start,stop=match.span()
        blocked=(start>0 and spelling_token_character(text[start-1])) or (stop<len(text) and spelling_token_character(text[stop]))
        pieces.extend((text[end:start],text[start:stop] if blocked else 'ice cream'));end=stop
    pieces.append(text[end:])
    return ''.join(pieces)


def spelling_date(text):
    # Parse nesting first: one unmatched parenthesis invalidates the entire
    # date rewrite, even when the selected substring appears well formed.
    levels=[];level=0
    for char in text:
        levels.append(level)
        if char=='(':level+=1
        elif char==')':level-=1
        if level<0:return text
    if level:return text
    pattern=r'(c\.|circa|approx\.)( ([0-9]+ (CE|BCE)|[0-9]+(st|nd|rd|th) century( (CE|BCE))?))'
    pieces=[];end=0
    for match in re.finditer(pattern,text):
        start,stop=match.span()
        blocked=levels[start]==0 or (start>0 and (spelling_token_character(text[start-1]) or text[start-1]=='.')) or (stop<len(text) and spelling_token_character(text[stop]))
        pieces.extend((text[end:start],text[start:stop] if blocked else 'ca.'+match.group(2)));end=stop
    pieces.append(text[end:])
    return ''.join(pieces)


SPELLING_TRANSFORMS=(('hyphen_phrase',spelling_hyphen),('ice_cream',spelling_ice_cream),
                     ('approximate_date',spelling_date))


def spelling_variant(text):
    """Independent closed spelling canonicalization, for competition only."""
    for _,transform in SPELLING_TRANSFORMS:text=transform(text)
    return text


def spelling_evidence(source_pairs,target_pairs):
    """Prove a complete bijection without discarding original multiplicity."""
    indexed=[]
    for pairs in (source_pairs,target_pairs):
        if not isinstance(pairs,(list,tuple)) or not pairs:return None
        mapping={}
        for pair in pairs:
            if not isinstance(pair,(list,tuple)) or len(pair)!=2 or any(not isinstance(x,str) for x in pair):return None
            kind,text=pair
            # Reject strings that the browser and Python would normalize
            # differently. No evidentiary text is rewritten by this check.
            if not text or re.sub(r'[\s\ufeff]+',' ',unicodedata.normalize('NFC',text)).strip()!=text:return None
            canonical=(kind,spelling_variant(text))
            if canonical in mapping:return None
            mapping[canonical]=(kind,text)
        indexed.append(mapping)
    source,target=indexed
    if source.keys()!=target.keys():return None
    rows=[];changed=False
    for canonical,(kind,left) in source.items():
        right=target[canonical][1]
        if left==right:rule='exact'
        else:
            choices=[rule for rule,transform in SPELLING_TRANSFORMS if transform(left)==transform(right)]
            if len(choices)!=1:return None
            rule=choices[0];changed=True
        rows.append({'kind':kind,'source':left,'target':right,'rule':rule})
    if not changed:return None
    return sorted(rows,key=lambda row:(row['kind'],row['source'],row['target'],row['rule']))


def current_candidates(entry,sources,targets,previous,pairs):
    """Independent v3 graph; preservation of v2 is asserted, never repaired."""
    source_sigs=[normalized_signature(s['signature']) for s in sources]
    target_sigs=[normalized_signature(t['signature']) for t in targets]
    source_sets=[set(sig[0]) for sig in source_sigs];target_sets=[set(sig[0]) for sig in target_sigs]
    source_variants=[{(kind,spelling_variant(text)) for kind,text in values} for values in source_sets]
    target_variants=[{(kind,spelling_variant(text)) for kind,text in values} for values in target_sets]
    source_notes=[notes_tuple(s['raw'].get('notes')) for s in sources]
    target_notes=[notes_tuple(t['notes']) for t in targets]
    source_texts=[{text for _,text in values} for values in source_sets]
    target_texts=[{text for _,text in values} for values in target_sets]
    reserved={number for status,number in previous.values() if status=='aligned_candidate' and number is not None}
    forward=defaultdict(list);reverse=defaultdict(list)
    for i,left in enumerate(source_sets):
        for j,right in enumerate(target_sets):
            if not left or not right or not source_sigs[i][1] or not target_sigs[j][1]:continue
            same_metadata=source_sigs[i][1:]==target_sigs[j][1:]
            if not same_metadata and not (left==right and compatible_metadata_v3(source_sigs[i],target_sigs[j])):continue
            score=Fraction(len(left&right),len(left|right))
            if same_metadata:
                a,b=source_variants[i],target_variants[j]
                score=max(score,Fraction(len(a&b),len(a|b)))
            if score:
                forward[i].append((score,j));reverse[j].append((score,i))
    chosen_source={i:unique_winner(scores) for i,scores in forward.items()}
    chosen_target={j:unique_winner(scores) for j,scores in reverse.items()}
    result={}
    for i,source in enumerate(sources):
        if previous.get(i,('',None))[0]!='ambiguous' or not source_allowed(source['raw']):continue
        sig=source_sigs[i]
        if not sig[0] or not sig[1]:continue
        same_sources=[n for n,s in enumerate(source_sigs) if s==sig]
        same_targets=[n for n,s in enumerate(target_sigs) if s==sig]
        if len(same_targets)<2 or any(not source_notes[n] for n in same_sources) or any(not target_notes[n] for n in same_targets):continue
        if any(targets[n]['restrictions'] or targets[n]['dialect'] for n in same_targets):continue
        equal=[n for n in same_targets if target_notes[n]==source_notes[i]]
        if len(equal)!=1:continue
        j=equal[0]
        competing_sources=[n for score,n in reverse[j] if score==1]
        competing_targets=[n for score,n in forward[i] if score==1]
        if any(not source_notes[n] for n in competing_sources) or any(not target_notes[n] for n in competing_targets):continue
        if any(targets[n]['restrictions'] or targets[n]['dialect'] for n in competing_targets):continue
        if sum(source_notes[n]==target_notes[j] for n in competing_sources)!=1:continue
        if sum(target_notes[n]==source_notes[i] for n in competing_targets)!=1 or targets[j]['number'] in reserved:continue
        result[i]={'sense':targets[j]['number'],'method':'notes_equal',
                   'sharedGlosses':sorted(source_texts[i]),'sharedNotes':list(source_notes[i])}
    for i,j in chosen_source.items():
        if j is None or chosen_target.get(j)!=i:continue
        source=sources[i];target=targets[j];status=previous.get(i,('',None))[0]
        if status not in ('unmatched','restricted_review') or not source_allowed(source['raw']):continue
        if target['number'] in reserved or target['dialect'] or source_notes[i] is None or source_notes[i]!=target_notes[j]:continue
        if any((source_texts[i]-target_texts[j])&texts for n,texts in enumerate(target_texts) if n!=j):continue
        if any((target_texts[j]-source_texts[i])&texts for n,texts in enumerate(source_texts) if n!=i):continue
        left,right=source_sets[i],target_sets[j];shared=left&right
        same_metadata=source_sigs[i][1:]==target_sigs[j][1:];extra={};spelling=None
        if left!=right and same_metadata:
            spelling=spelling_evidence(tuple((kind,normalized_text(text)) for kind,text in source['signature'][0]),
                                       tuple((kind,normalized_text(text)) for kind,text in target['signature'][0]))
        evidence_score=Fraction(1) if spelling else Fraction(len(shared),len(left|right))
        if any(evidence_score-score<MARGIN for score,n in forward[i] if n!=j):continue
        if any(evidence_score-score<MARGIN for score,n in reverse[j] if n!=i):continue
        if left==right and same_metadata:
            if target['restrictions']:
                extra=restricted_evidence(entry,target,pairs)
                if extra is None:continue
                method='restricted_exact'
            else:method='normalized_equal'
        elif left==right and compatible_metadata_v3(source_sigs[i],target_sigs[j]) and not target['restrictions']:
            method='metadata_review'
        elif spelling and not target['restrictions']:
            method='spelling_review';extra={'glossPairs':spelling}
        elif same_metadata and not target['restrictions'] and 2*len(shared)>=len(left) and 2*len(shared)>=len(right):
            if left<=right:
                if len(left)==1 and (sum(bool(s) for s in source_sets)!=1 or sum(bool(s) for s in target_sets)!=1):continue
                method='gloss_subset_review'
            elif len({text for _,text in shared})>=2:method='overlap_review'
            else:continue
        else:continue
        if method!='restricted_exact' and status!='unmatched':continue
        result[i]={'sense':target['number'],'method':method,'sharedGlosses':sorted({text for _,text in shared}),**extra}
    counts=Counter(p['sense'] for p in result.values())
    return {i:p for i,p in result.items() if counts[p['sense']]==1}


def read_entry(master,entry,codes):
    eid=int(entry['id']);annotations=defaultdict(lambda:defaultdict(list))
    restrictions=defaultdict(list);glosses=defaultdict(list)
    for number,tag,value in master.execute("SELECT ordinal,tag,value FROM annotations WHERE ent_seq=? AND scope='sense' ORDER BY rowid",(eid,)):
        annotations[number][tag].append(codes.get(value,value) if tag in ('pos','field','misc') else value)
        if tag in ('stagk','stagr'):restrictions[number].append({'type':tag,'value':value})
    for number,kind,text in master.execute("SELECT sense_no,kind,text FROM glosses WHERE ent_seq=? AND lang='eng' ORDER BY sense_no,rowid",(eid,)):
        glosses[number].append((kind or '',text))
    targets=[];pos=()
    for (number,) in master.execute('SELECT sense_no FROM senses WHERE ent_seq=? ORDER BY sense_no',(eid,)):
        tags=annotations[number]
        if tags['pos']:pos=tuple(sorted(set(tags['pos'])))
        if not glosses[number]:continue
        signature=(tuple(sorted(glosses[number])),pos,tuple(sorted(set(tags['field']))),tuple(sorted(set(tags['misc']))))
        targets.append({'number':number,'signature':signature,'restrictions':restrictions[number],
                        'notes':tags['s_inf'],'dialect':tags['dial']})
    sources=[];pos=[]
    for raw in entry['senses']:
        pos=raw.get('pos') or pos
        signature=(tuple(sorted((g.get('gloss_type') or '',g['text']) for g in raw.get('glosses',[]) if g.get('lang')=='eng')),
                   tuple(sorted(set(pos))),tuple(sorted(set(raw.get('field',[])))),tuple(sorted(set(raw.get('misc',[])))))
        sources.append({'raw':raw,'signature':signature})
    pairs=[tuple(row) for row in master.execute('SELECT form,reading FROM search_pairs WHERE ent_seq=? ORDER BY form,reading',(eid,))]
    return sources,targets,pairs


class MatchingAudit:
    def __init__(self,master,tomoshi,sidecar,policy):
        require(policy in (LEGACY,V2,CURRENT),'unknown independent candidate policy')
        self.policy=policy;self.legacy={};self.v2={};self.expected={};self.reference_keys=set();self.verified=False
        self.previous_status={};inputs=hashlib.sha256()
        with closing(sqlite3.connect('file:'+str(Path(master).resolve())+'?mode=ro',uri=True)) as m, \
             closing(sqlite3.connect('file:'+str(Path(tomoshi).resolve())+'?mode=ro',uri=True)) as t, \
             closing(sqlite3.connect('file:'+str(Path(sidecar).resolve())+'?mode=ro',uri=True)) as z:
            codes={'&'+code+';':description for code,description in m.execute('SELECT code,description FROM entity_codes')}
            entries=[row[0] for row in z.execute("SELECT DISTINCT l.ent_seq FROM translations t JOIN entry_links l USING(source_id) WHERE l.method='id_and_form' AND l.ent_seq IS NOT NULL AND l.source_id=CAST(l.ent_seq AS TEXT) AND t.master_sense IS NULL AND t.status IN ('unmatched','ambiguous','restricted_review') ORDER BY l.ent_seq")]
            for eid in entries:
                found=t.execute("SELECT e.data,z.data FROM entries e JOIN zh_defs z ON e.id=z.entry_id AND z.locale='zh-CN' WHERE e.id=?",(str(eid),)).fetchall()
                require(len(found)==1,'candidate source is missing or duplicated')
                entry=json.loads(found[0][0]);translations=json.loads(found[0][1])['senses']
                require(str(entry.get('id'))==str(eid) and set(translations)=={str(i) for i in range(len(entry['senses']))},'candidate source identity/senses mismatch')
                sources,targets,pairs=read_entry(m,entry,codes)
                normalized_pairs=lambda ps:{(identity_key(f),identity_key(r)) for f,r in ps}
                require(bool(normalized_pairs(pairs)&normalized_pairs(original_pairs(entry))),'candidate entry identity is not verified')
                rows={no:(number,status,candidates,glosses) for no,number,status,candidates,glosses in z.execute('SELECT source_sense,master_sense,status,candidate_senses_json,glosses_json FROM translations WHERE source_id=? ORDER BY source_sense',(str(eid),))}
                require(set(rows)==set(range(len(sources))),'candidate sidecar source set mismatch')
                previous={}
                for i,source in enumerate(sources):
                    matched=[target for target in targets if target['signature']==source['signature']]
                    numbers=[target['number'] for target in matched]
                    status='no_english' if not source['signature'][0] else 'unmatched' if not matched else 'ambiguous' if len(matched)>1 else 'restricted_review' if matched[0]['restrictions'] else 'aligned_candidate'
                    number=numbers[0] if status=='aligned_candidate' else None
                    if not any(g['text'].strip() for g in json.loads(rows[i][3])):status,number='empty_translation',None
                    require(rows[i][:3]==(number,status,json.dumps(numbers,ensure_ascii=False,sort_keys=True)),
                            f'candidate exact alignment differs from independent source reconstruction: {eid}/{i}')
                    previous[i]=(status,number)
                    if status in REFERENCE_STATUSES and any(g['text'].strip() for g in json.loads(rows[i][3])):
                        self.reference_keys.add((eid,i));self.previous_status[(eid,i)]=status
                old=legacy_candidates(sources,targets,previous)
                previous_policy=v2_candidates(entry,sources,targets,previous,pairs)
                new=old if policy==LEGACY else previous_policy if policy==V2 else current_candidates(entry,sources,targets,previous,pairs)
                self.legacy.update({(eid,i):p for i,p in old.items() if (eid,i) in self.reference_keys})
                self.v2.update({(eid,i):p for i,p in previous_policy.items() if (eid,i) in self.reference_keys})
                self.expected.update({(eid,i):p for i,p in new.items() if (eid,i) in self.reference_keys})
                inputs.update(encode({'entry':entry,'targets':targets,'pairs':pairs,'previous':previous},sort_keys=True));inputs.update(b'\n')
        self.inputs_sha256=inputs.hexdigest()

    @staticmethod
    def records(candidates):
        return [[eid,no,candidates[(eid,no)]] for eid,no in sorted(candidates)]

    def ensure_v2_preserved(self,candidates):
        """A separate assertion: never repair v3 outputs by unioning old ones."""
        old=set(self.v2);new=set(candidates);shared=old&new
        removed=sorted(old-new)
        retargeted=sorted(key for key in shared if not isinstance(candidates[key],dict) or
                         type(candidates[key].get('sense')) is not int or candidates[key]['sense']!=self.v2[key]['sense'])
        changed=sorted(key for key in shared if key not in retargeted and
                       encode(candidates[key],sort_keys=True)!=encode(self.v2[key],sort_keys=True))
        occupied={(eid,value['sense']) for (eid,_),value in self.v2.items()}
        conflicts=sorted(key for key in new-old if isinstance(candidates[key],dict) and type(candidates[key].get('sense')) is int and
                         (key[0],candidates[key].get('sense')) in occupied)
        report={'retained':len(shared),'added':len(new-old),'removed':len(removed),
                'retargeted':len(retargeted),'evidence_changed':len(changed),'new_target_conflicts':len(conflicts)}
        require(not (removed or retargeted or changed or conflicts),
                'published v2 candidates changed or their targets were reused: '+str(report)+
                '; keys='+str((removed+retargeted+changed+conflicts)[:12]))
        return report

    def verify(self,rows,manifest_count):
        self.verified=False
        actual={};seen=set()
        for row in rows:
            require(type(row['id']) is int and row['id']>0,'invalid candidate entry identity')
            for ref in row['references']:
                require(type(ref['sourceSense']) is int and ref['sourceSense']>=0,'invalid candidate source sense')
                key=(row['id'],ref['sourceSense'])
                require(key not in seen and key in self.reference_keys,'unexpected/duplicate reference for candidate audit')
                require(ref['status']==self.previous_status[key],'candidate source status changed')
                seen.add(key)
                if 'candidate' in ref:actual[key]=ref['candidate']
        require(seen==self.reference_keys,'candidate reference source missing')
        versus_v2=self.ensure_v2_preserved(actual) if self.policy!=LEGACY else None
        mismatched=sorted(key for key in actual.keys()|self.expected.keys()
                          if encode(actual.get(key),sort_keys=True)!=encode(self.expected.get(key),sort_keys=True))
        require(not mismatched,'published candidates differ from complete independent policy reconstruction: '+
                ', '.join(f'{eid}/{no}' for eid,no in mismatched[:12])+f'; actual={len(actual)}, expected={len(self.expected)}')
        require(type(manifest_count) is int and manifest_count==len(self.expected),'candidate manifest count differs from independent reconstruction')
        self.verified=True
        changed=sorted(key for key in self.legacy.keys()|self.expected.keys() if self.legacy.get(key)!=self.expected.get(key))
        return {'policy':self.policy,'reference_senses':len(self.reference_keys),'count':len(actual),
                'entries':len({eid for eid,_ in actual}),'methods':dict(sorted(Counter(p['method'] for p in actual.values()).items())),
                'added':len(self.expected.keys()-self.legacy.keys()),'removed':len(self.legacy.keys()-self.expected.keys()),
                'retained_targets':sum(self.expected[k]['sense']==self.legacy[k]['sense'] for k in self.expected.keys()&self.legacy.keys()),
                'retargeted':sum(self.expected[k]['sense']!=self.legacy[k]['sense'] for k in self.expected.keys()&self.legacy.keys()),
                'inputs_sha256':self.inputs_sha256,'expected_candidates_sha256':hashlib.sha256(encode(self.records(self.expected))).hexdigest(),
                'legacy_count':len(self.legacy),'legacy_candidates_sha256':hashlib.sha256(encode(self.records(self.legacy))).hexdigest(),
                'v2_candidates':len(self.v2),'v2_candidates_sha256':hashlib.sha256(encode(self.records(self.v2))).hexdigest(),
                'vs_v2':versus_v2,
                'changes':[{'id':key[0],'sourceSense':key[1],'before':self.legacy.get(key),'after':self.expected.get(key)} for key in changed]}

    def restore_candidates(self,rows):
        require(self.verified,'candidate policy has not been independently verified')
        restored=copy.deepcopy(rows);seen=set()
        for row in restored:
            for ref in row['references']:
                key=(row['id'],ref['sourceSense'])
                require(key not in seen,'duplicate reference after independent verification');seen.add(key)
                require(('candidate' in ref)==(key in self.expected) and
                        encode(ref.get('candidate'),sort_keys=True)==encode(self.expected.get(key),sort_keys=True),
                        'candidate changed after independent verification')
                ref.pop('candidate',None)
                if key in self.legacy:ref['candidate']=copy.deepcopy(self.legacy[key])
        require(seen==self.reference_keys,'candidate references changed after independent verification')
        return restored
