import copy
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from scripts import chinese as c, chinese_corrections as corrections, layer_cache as lc


def source(eid=1):
    return {'id':str(eid),'kanji':[{'text':'語'+str(eid)}],
            'kana':[{'text':'ご'+str(eid)}],
            'senses':[{'pos':['noun'],'glosses':[{'lang':'eng','text':'word'}],
                       'field':[],'misc':[],'notes':'a usage qualifier'}]}


def record(data=None,translation=None):
    data=source() if data is None else data
    translation={'glosses':[{'text':'原文'}],'notes':'原说明'} if translation is None else translation
    return {'id':int(data['id']),'sourceSense':0,
            'sourceHash':corrections.source_hash(data,0,translation),
            'glosses':['修订释义'],'reason':'修正词义，保留来源',
            'method':'ai_assisted','reviewStatus':'unreviewed'}


class ChineseCorrectionTests(unittest.TestCase):
    def test_source_binding_includes_identity_qualifiers_and_original_translation(self):
        data=source();translation={'glosses':[{'text':'原文'}],'notes':'原说明'}
        revision=record(data,translation)
        original=copy.deepcopy((data,translation))
        applied=corrections.CorrectionSet([revision])
        self.assertEqual(applied.apply(data,0,translation,True),
                         ([{'text':'修订释义'}],'ai_revised_unreviewed'))
        self.assertEqual(applied.finish()[0][2],'applied')
        self.assertEqual((data,translation),original)
        changed=[]
        for field,value in [('kanji',[{'text':'別'}]),('kana',[{'text':'べつ'}])]:
            entry=copy.deepcopy(data);entry[field]=value;changed.append((entry,translation))
        for field,value in [('notes','a different qualifier'),('pos',['verb']),
                            ('glosses',[{'lang':'eng','text':'another meaning'}])]:
            entry=copy.deepcopy(data);entry['senses'][0][field]=value;changed.append((entry,translation))
        changed.extend([(data,{'glosses':[{'text':'上游新版译文'}],'notes':'原说明'}),
                        (data,{'glosses':[{'text':'原文'}],'notes':'上游新版说明'})])
        for entry,tr in changed:
            with self.subTest(entry=entry,translation=tr):
                stale=corrections.CorrectionSet([revision])
                self.assertEqual(stale.apply(entry,0,tr,True),(tr['glosses'],'source_unreviewed'))
                audit=stale.finish()[0]
                self.assertEqual(audit[2],'stale_source');self.assertNotEqual(audit[3],audit[4])
        unlinked=corrections.CorrectionSet([revision])
        self.assertEqual(unlinked.apply(data,0,translation,False),(translation['glosses'],'source_unreviewed'))
        self.assertEqual(unlinked.finish()[0][2],'identity_unresolved')
        missing=corrections.CorrectionSet([revision])
        self.assertEqual(missing.finish()[0][2],'missing_source')
        self.assertIsNone(missing.finish()[0][4])

    def test_strict_records_and_no_false_human_review(self):
        valid=record()
        for key,value in [('id',True),('sourceSense',-1),('sourceSense',False),
                          ('sourceHash','x'*64),('glosses',[]),('glosses',[' ']),
                          ('glosses','译文'),('reason',' '),('method','human'),('reviewStatus','reviewed')]:
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):
                corrections.validate([{**valid,key:value}])
        for rows in ({},[valid,valid],[{**valid,'extra':'unsupported'}]):
            with self.assertRaises(ValueError):corrections.validate(rows)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'corrections.json';path.write_text(json.dumps([valid]),encoding='utf-8')
            self.assertEqual(corrections.load(path),[valid])

    def test_import_preserves_source_and_batch_equivalence_and_records_stale_entries(self):
        with closing(sqlite3.connect(':memory:')) as master,closing(sqlite3.connect(':memory:')) as upstream:
            master.executescript("""CREATE TABLE search_pairs(ent_seq,form,reading);
              CREATE TABLE entity_codes(code,description);INSERT INTO entity_codes VALUES('n','noun');
              CREATE TABLE annotations(ent_seq,scope,ordinal,tag,value);
              CREATE TABLE senses(ent_seq,sense_no);CREATE TABLE glosses(ent_seq,sense_no,kind,text,lang);""")
            upstream.executescript('CREATE TABLE entries(id TEXT,data);CREATE TABLE zh_defs(entry_id,locale,data);')
            revisions=[];sources={};translations={}
            for eid in range(1,270):
                data=source(eid);translation={'glosses':[{'text':'原文'}],'notes':'原说明'}
                sources[eid]=data;translations[eid]=translation
                master.execute('INSERT INTO search_pairs VALUES(?,?,?)',(eid,'語'+str(eid),'別读音' if eid==3 else 'ご'+str(eid)))
                master.execute('INSERT INTO senses VALUES(?,1)',(eid,))
                master.execute("INSERT INTO annotations VALUES(?,'sense',1,'pos','&n;')",(eid,))
                master.execute("INSERT INTO glosses VALUES(?,1,NULL,?,'eng')",(eid,'different meaning' if eid==2 else 'word'))
                upstream.execute('INSERT INTO entries VALUES(?,?)',(str(eid),json.dumps(data)))
                upstream.execute("INSERT INTO zh_defs VALUES(?,'zh-CN',?)",(str(eid),json.dumps({'senses':{'0':translation}})))
                if eid in (1,2,3,4,268):revisions.append(record(data,translation))
            revisions[3]['sourceHash']='a'*64
            revisions.append(record(source(999)))
            upstream_before=list(upstream.iterdump());results=[]
            for size in (1,17,256):
                with closing(sqlite3.connect(':memory:')) as db:
                    db.executescript(c.DDL)
                    report=c.import_translations(db,master,upstream,batch_entries=size,correction_rows=revisions)
                    results.append((report,list(db.execute('SELECT * FROM translations ORDER BY source_id,source_sense')),
                                    list(db.execute('SELECT * FROM correction_audit ORDER BY source_id,source_sense'))))
                    self.assertEqual(corrections.summary(db),{'applied':3,'identity_unresolved':1,'missing_source':1,'stale_source':1})
                    aligned=c.lookup(db,1)['translations'][0]
                    self.assertEqual(aligned['glosses'],[{'text':'修订释义'}])
                    self.assertEqual(aligned['review_status'],'ai_revised_unreviewed')
                    self.assertEqual(c.lookup_many(db,(1,))[1]['translations'],[aligned])
                    raw=db.execute("SELECT source_json FROM translations WHERE source_id='1'").fetchone()[0]
                    self.assertEqual(json.loads(raw),translations[1])
                    self.assertEqual(tuple(db.execute("SELECT status,review_status FROM translations WHERE source_id='2'").fetchone()),('unmatched','ai_revised_unreviewed'))
                    for eid in (3,4):
                        row=db.execute('SELECT glosses_json,review_status FROM translations WHERE source_id=?',(str(eid),)).fetchone()
                        self.assertEqual((json.loads(row[0]),row[1]),([{'text':'原文'}],'source_unreviewed'))
            self.assertEqual(results[0],results[1]);self.assertEqual(results[0],results[2])
            self.assertEqual(list(upstream.iterdump()),upstream_before)

    def test_chinese_layer_identity_tracks_correction_data_and_module(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in ('JMdict_NG.gz','JMdict_e_NG_examp.gz','tomoshi.db'):(root/name).write_bytes(name.encode())
            baseline=lc.identities(root,root/'tomoshi.db')
            digest=lc.vocab.digest
            for changed in ('chinese-corrections.json','chinese_corrections.py'):
                def altered(path):
                    return 'a'*64 if Path(path).name==changed else digest(path)
                with patch.object(lc.vocab,'digest',side_effect=altered):
                    updated=lc.identities(root,root/'tomoshi.db')
                self.assertEqual(baseline['master'],updated['master'])
                self.assertEqual(baseline['examples'],updated['examples'])
                self.assertNotEqual(lc.fingerprint(baseline['chinese']),lc.fingerprint(updated['chinese']))


if __name__=='__main__':unittest.main()
