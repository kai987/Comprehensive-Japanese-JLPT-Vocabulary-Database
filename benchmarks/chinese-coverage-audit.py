"""Audit the exact deployed public layer, without changing alignment policy."""
import json, os, sqlite3, sys
from pathlib import Path
from contextlib import closing
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import layer_cache as lc, chinese
root=Path(os.environ["RUNNER_TEMP"])
def sealed(name,key):
    folder=root/"catalog-layers"/name/key
    info=json.loads((folder/lc.MANIFEST).read_text())
    db=folder/lc.DB
    assert info["key"]==key and lc.fingerprint(info["identity"])==key
    assert info["database"]==lc.file_info(db)
    assert info["report_sha256"]==lc.fingerprint(info["report"])
    lc.verify_database(db,info["identity"],info["report"],219427 if name=="master" else None)
    return db,info
master,mi=sealed("master","24da71592e693d172938738545fc26ada4276b8c59f6cf32c8c9c12c386863db")
side,ci=sealed("chinese","7b7c3eebace442d734682aaab67ede6a665cbf55439337cba552051368fd5ea8")
assert ci["identity"]["master"]==mi["key"]
tomoshi=root/"vocab"/"tomoshi.db"
assert ci["identity"]["source"]==lc.file_info(tomoshi)["sha256"]
eid=1400800
with closing(sqlite3.connect(master.as_uri()+"?mode=ro",uri=True)) as m, closing(sqlite3.connect(side.as_uri()+"?mode=ro",uri=True)) as z, closing(sqlite3.connect(tomoshi.as_uri()+"?mode=ro",uri=True)) as t:
    m.row_factory=sqlite3.Row
    z.row_factory=sqlite3.Row
    t.row_factory=sqlite3.Row
    def rows(db,sql,args=()): return [dict(r) for r in db.execute(sql,args)]
    source=t.execute("SELECT e.data,z.data FROM entries e LEFT JOIN zh_defs z ON e.id=z.entry_id AND z.locale='zh-CN' WHERE e.id=?",(str(eid),)).fetchone()
    raw=json.loads(source[0]) if source else None
    zh=json.loads(source[1]) if source and source[1] else None
    sample={
      "id":eid,
      "forms":rows(m,"SELECT form FROM forms WHERE ent_seq=?",(eid,)),
      "readings":rows(m,"SELECT reading FROM readings WHERE ent_seq=?",(eid,)),
      "master_glosses":rows(m,"SELECT sense_no,lang,kind,text FROM glosses WHERE ent_seq=? AND lang IN ('eng','zho') ORDER BY sense_no,ordinal",(eid,)),
      "master_annotations":rows(m,"SELECT ordinal,tag,value FROM annotations WHERE ent_seq=? AND scope='sense' ORDER BY ordinal",(eid,)),
      "source_senses":raw.get("senses") if raw else None,
      "source_chinese":zh,
      "entry_link":rows(z,"SELECT * FROM entry_links WHERE source_id=?",(str(eid),)),
      "alignment":rows(z,"SELECT source_sense,master_sense,status,candidate_senses_json,glosses_json FROM translations WHERE source_id=? ORDER BY source_sense",(str(eid),)),
      "level":rows(z,"SELECT * FROM public_levels WHERE ent_seq=?",(eid,))
    }
    aligned={r[0] for r in z.execute("SELECT DISTINCT l.ent_seq FROM translations t JOIN entry_links l USING(source_id) WHERE t.status='aligned_candidate'")}
    native={r[0] for r in m.execute("SELECT DISTINCT ent_seq FROM glosses WHERE lang='zho' AND trim(text)<>''")}
    total=m.execute("SELECT count(*) FROM entries").fetchone()[0]
    levels={}
    for level in ("N1","N2","N3","N4","N5"):
        ids={r[0] for r in z.execute("SELECT ent_seq FROM public_levels WHERE level=?",(level,))}
        levels[level]={"entries":len(ids),"tomoshi_aligned":len(ids&aligned),"missing_tomoshi":len(ids-aligned),"any_chinese":len(ids&(aligned|native))}
    report={"snapshot":mi["identity"]["source"],"tomoshi":ci["identity"]["source"],"entries":total,"tomoshi_aligned":len(aligned),"missing_tomoshi":total-len(aligned),"jmdict_native_chinese":len(native),"any_chinese":len(aligned|native),"no_chinese":total-len(aligned|native),"levels":levels,"sense_statuses":ci["report"]["translation_statuses"]["sense_statuses"],"sample":sample}
    out=root/"chinese-audit.json";out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n");print(out.read_text())
