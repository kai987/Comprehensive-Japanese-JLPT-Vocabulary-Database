import csv, json, tempfile, unittest, zipfile
from pathlib import Path
from scripts import frequencies as f

class FrequencyTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name); self.luw=self.root/'l.zip'; self.suw=self.root/'s.zip'; self.db=self.root/'f.sqlite'
        header=f.PREFIX+[f'extra_{i}' for i in range(72)]
        def row(rank,reading,lemma,frequency): return [str(rank),reading,lemma,'名詞','','和',str(frequency),'1.25']+['0']*72
        for path,rows in [(self.luw,[row(1,'アイ','愛',12),row(2,'アイ','あい',3),row(3,'アイ','アイ',2),row(4,'イ','愛',1)]),(self.suw,[row(1,'アイ','愛',20)])]:
            with zipfile.ZipFile(path,'w') as z: z.writestr('frequency.tsv','\n'.join('\t'.join(r) for r in [header,*rows])+'\n')
        self.assertEqual(f.build(self.luw,self.suw,self.db,{'LUW':4,'SUW':1})['LUW']['records'],4)
    def test_units_and_readings(self):
        with f.ro(self.db) as db:
            self.assertEqual([r['frequency'] for r in f.lookup(db,'LUW','愛','あい')],[12])
            self.assertEqual([r['frequency'] for r in f.lookup(db,'SUW','愛','あい')],[20])
            self.assertEqual(len(f.lookup(db,'LUW','愛','い')),1)
            self.assertEqual(len(f.lookup(db,'LUW','愛','う')),0)
    def test_alias_and_strict_form(self):
        with f.ro(self.db) as db:
            self.assertEqual(len(f.lookup(db,'LUW','あい','あい')),2)
            self.assertEqual(len(f.lookup(db,'LUW','あい','あい',strict_form=True)),1)
            self.assertEqual([r['match'] for r in f.lookup(db,'LUW','愛','あい',['あい'],True)],['primary','alias'])
    def test_full_fields_and_integrity(self):
        with f.ro(self.db) as db:
            self.assertEqual(len(json.loads(db.execute('SELECT header_json FROM sources LIMIT 1').fetchone()[0])),80)
            self.assertEqual(len(db.execute('SELECT extra_tsv FROM frequencies LIMIT 1').fetchone()[0].split('\t')),72)
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
    def test_failure_does_not_replace(self):
        sha=f.digest(self.db)
        with self.assertRaises(ValueError): f.build(self.luw,self.suw,self.db,{'LUW':99,'SUW':1},True)
        self.assertEqual(f.digest(self.db),sha)
    def test_coverage(self):
        sample=self.root/'sample.csv'
        with sample.open('w',encoding='utf-8',newline='') as out:
            w=csv.writer(out); w.writerow(['固定ID','词汇原形','读音','同词条异写候选','样本A','样本B','样本C']); w.writerow(['x','あい','あい','愛',1,1,1])
        with f.ro(self.db) as db:
            r=f.coverage(db,sample)
            self.assertEqual(r['groups']['LUW']['C']['primary'],1)
            self.assertEqual(r['groups']['SUW']['C']['alias'],1)

if __name__=='__main__': unittest.main()
