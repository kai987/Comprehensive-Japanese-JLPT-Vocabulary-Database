import copy
import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from benchmarks.chinese_correction_audit import CorrectionAudit,compare_public,encode,file_info
from scripts import chinese as chinese,chinese_corrections as production


def fingerprint(db):
    schema=[list(row) for row in db.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type,name")]
    tables={}
    for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
        tables[name]=[list(row) for row in db.execute('SELECT * FROM "'+name+'" ORDER BY rowid')]
    return hashlib.sha256(encode({'schema':schema,'tables':tables})).hexdigest()


class IndependentCorrectionAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.source=self.root/'tomoshi.sqlite';self.registry=self.root/'corrections.json'
        self.master=sqlite3.connect(':memory:');self.addCleanup(self.master.close)
        self.master.executescript("""CREATE TABLE search_pairs(ent_seq,form,reading);
          CREATE TABLE entity_codes(code,description);INSERT INTO entity_codes VALUES('n','noun');
          CREATE TABLE annotations(ent_seq,scope,ordinal,tag,value);
          CREATE TABLE senses(ent_seq,sense_no);CREATE TABLE glosses(ent_seq,sense_no,kind,text,lang);""")
        self.records=[]
        with closing(sqlite3.connect(self.source)) as source:
            source.executescript('CREATE TABLE entries(id TEXT PRIMARY KEY,data);CREATE TABLE zh_defs(entry_id,locale,data);')
            for eid in range(1,6):
                data={'id':str(eid),'kanji':[{'text':'語'+str(eid)}],'kana':[{'text':'ご'+str(eid)}],
                      'senses':[{'pos':['noun'],'glosses':[{'lang':'eng','text':'word '+str(eid)}],'notes':'usage'}]}
                translation={'glosses':[{'text':'原文'+str(eid)}],'notes':'原说明'}
                source.execute('INSERT INTO entries VALUES(?,?)',(str(eid),json.dumps(data)))
                source.execute("INSERT INTO zh_defs VALUES(?,'zh-CN',?)",(str(eid),json.dumps({'senses':{'0':translation}})))
                self.master.execute('INSERT INTO search_pairs VALUES(?,?,?)',(eid,'語'+str(eid),'別' if eid==5 else 'ご'+str(eid)))
                self.master.execute('INSERT INTO senses VALUES(?,1)',(eid,))
                self.master.execute("INSERT INTO annotations VALUES(?,'sense',1,'pos','&n;')",(eid,))
                self.master.execute("INSERT INTO glosses VALUES(?,1,NULL,?,'eng')",(eid,'different' if eid==2 else 'word '+str(eid)))
                if eid!=3:self.records.append({'id':eid,'sourceSense':0,'sourceHash':production.source_hash(data,0,translation),
                       'glosses':['修订'+str(eid)],'reason':'词义修正','method':'ai_assisted','reviewStatus':'unreviewed'})
            source.commit()
        next(row for row in self.records if row['id']==4)['sourceHash']='a'*64
        self.records.append({**self.records[0],'id':99})
        self.registry.write_text(json.dumps(self.records,ensure_ascii=False),encoding='utf-8')
        self.old=self.build([]);self.new=self.build(self.records)
        self.old.execute('DROP TABLE correction_audit');self.old.commit()

    def build(self,records):
        db=sqlite3.connect(':memory:');self.addCleanup(db.close);db.executescript(chinese.DDL)
        with closing(sqlite3.connect(self.source)) as source:
            chinese.import_translations(db,self.master,source,correction_rows=records)
        db.commit();return db

    def auditor(self):return CorrectionAudit(self.source,self.registry)

    def test_independent_proof_restores_only_registered_changes_without_mutating_evidence(self):
        actual=fingerprint(self.new)
        with patch.object(production,'source_hash',side_effect=AssertionError('must not use production hash')):
            normalized,proof=self.auditor().verify_sidecar(self.new,fingerprint)
        self.assertEqual(normalized,fingerprint(self.old));self.assertNotEqual(normalized,actual)
        self.assertEqual(fingerprint(self.new),actual)
        self.assertEqual(proof['statuses'],{'applied':2,'identity_unresolved':1,'missing_source':1,'stale_source':1})
        self.assertEqual(proof['applied_keys'],[[1,0],[2,0]])

    def test_sidecar_tampering_is_rejected_or_remains_in_the_comparison_fingerprint(self):
        bad=[("UPDATE correction_audit SET reason='changed' WHERE source_id='1'",()),
             ("UPDATE correction_audit SET actual_hash='changed' WHERE source_id='1'",()),
             ("UPDATE translations SET source_json='{}' WHERE source_id='1'",()),
             ("UPDATE translations SET glosses_json='[]' WHERE source_id='1'",()),
             ("UPDATE translations SET review_status='reviewed' WHERE source_id='1'",()),
             ("UPDATE translations SET review_status='ai_revised_unreviewed' WHERE source_id='3'",()),
             ('CREATE INDEX unexpected_audit_index ON correction_audit(reason)',()),
             ("DELETE FROM translations WHERE source_id='1'",())]
        for sql,args in bad:
            with self.subTest(sql=sql),closing(sqlite3.connect(':memory:')) as db:
                self.new.backup(db);db.execute(sql,args);db.commit()
                with self.assertRaises(ValueError):self.auditor().verify_sidecar(db,fingerprint)
        for sql in ("UPDATE translations SET glosses_json='[]' WHERE source_id='3'",'CREATE TABLE unauthorized(value TEXT)'):
            with self.subTest(sql=sql),closing(sqlite3.connect(':memory:')) as db:
                self.new.backup(db);db.execute(sql);db.commit()
                normalized,_=self.auditor().verify_sidecar(db,fingerprint)
                self.assertNotEqual(normalized,fingerprint(self.old))
        with closing(sqlite3.connect(self.source)) as source:
            data=json.loads(source.execute("SELECT data FROM entries WHERE id='1'").fetchone()[0])
            data['senses'][0]['notes']='upstream sense changed'
            source.execute("UPDATE entries SET data=? WHERE id='1'",(json.dumps(data),));source.commit()
        with self.assertRaises(ValueError):self.auditor().verify_sidecar(self.new,fingerprint)

    def seal(self,root):
        files={p.relative_to(root).as_posix():file_info(p) for p in sorted(root.rglob('*')) if p.is_file() and p.name!='catalog-integrity.json'}
        (root/'catalog-integrity.json').write_bytes(encode({'files':files}))
        return files

    def public(self,db,label):
        root=self.root/label;version=label+'-version';(root/version/'entries').mkdir(parents=True)
        refs=[]
        for eid in range(1,6):
            translations=[]
            for no,status,master,raw,review in db.execute('SELECT source_sense,status,master_sense,glosses_json,review_status FROM translations WHERE source_id=?',(str(eid),)):
                if status=='aligned_candidate':
                    translations.append({'master_sense':master,'review_status':review,'source_id':str(eid),'source_sense':no,'glosses':json.loads(raw)})
                elif status in ('unmatched','ambiguous','restricted_review'):
                    ref={'sourceSense':no,'status':status,'glosses':[g['text'] for g in json.loads(raw)]}
                    if review=='ai_revised_unreviewed':ref['reviewStatus']=review
                    refs.append({'id':eid,'references':[ref]})
            row={'id':eid,'forms':['語'+str(eid)],'readings':['ご'+str(eid)],'senses':[{'id':1,'text':'word '+str(eid)}],'translations':translations}
            (root/version/'entries'/f'{eid}.json').write_bytes(encode([row]))
        (root/version/'chinese-references.json').write_bytes(encode(refs))
        (root/version/'index.json').write_bytes(encode({'untouched':'index'}))
        (root/'manifest.json').write_bytes(encode({'version':version,'entries':5,'chineseReferenceCount':1,'snapshot':'frozen'}))
        self.seal(root);return root,version

    def test_public_only_comparison_works_without_master_and_keeps_real_bytes(self):
        old,_=self.public(self.old,'before');new,_=self.public(self.new,'after')
        actual=copy.deepcopy(json.loads((new/'catalog-integrity.json').read_text()))
        with patch.object(production,'source_hash',side_effect=AssertionError('must remain independent')):
            report=compare_public(old,new,self.source,self.registry)
        self.assertTrue(report['equivalent_after_verified_reversal'])
        self.assertEqual(report['applied_keys'],[[1,0],[2,0]])
        self.assertEqual(report['restored_keys'],[[1,0],[2,0]])
        self.assertEqual(report['files_compared'],7)
        self.assertEqual(json.loads((new/'catalog-integrity.json').read_text()),actual)

    def test_public_tampering_cannot_hide_in_registered_or_unregistered_records(self):
        old,_=self.public(self.old,'before')
        cases=['wrong_translation','wrong_reference','wrong_source_identity','unregistered_translation',
               'unregistered_field','unregistered_reference_field','missing_review_status','extra_file','manifest_count']
        for case in cases:
            with self.subTest(case=case):
                new,version=self.public(self.new,'after-'+case)
                if case in ('wrong_translation','wrong_source_identity','unregistered_translation','unregistered_field'):
                    eid=3 if case=='unregistered_translation' else 1
                    path=new/version/'entries'/f'{eid}.json';rows=json.loads(path.read_text())
                    if case=='unregistered_field':rows[0]['forms'].append('別')
                    elif case=='wrong_source_identity':rows[0]['translations'][0]['source_id']='123'
                    else:rows[0]['translations'][0]['glosses']=[{'text':'未登记变动'}]
                    path.write_bytes(encode(rows))
                elif case in ('wrong_reference','unregistered_reference_field','missing_review_status'):
                    path=new/version/'chinese-references.json';rows=json.loads(path.read_text());ref=rows[0]['references'][0]
                    if case=='wrong_reference':ref['glosses']=['未登记变动']
                    elif case=='missing_review_status':del ref['reviewStatus']
                    else:ref['extra']='未登记变动'
                    path.write_bytes(encode(rows))
                elif case=='extra_file':(new/version/'extra.json').write_text('{}')
                else:
                    path=new/'manifest.json';manifest=json.loads(path.read_text());manifest['entries']=6;path.write_bytes(encode(manifest))
                self.seal(new)
                with self.assertRaises(ValueError):compare_public(old,new,self.source,self.registry)


if __name__=='__main__':unittest.main()
