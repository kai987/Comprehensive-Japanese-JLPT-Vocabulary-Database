"""Exact-source-bound revisions of existing Tomoshi Chinese translations.

The upstream database and source JSON stay unchanged. A revision applies only
to the same entry, source sense and complete source translation that was read
when it was authored. These AI-assisted revisions are not human-reviewed.
"""
import hashlib
import json
import re
from pathlib import Path

DATA=Path(__file__).with_name('chinese-corrections.json')
REVIEW_STATUS='ai_revised_unreviewed'
FIELDS={'id','sourceSense','sourceHash','glosses','reason','method','reviewStatus'}


def source_hash(entry,source_sense,translation):
    """Hash source identity, original sense (zero-based) and original zh record."""
    payload={'id':int(entry['id']),'sourceSense':source_sense,
             'kanji':entry.get('kanji',[]),'kana':entry.get('kana',[]),
             'sense':entry['senses'][source_sense],'translation':translation}
    encoded=json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()


def validate(rows):
    if not isinstance(rows,list):raise ValueError('Chinese corrections must be an array')
    seen=set()
    for row in rows:
        if not isinstance(row,dict) or set(row)!=FIELDS:raise ValueError('invalid Chinese correction fields')
        eid,sense=row['id'],row['sourceSense']
        if type(eid) is not int or eid<=0 or type(sense) is not int or sense<0:
            raise ValueError('invalid Chinese correction identity')
        key=(eid,sense)
        if key in seen:raise ValueError('duplicate Chinese correction identity')
        seen.add(key)
        if not isinstance(row['sourceHash'],str) or re.fullmatch(r'[0-9a-f]{64}',row['sourceHash']) is None:
            raise ValueError('invalid Chinese correction source hash')
        glosses=row['glosses']
        if not isinstance(glosses,list) or not glosses or not all(isinstance(t,str) and t.strip() for t in glosses):
            raise ValueError('invalid Chinese correction glosses')
        if not isinstance(row['reason'],str) or not row['reason'].strip():
            raise ValueError('missing Chinese correction reason')
        if row['method']!='ai_assisted' or row['reviewStatus']!='unreviewed':
            raise ValueError('unsupported Chinese correction provenance')
    return rows


def load(path=None):
    return validate(json.loads(Path(path if path is not None else DATA).read_text(encoding='utf-8')))


class CorrectionSet:
    def __init__(self,rows):
        self.rows={(str(row['id']),row['sourceSense']):row for row in validate(rows)}
        self.seen=set()
        self.audit=[]

    def _record(self,key,row,status,actual):
        self.audit.append((*key,status,row['sourceHash'],actual,row['reason'],row['method'],row['reviewStatus']))

    def apply(self,entry,source_sense,translation,linked):
        key=(str(entry['id']),source_sense)
        row=self.rows.get(key)
        if row is None:return translation.get('glosses',[]),'source_unreviewed'
        if key in self.seen:raise ValueError('Chinese correction source was processed twice')
        self.seen.add(key)
        actual=source_hash(entry,source_sense,translation)
        status='identity_unresolved' if not linked else 'stale_source' if actual!=row['sourceHash'] else 'applied'
        self._record(key,row,status,actual)
        if status!='applied':return translation.get('glosses',[]),'source_unreviewed'
        return [{'text':text} for text in row['glosses']],REVIEW_STATUS

    def finish(self):
        """Return deterministic audit rows, including revisions absent upstream."""
        audit=list(self.audit)
        for key,row in self.rows.items():
            if key not in self.seen:
                audit.append((*key,'missing_source',row['sourceHash'],None,row['reason'],row['method'],row['reviewStatus']))
        return sorted(audit,key=lambda row:(int(row[0]),row[1]))


def summary(db):
    return dict(db.execute('SELECT status,count(*) FROM correction_audit GROUP BY status'))
