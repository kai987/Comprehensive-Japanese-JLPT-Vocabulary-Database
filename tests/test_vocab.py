import csv
import gzip
import sqlite3
import tempfile
import unittest
from pathlib import Path
from scripts import vocab

XML = '''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE JMdict [<!ENTITY n "noun">]>
<JMdict version="1.10" created="2000-01-01">
<entry><ent_seq>1</ent_seq><k_ele><keb>甲</keb></k_ele><k_ele><keb>乙</keb></k_ele><r_ele><reb>こう</reb><re_restr>甲</re_restr></r_ele><r_ele><reb>おつ</reb><re_restr>乙</re_restr></r_ele><r_ele><reb>カナ</reb><re_nokanji/></r_ele><sense><pos>&n;</pos><stagk>甲</stagk><xref type="see" seq="2" sno="1">丙</xref><gloss>one</gloss><gloss xml:lang="ger">eins</gloss></sense></entry>
<entry><ent_seq>2</ent_seq><k_ele><keb>丙</keb></k_ele><r_ele><reb>へい</reb></r_ele><sense><gloss>two</gloss></sense></entry>
<entry><ent_seq>3</ent_seq><k_ele><keb>甲</keb></k_ele><r_ele><reb>こう</reb></r_ele><sense><gloss>another</gloss></sense></entry>
</JMdict>'''

class TestVocabulary(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name); self.source=self.root/'source.gz'; self.output=self.root/'db.sqlite'
        with gzip.open(self.source,'wb') as f: f.write(XML.encode())
        self.assertEqual(vocab.build(self.source,self.output,3)['entries'],3)
    def test_lookup_restrictions_and_ambiguity(self):
        with vocab.connect(self.output) as db:
            self.assertEqual(vocab.lookup(db,'甲','こう'),[1,3])
            self.assertEqual(vocab.lookup(db,'乙','こう'),[])
            self.assertEqual(vocab.lookup(db,'甲','カナ'),[])
            self.assertEqual(vocab.lookup(db,'かな'),[1])
            self.assertEqual(vocab.lookup(db,'乙','おつ'),[1])
    def test_preservation(self):
        with vocab.connect(self.output) as db:
            self.assertEqual(db.execute("SELECT value FROM annotations WHERE tag='pos'").fetchone()[0],'&n;')
            self.assertEqual(db.execute('SELECT description FROM entity_codes WHERE code=?',('n',)).fetchone()[0],'noun')
            self.assertEqual(db.execute('SELECT target_seq,target_sense FROM xrefs').fetchone(),('2','1'))
            self.assertEqual([x['language'] for x in vocab.entry(db,1)['glosses']],['eng','ger'])
    def test_failed_rebuild_preserves_existing_database(self):
        before=vocab.digest(self.output)
        with self.assertRaises(ValueError): vocab.build(self.source,self.output,99,True)
        self.assertEqual(vocab.digest(self.output),before)
    def test_batch_boundaries_preserve_all_rows_and_schema(self):
        def contents(path):
            with vocab.connect(path) as db:
                return ([tuple(r) for r in db.execute("SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name")],
                        {t:list(db.execute('SELECT * FROM '+t+' ORDER BY rowid')) for t,_ in vocab.INSERT_TABLES})
        expected=contents(self.output)
        for limit in (1,2,7,1000):
            other=self.root/f'batch-{limit}.sqlite'
            vocab.build(self.source,other,3,batch_rows=limit)
            self.assertEqual(contents(other),expected)
    def test_failure_after_flushing_keeps_previous_db(self):
        before=vocab.digest(self.output)
        bad=self.root/'bad.gz'
        with gzip.open(bad,'wb') as f:f.write(XML.replace('<ent_seq>3</ent_seq>','<ent_seq>1</ent_seq>').encode())
        with self.assertRaises(sqlite3.IntegrityError):vocab.build(bad,self.output,replace=True,batch_rows=2)
        self.assertEqual(vocab.digest(self.output),before)
        self.assertFalse(list(self.root.glob('*.sqlite.tmp')))
    def test_invalid_batch_limit(self):
        for limit in (0,-1,True,1.5):
            with self.assertRaises(ValueError):vocab.build(self.source,self.root/'invalid.sqlite',batch_rows=limit)
        self.assertFalse((self.root/'invalid.sqlite').exists())
    def test_coverage(self):
        sample=self.root/'sample.csv'
        with sample.open('w',encoding='utf-8',newline='') as f:
            w=csv.writer(f); w.writerow(['word_id','lemma','reading_hiragana','sample_A','sample_B','sample_C']); w.writerows([['a','甲','こう',1,1,1],['b','乙','こう',0,1,1]])
        with vocab.connect(self.output) as db:
            r=vocab.coverage(db,sample)
        self.assertEqual(r['groups']['C'],{'total':2,'matched':1,'ambiguous':1})
        self.assertEqual(r['missing_ids'],['b'])

if __name__=='__main__': unittest.main()
