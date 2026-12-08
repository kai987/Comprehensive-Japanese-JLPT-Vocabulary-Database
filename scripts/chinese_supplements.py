"""Versioned, sense-specific Chinese translations derived from JMdict.
Only repository-approved records are published; no network translation in builds.
"""
import argparse, hashlib, heapq, json, sys
from collections import Counter, defaultdict
from pathlib import Path

FILENAME='chinese-supplements.json'
DATA=Path(__file__).with_name(FILENAME)
METHODS=('ai_assisted','human')
REVIEWS=('unreviewed','reviewed')
LEVELS=('N1','N2','N3','N4','N5','unclassified')

def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')

def source_of(entry,sense):
    return {'forms':entry['forms'],'readings':entry['readings'],'sense':sense}

def source_hash(eid,source):
    return hashlib.sha256(canonical({'id':eid,'source':source})).hexdigest()

def texts(value):
    return isinstance(value,list) and bool(value) and all(isinstance(t,str) and bool(t.strip()) for t in value)

def positive(value):
    return type(value) is int and value>0

def has_native(sense):
    return any(g['lang']=='zho' and g['text'].strip() for g in sense['glosses'])

def eligible(entry,sense):
    return (not has_native(sense)
        and any(g['lang'] in ('eng','jpn') and g['text'].strip() for g in sense['glosses'])
        and not any(t['master_sense']==sense['id'] and any(g['text'].strip() for g in t['glosses']) for t in entry.get('translations',[])))

def load(path=DATA):
    rows=json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(rows,list):raise ValueError('supplement input must be an array')
    result={}
    for row in rows:
        if not isinstance(row,dict) or set(row)!={'id','source','glosses','method','reviewStatus'}:raise ValueError('invalid supplement record')
        eid=row['id'];src=row['source']
        if not positive(eid) or not isinstance(src,dict) or set(src)!={'forms','readings','sense'} or not isinstance(src['sense'],dict):raise ValueError('invalid supplement source')
        sense=src['sense'];no=sense.get('id')
        if not positive(no) or not texts(src['readings']) or not isinstance(src['forms'],list) or not all(isinstance(f,str) and f.strip() for f in src['forms']):raise ValueError('invalid supplement identity')
        if set(sense)!={'id','glosses','pos','restrictions','notes'} or not isinstance(sense['glosses'],list) or not all(isinstance(g,dict) and set(g)=={'lang','text','kind'} and isinstance(g['lang'],str) and isinstance(g['text'],str) and (g['kind'] is None or isinstance(g['kind'],str)) for g in sense['glosses']):raise ValueError('invalid supplement source sense')
        if not all(isinstance(sense[k],list) for k in ('pos','restrictions','notes')):raise ValueError('invalid supplement sense metadata')
        if not texts(row['glosses']) or row['method'] not in METHODS or row['reviewStatus'] not in REVIEWS:raise ValueError('invalid supplement translation')
        key=(eid,no)
        if key in result:raise ValueError('duplicate supplement sense')
        result[key]=row
    return result

class Supplements:
    def __init__(self,records):
        self.records=defaultdict(list)
        for (eid,no),row in sorted(records.items()):self.records[eid].append((no,row))
        self.published=[];self.skipped=Counter();self.seen=set()
    def match(self,entry):
        eid=entry['id']
        if eid not in self.records:return
        senses={s['id']:s for s in entry['senses']}
        for no,row in self.records[eid]:
            self.seen.add((eid,no));s=senses.get(no)
            if s is None or canonical(source_of(entry,s))!=canonical(row['source']):
                self.skipped['source_changed']+=1;continue
            if not eligible(entry,s):
                self.skipped['already_translated_or_no_source']+=1;continue
            self.published.append({'id':eid,'sense':no,'sourceHash':source_hash(eid,row['source']),
                'glosses':row['glosses'],'source':'JMdict','method':row['method'],'reviewStatus':row['reviewStatus']})
    def finish(self):
        self.skipped['entry_missing']=sum((eid,no) not in self.seen for eid,rows in self.records.items() for no,_ in rows)
        return sorted(self.published,key=lambda row:(row['id'],row['sense']))

def validate(rows):
    if not isinstance(rows,list):raise ValueError('Chinese supplements must be an array')
    groups=defaultdict(dict);last=(0,0)
    for row in rows:
        if not isinstance(row,dict) or set(row)!={'id','sense','sourceHash','glosses','source','method','reviewStatus'}:raise ValueError('invalid supplement fields')
        eid,no=row['id'],row['sense'];h=row['sourceHash']
        if not positive(eid) or not positive(no) or (eid,no)<=last:raise ValueError('invalid/duplicate supplement ID')
        if not isinstance(h,str) or len(h)!=64 or any(c not in '0123456789abcdef' for c in h):raise ValueError('invalid supplement fingerprint')
        if not texts(row['glosses']) or row['source']!='JMdict' or row['method'] not in METHODS or row['reviewStatus'] not in REVIEWS:raise ValueError('invalid supplement provenance')
        last=(eid,no);groups[eid][no]=row
    return dict(groups)

def validate_entry(entry,supplements):
    senses={s['id']:s for s in entry['senses']}
    for no,row in supplements.items():
        s=senses.get(no)
        if s is None or not eligible(entry,s) or source_hash(entry['id'],source_of(entry,s))!=row['sourceHash']:
            raise ValueError('supplement target changed, missing or already translated')

def queue(root,limit=200,level=None,*,frozen=None):
    if not 1<=limit<=5000 or level not in (None,*LEVELS):raise ValueError('invalid queue selection')
    if __package__:from . import public_catalog as pc
    else:import public_catalog as pc
    root=Path(root);inv=pc.read_json(root/pc.INVENTORY);pc.check(root,inv['producer'],frozen=frozen)
    manifest=pc.read_json(root/'manifest.json');version=manifest['version'];base=root/version
    existing=validate(pc.read_json(base/FILENAME)) if (base/FILENAME).is_file() else {}
    refs=pc.read_json(base/'chinese-references.json') if (base/'chinese-references.json').is_file() else []
    candidates={(r['id'],v['candidate']['sense']) for r in refs for v in r['references'] if 'candidate' in v}
    counts={l:Counter(total=0,aligned_or_native=0,supplemented=0,missing=0,eligible=0,reference_candidate=0) for l in LEVELS}
    def scan():
        for shard in sorted((base/'entries').glob('*.json')):
            for entry in pc.read_json(shard):
                eid=entry['id'];lev=next((l['level'] for l in entry.get('levels',[]) if l['level'] in LEVELS),'unclassified')
                c=counts[lev]
                aligned={t['master_sense'] for t in entry.get('translations',[]) if any(g['text'].strip() for g in t['glosses'])}
                for s in entry['senses']:
                    no=s['id'];c['total']+=1
                    if no in aligned or has_native(s):c['aligned_or_native']+=1;continue
                    if no in existing.get(eid,{}):c['supplemented']+=1;continue
                    c['missing']+=1
                    if not eligible(entry,s):continue
                    c['eligible']+=1;candidate=(eid,no) in candidates;c['reference_candidate']+=int(candidate)
                    if level is not None and lev!=level:continue
                    yield (LEVELS.index(lev),candidate,eid,no,{'id':eid,'source':source_of(entry,s),'glosses':[],
                          'method':'ai_assisted','reviewStatus':'unreviewed'})
    selected=heapq.nsmallest(limit,scan(),key=lambda r:r[:4])
    return {'snapshot':manifest['snapshot'],'version':version,'levels':{k:dict(v) for k,v in counts.items()},
            'selected':len(selected),'queue':[r[4] for r in selected],
            'note':'Draft input only: fill glosses, independently review if applicable, and merge into versioned input. Empty drafts cannot be published.'}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('catalog',type=Path);p.add_argument('output',type=Path)
    p.add_argument('--level',choices=LEVELS);p.add_argument('--limit',type=int,default=200)
    p.add_argument('--frozen-lock',type=Path);a=p.parse_args()
    if __package__:from .frozen_validation import load_lock
    else:from frozen_validation import load_lock
    frozen=load_lock(a.frozen_lock) if a.frozen_lock else None
    report=queue(a.catalog,a.limit,a.level,frozen=frozen);a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='queue'},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
