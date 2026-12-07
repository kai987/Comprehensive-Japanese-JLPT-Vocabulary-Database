import csv, sqlite3, tempfile, unittest
from pathlib import Path
from contextlib import closing
from openpyxl import Workbook, load_workbook
from scripts import exams as e

class ExamTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        p=Path(self.tmp.name); self.master=p/'master.sqlite'; self.sample=p/'sample.csv'; self.book=p/'sample.xlsx'; self.output=p/'exams.sqlite'
        with closing(sqlite3.connect(self.master)) as db:
            db.executescript("CREATE TABLE metadata(key,value); INSERT INTO metadata VALUES('sha256','synthetic'); CREATE TABLE search_pairs(ent_seq,form_key,reading_key); INSERT INTO search_pairs VALUES(1,'愛','あい'),(2,'愛','あい'),(3,'恋','こい');")
        fields=['word_id','lemma','reading_hiragana','primary_pos','suru_compatible','sample_A','sample_B','sample_C',*e.COUNT_KEYS,'exam_count']
        with self.sample.open('w',encoding='utf-8',newline='') as f:
            w=csv.writer(f); w.writerow(fields); w.writerow(['w1','愛','あい','名词','否',1,1,1,1,1,1,0,1]); w.writerow(['w2','恋','こい','名词','否',0,0,1,0,0,0,1,0])
        b=Workbook(); b.remove(b.active)
        def sheet(name,header,data):
            s=b.create_sheet(name); s.append(header)
            for row in data: s.append(row)
        sheet('统一去重词库',['固定词汇ID','词汇原形','读音（平假名）','主词性','サ变兼类','A纳入','B纳入','C纳入'],[['w1','愛','あい','名词','否',1,1,1],['w2','恋','こい','名词','否',0,0,1]])
        sheet('32回收集进度',['考试年月','目标题数','直接记录数','未取得考点数','选项位置数','目录考点数','未取得题号'],[['2026-07',2,1,1,2,1,'2']])
        sheet('直接考点明细',['固定词汇ID','词汇原形','读音','主词性','サ变兼类','考试年月','题号（参考）','来源层','证据状态','来源URL'],[['w1','愛','あい','名词','否','2026-07',1,'A','目录顺序推算；未逐题复核','https://example.invalid/catalog']])
        sheet('词汇选项明细',['固定词汇ID','词汇原形','读音','主词性','サ变兼类','考试年月','题号','选项序号','答案身份','证据状态','来源URL'],[['w1','愛','あい','名词','否','2026-07',1,1,'正确','本次逐题核对','https://example.invalid/options'],['w2','恋','こい','名词','否','2026-07',1,2,'干扰','继承原Excel；未全部复核','https://example.invalid/options']])
        b.save(self.book); b.close()
    def build(self,replace=False): return e.build(self.master,self.sample,self.book,self.output,replace)
    def test_counts_and_evidence(self):
        r=self.build(); self.assertEqual(r['groups'],{'A':1,'B':1,'C':2,'matched':2,'ambiguous':1}); self.assertEqual(r['missing'],1); self.assertEqual(r['direct'],1); self.assertEqual(r['options'],2); self.assertEqual(r['independently_verified'],0)
        with closing(e.ro(self.output)) as db:
            x=e.lookup(db,'w1'); self.assertEqual(x['candidates'],[1,2]); self.assertEqual([r['evidence_class'] for r in x['events']],['catalog_inferred','reported_checked']); self.assertIsNone(x['events'][0]['review_status'])
    def test_manual_review_requires_identity(self):
        self.build()
        with self.assertRaises(ValueError): e.review(self.output,1,'w2','verified','https://example.invalid/evidence','checked')
        with self.assertRaises(ValueError): e.review(self.output,1,'w1','verified','','')
        e.review(self.output,1,'w1','verified','https://example.invalid/evidence','manual check')
        with closing(e.ro(self.output)) as db: self.assertEqual(e.lookup(db,'w1')['events'][0]['review_status'],'verified')
    def test_wrong_counts_preserve_output(self):
        self.build(); before=e.digest(self.output)
        b=load_workbook(self.book); b['32回收集进度']['G2']='1'; b.save(self.book); b.close()
        with self.assertRaises(ValueError): self.build(True)
        self.assertEqual(before,e.digest(self.output))
    def test_fixed_baseline_rejects_fixture(self):
        with self.assertRaises(ValueError): e.build(self.master,self.sample,self.book,self.output,expect_v1=True)
        self.assertFalse(self.output.exists())

if __name__=='__main__': unittest.main()
