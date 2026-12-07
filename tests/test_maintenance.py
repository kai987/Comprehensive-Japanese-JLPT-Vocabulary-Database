import csv,sqlite3,tempfile,unittest
from pathlib import Path
from contextlib import closing
from scripts.maintenance import compare,migrate_reviews

class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
    def dictionary(self,name,rows,date='2026-01-01'):
        p=self.root/name
        with closing(sqlite3.connect(p)) as d:
            d.executescript('CREATE TABLE metadata(key,value);CREATE TABLE entries(ent_seq INTEGER PRIMARY KEY,raw_xml TEXT);CREATE TABLE search_pairs(ent_seq,form_key,reading_key);')
            d.executemany('INSERT INTO metadata VALUES(?,?)',[('created',date),('xml_version','1.10')]);d.executemany('INSERT INTO entries VALUES(?,?)',[(r[0],r[3]) for r in rows]);d.executemany('INSERT INTO search_pairs VALUES(?,?,?)',[r[:3] for r in rows]);d.commit()
        return p
    def exams(self,name,eid,review=False,evidence='same'):
        p=self.root/name
        with closing(sqlite3.connect(p)) as d:
            d.executescript('CREATE TABLE words(word_id,lemma,reading,pos,suru);CREATE TABLE events(id INTEGER PRIMARY KEY,word_id,session,question,option_no,role,evidence,evidence_class,source_url,review_flag);CREATE TABLE event_reviews(event_id INTEGER PRIMARY KEY REFERENCES events(id),status,evidence_url,note,reviewed_at);')
            d.execute("INSERT INTO words VALUES('w','甲','こう','n','否')");d.execute("INSERT INTO events VALUES(?,'w','2026-07',1,0,'direct',?,'reported','https://example.invalid','')",(eid,evidence))
            if review:d.execute("INSERT INTO event_reviews VALUES(?,'verified','https://example.invalid','checked','2026-12-01')",(eid,))
            d.commit()
        return p
    def test_compare_and_sample_guard(self):
        old=self.dictionary('old',[(1,'甲','こう','one'),(2,'乙','おつ','two')]);new=self.dictionary('new',[(1,'甲','こう','changed'),(3,'丙','へい','three')]);s=self.root/'sample.csv'
        s.write_text('word_id,lemma,reading_hiragana,sample_A,sample_B,sample_C\na,乙,おつ,1,1,1\n',encoding='utf-8')
        r=compare(old,new,s);self.assertEqual(r['counts'],{'old':2,'new':2,'added':1,'removed':1,'changed':1,'unchanged':0});self.assertFalse(r['safe_to_consider']);self.assertEqual(r['sample']['lost_word_ids'],['a']);self.assertTrue(compare(old,old,s)['safe_to_consider'])
    def test_migration_copies_to_new_file(self):
        a=self.exams('a',1,True);b=self.exams('b',7);o=self.root/'out';r=migrate_reviews(a,b,o);self.assertTrue(r['output_created']);self.assertEqual(r['migrated'],1)
        with closing(sqlite3.connect(o)) as d:self.assertEqual(d.execute('SELECT event_id,status FROM event_reviews').fetchone(),(7,'verified'))
        with closing(sqlite3.connect(b)) as d:self.assertEqual(d.execute('SELECT count(*) FROM event_reviews').fetchone()[0],0)
    def test_migration_conflict_blocks_output(self):
        a=self.exams('a',1,True);b=self.exams('b',7,evidence='changed');o=self.root/'out';r=migrate_reviews(a,b,o);self.assertFalse(r['output_created']);self.assertFalse(o.exists());self.assertEqual(len(r['conflicts']),1)

if __name__=='__main__':unittest.main()
