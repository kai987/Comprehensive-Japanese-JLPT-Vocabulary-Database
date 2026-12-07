import csv, io, json, sqlite3, tempfile, unittest, zipfile
from contextlib import closing
from pathlib import Path
from scripts import priority as p, frequencies as f, exams as e

def event(session='2026-07',role='direct',evidence='catalog_inferred',review=None,flag='',q=1):
    return dict(session=session,question=q,role=role,evidence_class=evidence,review_flag=flag,review=review)

def proxy(pmw=None): return dict(unit='LUW' if pmw is not None else None,pmw=pmw,candidate_count=int(pmw is not None))

class PriorityTests(unittest.TestCase):
    def test_evidence_weights_and_tiers(self):
        self.assertEqual(p.calculate([event()],[],proxy(),'2026-07')[0],'P')
        self.assertEqual(p.calculate([event(review='verified')],[],proxy(),'2026-07')[0],'A')
        self.assertEqual(p.calculate([event(review='verified'),event('2025-12',review='verified')],[],proxy(),'2026-07')[0],'S')
        self.assertEqual(p.calculate([event(role='correct',review='verified')],[],proxy(),'2026-07')[0],'B')
        self.assertEqual(p.calculate([event(review='rejected')],[],proxy(),'2026-07')[1],0)
        self.assertEqual(p.event_weight(event(flag='需原题确认')),0.25)
    def test_no_double_count_and_future_exclusion(self):
        ev=[event('2024-12'),event('2024-12','correct'),event('2026-07',review='verified')]
        tier,score,features=p.calculate(ev,[],proxy(),'2024-12')
        self.assertEqual(tier,'P'); self.assertEqual(features['direct_records'],1); self.assertEqual(features['option_records'],0); self.assertEqual(features['verified_direct'],0)
        self.assertEqual(score,p.calculate(ev[:1],[],proxy(),'2024-12')[1])
    def test_missing_frequency_and_independent_tags(self):
        tags=[{'source':'Tomoshi','level':'N1'},{'source':'JEV','level':'5.上級前半'}]
        tier,score,features=p.calculate([],tags,proxy(),'2026-07'); self.assertEqual(tier,'D'); self.assertEqual(score,10); self.assertIsNone(features['frequency_proxy']['pmw'])
        self.assertEqual(p.calculate([],tags,proxy(1),'2026-07')[0],'C')
    def test_tomoshi_reading_restrictions(self):
        d={'kanji':[{'text':'甲'},{'text':'乙'}],'kana':[{'text':'こう','restricted_to':['甲']},{'text':'おつ','restricted_to':['乙']}]}
        self.assertEqual(p.tomoshi_pairs(d),{('甲','こう'),('乙','おつ'),('こう','こう'),('おつ','おつ')})
    def test_integration_and_snapshot_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); m=root/'m.sqlite'; ex=root/'e.sqlite'; fr=root/'f.sqlite'; t=root/'t.sqlite'; j=root/'j.zip'; s=root/'s.csv'; o=root/'o.sqlite'
            with closing(sqlite3.connect(m)) as db:
                db.executescript("CREATE TABLE metadata(key,value); INSERT INTO metadata VALUES('sha256','master'); CREATE TABLE search_pairs(ent_seq,form,reading,form_key,reading_key); INSERT INTO search_pairs VALUES(1,'甲','こう','甲','こう'),(2,'甲','こう','甲','こう'),(3,'乙','おつ','乙','おつ');")
            with closing(sqlite3.connect(ex)) as db:
                db.executescript(e.DDL); db.execute("INSERT INTO metadata VALUES('master_source_sha256','master')"); db.execute("INSERT INTO words VALUES('w','乙','おつ','名词','否',1,1,1,'{}')"); db.execute("INSERT INTO candidates VALUES('w',3)"); db.execute("INSERT INTO sessions VALUES('2026-07',1,1,0,0,'{}')"); db.execute("INSERT INTO events VALUES(1,'w','2026-07',1,0,'direct','A','catalog','catalog_inferred','https://example.invalid','','{}')"); db.commit()
            with closing(sqlite3.connect(fr)) as db:
                db.executescript(f.DDL); db.execute("INSERT INTO sources VALUES('LUW','x','x','[]',1,10,0)"); db.execute(f.INSERT,('LUW',1,'オツ','乙','名詞','','和',10,2.0,'乙','おつ','')); db.commit()
            with closing(sqlite3.connect(t)) as db:
                db.executescript("CREATE TABLE table_licenses(table_name,license,attribution); INSERT INTO table_licenses VALUES('vocab_jlpt','test','test'); CREATE TABLE vocab_jlpt(entry_id,level,source); INSERT INTO vocab_jlpt VALUES('1','N1','test'),('99','N2','test'); CREATE TABLE entries(id,data);")
                for eid in ('1','99'): db.execute('INSERT INTO entries VALUES(?,?)',(eid,json.dumps({'id':eid,'kanji':[{'text':'甲'}],'kana':[{'text':'こう'}]})))
                db.commit()
            with zipfile.ZipFile(j,'w') as z: z.writestr('goi1.1.csv','No,標準的な表記,読み,語彙の難易度,品詞1\n1,甲,コウ,5.上級前半,名詞\n2,乙,オツ,6.上級後半,名詞\n'.encode('cp932'))
            s.write_text('rank,word,reading,meaning_en\n1,乙,おつ,test\n2,丙,へい,test\n',encoding='utf-8')
            r=p.build(m,ex,fr,t,j,s,o); self.assertEqual(r['source_rows'],{'JEV':2,'Shikken':2,'Tomoshi':2}); self.assertEqual(r['priorities'],{'dictionary':2,'exam':1})
            with closing(p.ro(o)) as db:
                self.assertEqual(db.execute("SELECT method FROM level_records WHERE source='Tomoshi' AND source_id='99'").fetchone()[0],'id_conflict')
                self.assertIsNone(db.execute("SELECT resolved_ent_seq FROM level_records WHERE source='JEV' AND source_id='1'").fetchone()[0]); self.assertEqual(db.execute("SELECT tier FROM priorities WHERE kind='exam'").fetchone()[0],'P')
            self.assertEqual(r['holdout']['unique_target'],1); self.assertEqual(r['holdout']['eligible_target'],1)
            before=p.digest(o)
            with closing(sqlite3.connect(ex)) as db: db.execute("UPDATE metadata SET value='wrong'"); db.commit()
            with self.assertRaises(ValueError): p.build(m,ex,fr,t,j,s,o,True)
            self.assertEqual(before,p.digest(o))

if __name__=='__main__': unittest.main()
