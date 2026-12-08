"""Conservative matching proposals, not an authority for publishing aligned glosses."""
import re, unicodedata
from fractions import Fraction

def normalize_gloss(text):
    # No case folding, stemming, synonym replacement, punctuation removal or
    # compatibility folding: all can collapse distinctions in dictionary senses.
    return re.sub(r'\s+',' ',unicodedata.normalize('NFC',text)).strip()

def normalize_signature(sig):
    return (tuple(sorted({(kind,normalize_gloss(text)) for kind,text in sig[0]})),*sig[1:])

def source_unrestricted(s):
    # Unknown populated fields are not proof of unrestricted usage.
    # These known fields have explicit counterparts in the signature or are
    # informational only; source restrictions/dialect/etc need manual review.
    known={'pos','glosses','field','misc','notes'}
    return not any(v for k,v in s.items() if k not in known)

def proposals(sources,master,previous):
    """One-to-one ranking, all candidates within the same verified entry.

    sources: [(raw sense, effective signature)] in source order.
    master: exact signature -> [(master sense number, restricted)]
    previous: source sense -> (status, master sense).
    Output distinguishes normalized equality from review-only overlap. It never
    assigns an overlapping candidate a published sense.
    """
    normalized=[normalize_signature(sig) for _,sig in sources]
    targets=[(no,restricted,normalize_signature(sig)) for sig,rows in master.items() for no,restricted in rows]
    reserved={no for status,no in previous.values() if status=='aligned_candidate' and no is not None}
    provisional={}
    for i,(raw,sig) in enumerate(sources):
        if previous.get(i,('',None))[0]!='unmatched' or not source_unrestricted(raw):continue
        ns=normalized[i]
        if not ns[0] or not ns[1] or normalized.count(ns)>1:continue
        equal=[(no,restricted) for no,restricted,t in targets if t==ns]
        if equal:
            if len(equal)==1 and not equal[0][1] and equal[0][0] not in reserved:
                provisional[i]={'tier':'normalized_equal','target':equal[0][0],
                  'sourceGlosses':[text for _,text in ns[0]],'targetGlosses':[text for _,text in ns[0]]}
            continue
        source=set(ns[0]); scores=[]
        for no,restricted,t in targets:
            if t[1:]!=ns[1:] or not t[0]:continue
            target=set(t[0]);shared=source&target
            if len(shared)<2 or len(shared)*2<len(source) or len(shared)*2<len(target):continue
            # Include restricted/reserved candidates in ranking to avoid making
            # a different, weaker sense appear unique by filtering competitors.
            scores.append((Fraction(len(shared),len(source|target)),no,restricted,shared,target))
        if not scores:continue
        scores.sort(key=lambda a:(-a[0],a[1]))
        score,no,restricted,shared,target=scores[0]
        if restricted or no in reserved or (len(scores)>1 and score-scores[1][0]<Fraction(1,5)):continue
        provisional[i]={'tier':'overlap_review','target':no,'jaccard':round(float(score),4),
          'sharedGlosses':[text for _,text in sorted(shared)],'sourceGlosses':[text for _,text in sorted(source)],
          'targetGlosses':[text for _,text in sorted(target)]}
    # Never guess when multiple unresolved source senses compete for one target.
    used={}
    for i,p in provisional.items():used.setdefault(p['target'],[]).append(i)
    return {i:p for i,p in provisional.items() if len(used[p['target']])==1}
