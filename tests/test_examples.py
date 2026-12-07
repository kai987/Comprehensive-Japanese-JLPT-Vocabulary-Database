import gzip
import tempfile
import unittest
from pathlib import Path
from scripts import vocab, examples

MASTER='''<?xml version="1.0" encoding="UTF-8"?>
<JMdict version="1.10" created="2000-01-01"><entry><ent_seq>1</ent_seq><r_ele><reb>かな</reb></r_ele><sense><gloss>one</gloss></sense><sense><gloss xml:lang="ger">eins</gloss></sense><sense><gloss>two</gloss></sense></entry></JMdict>'''
SOURCE='''<?xml version="1.0" encoding="UTF-8"?>
<JMdict version="1.10" created="2000-01-01"><entry><ent_seq>1</ent_seq><r_ele><reb>かな</reb></r_ele><sense><gloss>one</gloss></sense><sense><gloss>two</gloss><example><ex_srce exsrc_type="tat">123</ex_srce><ex_text>かな</ex_text><ex_sent xml:lang="jpn">かな。</ex_sent><ex_sent xml:lang="eng">Kana.</ex_sent></example></sense></entry></JMdict>'''

class TestExamples(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        p=Path(self.tmp.name); self.master=p/'master.sqlite'; self.source=p/'source.gz'; self.output=p/'examples.sqlite'
        self.write(p/'master.gz',MASTER); vocab.build(p/'master.gz',self.master,1); self.write(self.source,SOURCE)
    def write(self,path,xml):
        with gzip.open(path,'wb') as f: f.write(xml.encode())
    def test_align_not_by_position(self):
        self.assertEqual(examples.build(self.master,self.source,self.output)['alignment'],{'aligned':1})
        with vocab.connect(self.output) as db:
            self.assertEqual(db.execute('SELECT source_sense,master_sense,alignment FROM sense_examples').fetchone(),(2,3,'aligned'))
            self.assertEqual(db.execute('SELECT source_id,japanese,english FROM examples').fetchone(),('123','かな。','Kana.'))
    def test_unresolved_and_snapshot_guard(self):
        self.write(self.source,SOURCE.replace('<gloss>two</gloss>','<gloss>other</gloss>'))
        self.assertEqual(examples.build(self.master,self.source,self.output)['alignment'],{'unresolved':1})
        before=vocab.digest(self.output); self.write(self.source,SOURCE.replace('2000-01-01','2000-01-02'))
        with self.assertRaises(ValueError): examples.build(self.master,self.source,self.output,True)
        self.assertEqual(vocab.digest(self.output),before)
    def test_repeated_examples_share_original_id(self):
        example=SOURCE[SOURCE.index('<example>'):SOURCE.index('</example>')+len('</example>')]
        self.write(self.source,SOURCE.replace(example,example+example))
        report=examples.build(self.master,self.source,self.output)
        self.assertEqual(report['example_records'],2)
        self.assertEqual(report['unique_examples'],1)
        with vocab.connect(self.output) as db:
            self.assertEqual(db.execute('SELECT ordinal,example_id FROM sense_examples ORDER BY ordinal').fetchall(),[(1,1),(2,1)])
    def test_wrong_entry_rejected(self):
        self.write(self.source,SOURCE.replace('<ent_seq>1</ent_seq>','<ent_seq>2</ent_seq>'))
        with self.assertRaises(ValueError): examples.build(self.master,self.source,self.output)
        self.assertFalse(self.output.exists())

if __name__=='__main__': unittest.main()
