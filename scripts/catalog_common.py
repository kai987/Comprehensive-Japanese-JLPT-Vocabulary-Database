"""Shared catalog record assembly and bounded SQL access."""
import json
from collections import defaultdict

LICENSE='https://creativecommons.org/licenses/by-sa/4.0/'
CREDITS={'dictionary':'JMdict © EDRDG — https://www.edrdg.org/ ; CC BY-SA 4.0', 'examples':'Tanaka Corpus / Tatoeba — https://tatoeba.org/ ; CC BY (source IDs retained)', 'chinese':'Tomoshi (Y1Z), JMdict-derived Chinese glosses and usage notes; CC BY-SA 4.0', 'levels':'Community estimates: Jonathan Waller / tanos.co.uk lineage, yomitan-jlpt-vocab via Tomoshi; CC BY-SA 4.0; not official JLPT lists'}

def meta(db): return dict(db.execute('SELECT key,value FROM metadata'))
def js(value): return json.dumps(value,ensure_ascii=False,separators=(',',':'))
def qrows(db,sql,args=()):
    cur=db.execute(sql,args); keys=[x[0] for x in cur.description]
    return [dict(zip(keys,row)) for row in cur]

def example_query(db):
    cols={r[1] for r in db.execute('PRAGMA table_info(examples)')}
    if 'japanese' in cols:
        sql="SELECT s.master_sense AS sense,e.source_type,e.source_id,e.japanese AS ja,e.english AS en,s.ex_text AS target FROM sense_examples s JOIN examples e ON s.example_id=e.id WHERE s.ent_seq=? AND s.alignment='aligned' ORDER BY s.master_sense,s.ordinal"
    else: # local V1.1 integrated validation layout, not required by public workflow
        sql="SELECT s.master_sense AS sense,e.source_type,e.source_id,e.ja,e.en,s.target FROM sense_examples s JOIN examples e USING(example_id) WHERE s.ent_seq=? AND s.status='aligned' ORDER BY s.master_sense,s.ordinal"
    return sql

def example_rows(db,eid,sql=None):
    return qrows(db,sql if sql is not None else example_query(db),(eid,))

EXPORT_BATCH_ENTRIES=512

def checked_ids(ids):
    ids=tuple(ids)
    if len(ids)>EXPORT_BATCH_ENTRIES or len(set(ids))!=len(ids) or any(type(i) is not int for i in ids):
        raise ValueError('invalid export batch IDs')
    return ids

def batch_rows(db,sql,ids,objects=False):
    groups=defaultdict(list)
    if not ids:return groups
    cur=db.execute(sql.format(','.join('?' for _ in ids)),ids)
    keys=[x[0] for x in cur.description[1:]] if objects else None
    for r in cur:
        groups[r[0]].append(dict(zip(keys,r[1:])) if objects else r[1:])
    return groups

def example_rows_many(db,ids,sql):
    ids=checked_ids(ids)
    # Preserve the legacy and NG projections, including their JSON field names.
    query=sql.replace('SELECT ','SELECT s.ent_seq,',1).replace('s.ent_seq=?','s.ent_seq IN ({})',1)
    query=query.replace('ORDER BY s.master_sense,s.ordinal','ORDER BY s.ent_seq,s.master_sense,s.ordinal,s.rowid',1)
    return batch_rows(db,query,ids,objects=True)

def assemble_entry(eid,forms,readings,sense_rows,gloss_rows,annotation_rows,pairs):
    senses={r[0]:dict(id=r[0],glosses=[],pos=[],restrictions=[],notes=[]) for r in sense_rows}
    for n,lang,kind,text in gloss_rows:
        if lang in ('eng','zho','jpn'): senses[n]['glosses'].append(dict(lang=lang,text=text,kind=kind))
    for n,tag,value in annotation_rows:
        if tag=='pos': senses[n]['pos'].append(value.strip('&;'))
        elif tag in ('stagk','stagr'): senses[n]['restrictions'].append(dict(type=tag,value=value))
        elif tag in ('misc','field','dial','s_inf'): senses[n]['notes'].append(value)
    prev=[]
    for s in senses.values():
        if not s['pos']: s['pos']=prev
        prev=s['pos']
    return dict(id=eid,forms=[r[0] for r in forms],readings=[r[0] for r in readings],
                pairs=pairs,senses=list(senses.values()))

def base_entry(db,eid):
    # Keep the local API's single-entry retrieval path.
    args=(eid,)
    return assemble_entry(eid,
        db.execute('SELECT form FROM forms WHERE ent_seq=? ORDER BY ordinal',args),
        db.execute('SELECT reading FROM readings WHERE ent_seq=? ORDER BY ordinal',args),
        db.execute('SELECT sense_no FROM senses WHERE ent_seq=? ORDER BY sense_no',args),
        db.execute('SELECT sense_no,lang,kind,text FROM glosses WHERE ent_seq=? ORDER BY sense_no,ordinal',args),
        db.execute("SELECT ordinal,tag,value FROM annotations WHERE ent_seq=? AND scope='sense'",args),
        qrows(db,'SELECT form,reading FROM search_pairs WHERE ent_seq=? ORDER BY form,reading',args))

def base_entries(db,ids):
    """Six bounded queries for the whole export chunk, not six per entry."""
    ids=checked_ids(ids)
    forms=batch_rows(db,'SELECT ent_seq,form FROM forms WHERE ent_seq IN ({}) ORDER BY ent_seq,ordinal',ids)
    readings=batch_rows(db,'SELECT ent_seq,reading FROM readings WHERE ent_seq IN ({}) ORDER BY ent_seq,ordinal',ids)
    senses=batch_rows(db,'SELECT ent_seq,sense_no FROM senses WHERE ent_seq IN ({}) ORDER BY ent_seq,sense_no',ids)
    gloss=batch_rows(db,"SELECT ent_seq,sense_no,lang,kind,text FROM glosses WHERE ent_seq IN ({}) AND lang IN ('eng','zho','jpn') ORDER BY ent_seq,sense_no,ordinal",ids)
    annotations=batch_rows(db,"SELECT ent_seq,ordinal,tag,value FROM annotations WHERE ent_seq IN ({}) AND scope='sense' ORDER BY ent_seq,ordinal,rowid",ids)
    pairs=batch_rows(db,'SELECT ent_seq,form,reading FROM search_pairs WHERE ent_seq IN ({}) ORDER BY ent_seq,form,reading',ids,objects=True)
    for eid in ids:
        yield assemble_entry(eid,forms.get(eid,()),readings.get(eid,()),senses.get(eid,()),gloss.get(eid,()),annotations.get(eid,()),pairs.get(eid,[]))

