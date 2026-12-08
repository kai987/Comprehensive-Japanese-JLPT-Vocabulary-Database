"""Independent proof of the narrowly allowed existing-Chinese revisions.

This verifier deliberately does not import the production correction loader or
hash function. Original evidence is kept; only a separately verified comparison
copy is restored to upstream glosses and source_unreviewed status.
"""
import argparse
import copy
import hashlib
import json
import re
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

REVISED='ai_revised_unreviewed'
AUDIT_SQL="CREATE TABLE correction_audit(source_id TEXT NOT NULL,source_sense INTEGER NOT NULL,status TEXT NOT NULL CHECK(status IN ('applied','stale_source','identity_unresolved','missing_source')),expected_hash TEXT NOT NULL,actual_hash TEXT,reason TEXT NOT NULL,method TEXT NOT NULL,review_status TEXT NOT NULL,PRIMARY KEY(source_id,source_sense))"


def require(ok,message):
    if not ok:raise ValueError(message)


def encode(value,*,sort_keys=False):
    return json.dumps(value,ensure_ascii=False,sort_keys=sort_keys,separators=(',',':')).encode('utf-8')


def source_json(value):
    # Exact representation of existing upstream JSON columns in the sidecar.
    return json.dumps(value,ensure_ascii=False,sort_keys=True)


def digest_bytes(raw):
    return {'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}


def file_info(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):digest.update(block)
    return {'bytes':Path(path).stat().st_size,'sha256':digest.hexdigest()}


class CorrectionAudit:
    def __init__(self,tomoshi,registry):
        raw=Path(registry).read_bytes();rows=json.loads(raw)
        require(isinstance(rows,list),'correction registry is not an array')
        self.registry_sha256=hashlib.sha256(raw).hexdigest()
        self.records={};self.placements=None;self.database_evidence=None;self.normalized_references=None
        fields={'id','sourceSense','sourceHash','glosses','reason','method','reviewStatus'}
        with closing(sqlite3.connect('file:'+str(Path(tomoshi).resolve())+'?mode=ro',uri=True)) as source:
            for row in rows:
                require(isinstance(row,dict) and set(row)==fields,'unexpected correction record fields')
                eid,no=row['id'],row['sourceSense'];key=(eid,no)
                require(type(eid) is int and eid>0 and type(no) is int and no>=0 and key not in self.records,'invalid/duplicate correction identity')
                require(isinstance(row['sourceHash'],str) and re.fullmatch('[0-9a-f]{64}',row['sourceHash']) is not None,'invalid correction source hash')
                require(isinstance(row['glosses'],list) and bool(row['glosses']) and all(isinstance(t,str) and t.strip() for t in row['glosses']),'invalid correction glosses')
                require(isinstance(row['reason'],str) and bool(row['reason'].strip()) and row['method']=='ai_assisted' and row['reviewStatus']=='unreviewed','invalid correction provenance')
                found=source.execute("SELECT e.data,z.data FROM entries e LEFT JOIN zh_defs z ON z.entry_id=e.id AND z.locale='zh-CN' WHERE e.id=?",(str(eid),)).fetchall()
                require(len(found)<=1,'duplicate upstream correction identity')
                item={'record':row,'actual_hash':None,'translation':None}
                if found:
                    entry=json.loads(found[0][0]);translated=json.loads(found[0][1]) if found[0][1] is not None else {}
                    require(str(entry.get('id'))==str(eid),'upstream correction entry identity mismatch')
                    if no<len(entry['senses']) and str(no) in translated.get('senses',{}):
                        translation=translated['senses'][str(no)]
                        payload={'id':eid,'sourceSense':no,'kanji':entry.get('kanji',[]),'kana':entry.get('kana',[]),
                                 'sense':entry['senses'][no],'translation':translation}
                        item.update(actual_hash=hashlib.sha256(encode(payload,sort_keys=True)).hexdigest(),translation=translation)
                self.records[key]=item

    def verify_sidecar(self,db,fingerprint):
        """Check original source/audit, then fingerprint an in-memory reversal."""
        schema=[tuple(r) for r in db.execute("SELECT type,name,sql FROM sqlite_master WHERE tbl_name='correction_audit' ORDER BY type,name")]
        require(schema==[('index','sqlite_autoindex_correction_audit_1',None),('table','correction_audit',AUDIT_SQL)],'unexpected correction audit schema')
        expected=[];applied={};placements={}
        for key,item in sorted(self.records.items()):
            eid,no=key;record=item['record'];actual=item['actual_hash'];original=item['translation']
            row=db.execute('SELECT l.ent_seq,l.method,t.master_sense,t.status,t.glosses_json,t.source_json,t.review_status FROM entry_links l JOIN translations t USING(source_id) WHERE l.source_id=? AND t.source_sense=?',(str(eid),no)).fetchone()
            if original is None:
                status='missing_source';require(row is None,'missing-source correction has a translation row')
            else:
                require(row is not None,'correction source absent from imported sidecar')
                linked=row[0]==eid and row[1]=='id_and_form'
                status='identity_unresolved' if not linked else 'stale_source' if actual!=record['sourceHash'] else 'applied'
                require(row[5]==source_json(original),'original correction source_json changed')
                glosses=[{'text':t} for t in record['glosses']] if status=='applied' else original.get('glosses',[])
                review=REVISED if status=='applied' else 'source_unreviewed'
                require(row[4]==source_json(glosses) and row[6]==review,'correction gloss/provenance differs from registry')
                if status=='applied':
                    applied[key]=original.get('glosses',[])
                    if row[3]=='aligned_candidate':
                        require(type(row[2]) is int and row[2]>0,'applied correction lacks aligned sense')
                        placements[key]={'kind':'translation','master_sense':row[2]}
                    elif row[3] in ('unmatched','ambiguous','restricted_review') and row[2] is None:
                        placements[key]={'kind':'reference','status':row[3]}
                    else:raise ValueError('applied correction has an unsupported placement')
            expected.append((str(eid),no,status,record['sourceHash'],actual,record['reason'],record['method'],record['reviewStatus']))
        actual_rows=[tuple(r) for r in db.execute('SELECT * FROM correction_audit ORDER BY CAST(source_id AS INTEGER),source_sense')]
        require(actual_rows==expected,'correction audit rows differ from independently reconstructed source')
        revised={(int(sid),no) for sid,no in db.execute("SELECT source_id,source_sense FROM translations WHERE review_status IS NULL OR review_status<>'source_unreviewed'")}
        require(revised==set(applied),'unregistered revised translation provenance')
        with closing(sqlite3.connect(':memory:')) as restored:
            db.backup(restored)
            for (eid,no),glosses in applied.items():
                restored.execute("UPDATE translations SET glosses_json=?,review_status='source_unreviewed' WHERE source_id=? AND source_sense=?",(source_json(glosses),str(eid),no))
            restored.execute('DROP TABLE correction_audit')
            restored.commit()
            normalized=fingerprint(restored)
        self.placements=placements
        self.database_evidence={'registered':len(self.records),'statuses':dict(sorted(Counter(r[2] for r in expected).items())),
             'registry_sha256':self.registry_sha256,'audit_rows_sha256':hashlib.sha256(encode(expected)).hexdigest(),
             'applied_keys':[list(key) for key in sorted(applied)]}
        return normalized,self.database_evidence

    def expect_from_public(self,root,inventory):
        """Locate original translations in a frozen published catalog; no master needed."""
        root=Path(root);manifest=json.loads((root/'manifest.json').read_text());version=manifest['version']
        fresh={key for key,item in self.records.items() if item['translation'] is not None and item['actual_hash']==item['record']['sourceHash']}
        placements={}
        for bucket in sorted({eid%1024 for eid,_ in fresh}):
            path=f'{version}/entries/{bucket}.json'
            if path not in inventory:continue
            for entry in json.loads((root/path).read_text()):
                for tr in entry.get('translations',[]):
                    key=(entry['id'],tr.get('source_sense'))
                    if key not in fresh:continue
                    require(tr.get('source_id')==str(key[0]) and key not in placements,'duplicate/mismatched published correction source')
                    require(tr.get('glosses')==self.records[key]['translation'].get('glosses',[]) and tr.get('review_status')=='source_unreviewed','frozen translation does not match original upstream')
                    placements[key]={'kind':'translation','master_sense':tr['master_sense']}
        path=f'{version}/chinese-references.json'
        if path in inventory:
            for entry in json.loads((root/path).read_text()):
                for ref in entry['references']:
                    key=(entry['id'],ref['sourceSense'])
                    if key not in fresh:continue
                    require(key not in placements and 'reviewStatus' not in ref,'duplicate/revised frozen reference')
                    expected=[g['text'] for g in self.records[key]['translation'].get('glosses',[]) if g['text'].strip()]
                    require(ref['glosses']==expected,'frozen reference does not match original upstream')
                    placements[key]={'kind':'reference','status':ref['status']}
        self.placements=placements
        return {'registered':len(self.records),'published_applied':len(placements),'registry_sha256':self.registry_sha256,
                'applied_keys':[list(key) for key in sorted(placements)]}

    def normalize_public(self,root,inventory):
        """Restore only verified published corrections; every other byte stays compared."""
        require(self.placements is not None,'correction placements have not been verified')
        root=Path(root);manifest=json.loads((root/'manifest.json').read_text());version=manifest['version']
        normalized=copy.deepcopy(inventory);seen=set();changed=[]
        for bucket in sorted({eid%1024 for (eid,_),place in self.placements.items() if place['kind']=='translation'}):
            path=f'{version}/entries/{bucket}.json'
            require(path in inventory,'missing corrected entry shard')
            raw=(root/path).read_bytes();require(digest_bytes(raw)==inventory[path],'corrected entry inventory mismatch')
            rows=json.loads(raw)
            for entry in rows:
                for tr in entry.get('translations',[]):
                    key=(entry['id'],tr.get('source_sense'));place=self.placements.get(key)
                    if place is None or place['kind']!='translation':continue
                    item=self.records[key]
                    require(key not in seen and tr.get('source_id')==str(key[0]) and tr.get('master_sense')==place['master_sense'],'incorrect corrected translation identity')
                    require(tr.get('glosses')==[{'text':t} for t in item['record']['glosses']] and tr.get('review_status')==REVISED,'published correction differs from registry')
                    tr['glosses']=item['translation'].get('glosses',[]);tr['review_status']='source_unreviewed';seen.add(key)
            normalized[path]=digest_bytes(encode(rows));changed.append(path)
        path=f'{version}/chinese-references.json'
        expected_refs={key for key,place in self.placements.items() if place['kind']=='reference'}
        if expected_refs:
            require(path in inventory,'missing corrected references')
            raw=(root/path).read_bytes();require(digest_bytes(raw)==inventory[path],'corrected reference inventory mismatch')
            rows=json.loads(raw)
            for entry in rows:
                for ref in entry['references']:
                    key=(entry['id'],ref['sourceSense'])
                    if key not in expected_refs:continue
                    item=self.records[key];place=self.placements[key]
                    require(key not in seen and ref['status']==place['status'],'incorrect corrected reference identity')
                    require(ref['glosses']==item['record']['glosses'] and ref.get('reviewStatus')==REVISED,'published reference correction differs from registry')
                    ref['glosses']=[g['text'] for g in item['translation'].get('glosses',[]) if g['text'].strip()]
                    del ref['reviewStatus'];seen.add(key)
            normalized[path]=digest_bytes(encode(rows));changed.append(path)
            self.normalized_references=rows
        require(seen==set(self.placements),'registered applied correction missing from public output')
        return normalized,{'restored_keys':[list(key) for key in sorted(seen)],'restored_files':[p.removeprefix(version+'/') for p in changed],
                           'actual_files_sha256':hashlib.sha256(encode(inventory,sort_keys=True)).hexdigest(),
                           'normalized_files_sha256':hashlib.sha256(encode(normalized,sort_keys=True)).hexdigest()}


def load_catalog(root):
    root=Path(root);manifest=json.loads((root/'manifest.json').read_text())
    inventory=json.loads((root/'catalog-integrity.json').read_text())['files']
    actual={p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file() and p.relative_to(root).as_posix()!='catalog-integrity.json'}
    require(actual==set(inventory),'catalog file set differs from inventory')
    for name,expected in inventory.items():
        rel=Path(name)
        require(not rel.is_absolute() and '..' not in rel.parts and not (root/rel).is_symlink(),'invalid catalog inventory path')
        require(file_info(root/rel)==expected,'catalog inventory checksum mismatch: '+name)
    return manifest,inventory


def compare_public(before,after,tomoshi,registry):
    """Strict public-only check against an existing frozen deployed catalog."""
    old_manifest,old_files=load_catalog(before);new_manifest,new_files=load_catalog(after)
    audit=CorrectionAudit(tomoshi,registry)
    expected=audit.expect_from_public(before,old_files)
    normalized,proof=audit.normalize_public(after,new_files)
    def core_files(files,version):
        return {k.removeprefix(version+'/'):v for k,v in files.items() if k!='manifest.json'}
    left,right=core_files(old_files,old_manifest['version']),core_files(normalized,new_manifest['version'])
    different=sorted(k for k in left.keys()|right.keys() if left.get(k)!=right.get(k))
    old_core={k:v for k,v in old_manifest.items() if k not in ('version','bytes')}
    new_core={k:v for k,v in new_manifest.items() if k not in ('version','bytes')}
    require(old_core==new_core,'public manifest changed beyond version/bytes')
    require(not different,'unregistered public change: '+', '.join(different))
    return {'equivalent_after_verified_reversal':True,**expected,**proof,'files_compared':len(left)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('before','after','tomoshi','registry'):parser.add_argument(name,type=Path)
    parser.add_argument('--output',type=Path)
    args=parser.parse_args();result=compare_public(args.before,args.after,args.tomoshi,args.registry)
    text=json.dumps(result,ensure_ascii=False,indent=2)+'\n'
    if args.output:args.output.write_text(text,encoding='utf-8')
    print(text,end='')


if __name__=='__main__':main()
