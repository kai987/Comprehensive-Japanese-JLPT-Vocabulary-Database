import csv
import gzip
import sqlite3
import unicodedata
from lxml import etree as ET
import tempfile
import unittest
from contextlib import closing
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
    def test_process_builder_matches_serial_at_batch_boundaries(self):
        def contents(path):
            with closing(vocab.connect(path)) as db:
                return (list(db.execute("SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name")),
                        {t:list(db.execute('SELECT * FROM '+t+' ORDER BY rowid')) for t,_ in vocab.INSERT_TABLES})
        expected=contents(self.output)
        for limit in (1,7,20000):
            other=self.root/f'process-{limit}.sqlite'
            self.assertEqual(vocab.build(self.source,other,3,batch_rows=limit,workers=2)['entries'],3)
            self.assertEqual(contents(other),expected)
        self.assertFalse(list(self.root.glob('*.sqlite.tmp*')))
    def test_process_writer_failure_preserves_existing_database(self):
        before=vocab.digest(self.output)
        bad=self.root/'bad-process.gz'
        with gzip.open(bad,'wb') as f:f.write(XML.replace('<ent_seq>3</ent_seq>','<ent_seq>1</ent_seq>').encode())
        with self.assertRaises(sqlite3.IntegrityError):
            vocab.build(bad,self.output,replace=True,batch_rows=2,workers=2)
        self.assertEqual(vocab.digest(self.output),before)
        self.assertFalse(list(self.root.glob('*.sqlite.tmp*')))
    def test_process_parser_failure_and_count_mismatch(self):
        before=vocab.digest(self.output)
        bad=self.root/'bad-parser.gz'
        with gzip.open(bad,'wb') as f:f.write(XML.replace('<re_restr>甲</re_restr>','<re_restr>無</re_restr>').encode())
        with self.assertRaisesRegex(ValueError,'invalid reading restriction'):
            vocab.build(bad,self.output,replace=True,batch_rows=2,workers=2)
        with self.assertRaisesRegex(ValueError,'entry count mismatch'):
            vocab.build(self.source,self.output,99,True,workers=2)
        self.assertEqual(vocab.digest(self.output),before)
        self.assertFalse(list(self.root.glob('*.sqlite.tmp*')))
    def test_invalid_workers(self):
        for n in (0,3,True):
            with self.assertRaisesRegex(ValueError,'workers'):
                vocab.build(self.source,self.root/'invalid.sqlite',workers=n)
        self.assertFalse((self.root/'invalid.sqlite').exists())
    def test_complete_entry_group_fast_path_preserves_batch_boundaries(self):
        class RecordingBatch(vocab.InsertBatch):
            def __init__(self,limit):
                super().__init__(None,limit);self.recorded=[]
            def flush(self):
                if self.size:
                    self.recorded.append(tuple(tuple(rows) for rows in self.buffers))
                    self.buffers=[[] for _ in vocab.INSERT_SQL];self.size=0
        groups=[[(i,j) for j in range(i%4)] for i in range(2,10)]
        for limit in (1,2,7,20,100):
            old=RecordingBatch(limit);new=RecordingBatch(limit)
            for _ in range(5):
                old.execute(vocab.INSERT_SQL[0],('key','value'));new.execute(vocab.INSERT_SQL[0],('key','value'))
                for sql,rows in zip(vocab.INSERT_SQL[2:],groups):old.executemany(sql,rows)
                new.add_entry_groups(groups)
            old.flush();new.flush()
            self.assertEqual(old.recorded,new.recorded)
            self.assertTrue(all(sum(map(len,b))<=limit for b in new.recorded))
    def test_interleaved_gloss_xref_annotations_and_reading_restrictions(self):
        xml=XML.replace('<pos>&n;</pos><stagk>甲</stagk><xref type="see" seq="2" sno="1">丙</xref><gloss>one</gloss><gloss xml:lang="ger">eins</gloss>', '<pos>&n;</pos><gloss>one<i>nested</i>tail</gloss><stagk>甲</stagk><xref type="see" seq="2" sno="1">丙</xref><misc z="1" a="2">note</misc><gloss xml:lang="ger">eins</gloss><xref seq="3">甲</xref><field>field</field><example>ignored</example>')
        xml=xml.replace('<re_restr>甲</re_restr>','<re_pri>ichi1</re_pri><re_restr>甲</re_restr><re_inf>&n;</re_inf>')
        source=self.root/'mixed.gz'
        with gzip.open(source,'wb') as stream:stream.write(xml.encode())
        for workers in (1,2):
            path=self.root/f'mixed-{workers}.sqlite'
            vocab.build(source,path,3,batch_rows=7,workers=workers)
            with closing(vocab.connect(path)) as db:
                self.assertEqual(db.execute('SELECT ordinal,lang,text FROM glosses WHERE ent_seq=1 ORDER BY ordinal').fetchall(),[(1,'eng','onenestedtail'),(2,'ger','eins')])
                self.assertEqual(db.execute('SELECT ordinal,target_seq FROM xrefs WHERE ent_seq=1 ORDER BY ordinal').fetchall(),[(1,'2'),(2,'3')])
                self.assertEqual(db.execute("SELECT tag,value FROM annotations WHERE ent_seq=1 AND scope='reading' AND ordinal=1 ORDER BY rowid").fetchall(),[('re_pri','ichi1'),('re_restr','甲'),('re_inf','&n;')])
                self.assertEqual(db.execute("SELECT tag,value FROM annotations WHERE ent_seq=1 AND scope='sense' ORDER BY rowid").fetchall(),[('pos','&n;'),('stagk','甲'),('misc','note'),('field','field')])
                self.assertEqual(db.execute("SELECT attrs_json FROM annotations WHERE tag='misc'").fetchone()[0],'{"a": "2", "z": "1"}')
                self.assertEqual(vocab.lookup(db,'乙','こう'),[])
    def test_cached_normalization_matches_old_algorithm(self):
        for text in (' ｶﾒﾗ ','ガッツ','𠮷','ヴヷヶ','は\u3099','漢字ABC','\u3000',''):
            expected=''.join(chr(ord(c)-96) if 'ァ'<=c<='ヶ' else c for c in unicodedata.normalize('NFKC',text.strip()))
            self.assertEqual(vocab.norm(text),expected)
        self.assertLessEqual(vocab.norm.cache_info().currsize,8192)
    def test_fast_text_preserves_entities_nested_text_and_attributes(self):
        root=ET.fromstring(b'<!DOCTYPE x [<!ENTITY n "noun">]><x><a>&n;</a><b>one<i>two</i>three</b><c z="1" a="2"/><d>plain</d></x>',parser=ET.XMLParser(resolve_entities=False,no_network=True))
        for x in root:
            self.assertEqual(vocab.text_content(x),''.join(x.itertext()))
        self.assertEqual(vocab.annotation_row(1,'sense',1,root[0])[4],'&n;')
        self.assertEqual(vocab.annotation_row(1,'sense',1,root[2])[5],'{"a": "2", "z": "1"}')
    def test_filtered_parser_rejects_nested_or_wrong_root(self):
        for xml in (XML.replace('<JMdict version="1.10" created="2000-01-01">','<wrong><JMdict version="1.10" created="2000-01-01">').replace('</JMdict>','</JMdict></wrong>'), '<wrong/>'):
            bad=self.root/'root.gz'
            with gzip.open(bad,'wb') as f:f.write(xml.encode())
            with self.assertRaises(ValueError):vocab.build(bad,self.root/'wrong.sqlite')
            self.assertFalse((self.root/'wrong.sqlite').exists())
    def test_coverage(self):
        sample=self.root/'sample.csv'
        with sample.open('w',encoding='utf-8',newline='') as f:
            w=csv.writer(f); w.writerow(['word_id','lemma','reading_hiragana','sample_A','sample_B','sample_C']); w.writerows([['a','甲','こう',1,1,1],['b','乙','こう',0,1,1]])
        with vocab.connect(self.output) as db:
            r=vocab.coverage(db,sample)
        self.assertEqual(r['groups']['C'],{'total':2,'matched':1,'ambiguous':1})
        self.assertEqual(r['missing_ids'],['b'])

if __name__=='__main__': unittest.main()
