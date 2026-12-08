"""Small fixtures for the full-catalog audit's integrity and counting rules."""
from contextlib import redirect_stdout
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest


PATH=Path(__file__).resolve().parents[1]/'benchmarks'/'chinese-quality-audit.py'
SPEC=importlib.util.spec_from_file_location('chinese_quality_audit',PATH)
audit=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


class ChineseQualityAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'catalog';self.out=Path(self.temp.name)/'report'
        self.version='fixture';self.base=self.root/self.version
        (self.base/'entries').mkdir(parents=True)
        self.proofs={}
        # Native Chinese contributes to coverage but not the exporter's
        # chineseCount, which counts entries with aligned Tomoshi translations.
        self.native={'id':1024,'forms':['試験'],'readings':['しけん'],
                     'senses':[{'id':1,'glosses':[{'lang':'zho','text':'测试','kind':None}],
                                'pos':['n'],'restrictions':[],'notes':[]}],
                     'translations':[],'notes':[]}
        self.aligned={'id':1025,'forms':['単語'],'readings':['たんご'],
                      'senses':[{'id':1,'glosses':[{'lang':'eng','text':'word','kind':None}],
                                 'pos':['n'],'restrictions':[],'notes':[]}],
                      'translations':[{'master_sense':1,'source_id':'1025','source_sense':0,
                                       'glosses':[{'text':'单词'}],'review_status':'source_unreviewed'}],
                      'notes':[]}
        for number in range(1024):
            rows=[self.native] if number==0 else [self.aligned] if number==1 else []
            self.write(f'{self.version}/entries/{number}.json',rows)
        self.write(f'{self.version}/chinese-references.json',[])
        self.write('manifest.json',{'version':self.version,'snapshot':'frozen',
                                   'entries':2,'chineseCount':1,'chineseReferenceCount':0})
        self.seal()

    def write(self,path,value):
        raw=json.dumps(value,ensure_ascii=False,separators=(',',':')).encode('utf-8')
        (self.root/path).write_bytes(raw)
        self.proofs[path]={'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}

    def seal(self):
        raw=json.dumps({'files':self.proofs},sort_keys=True).encode('utf-8')
        (self.root/'catalog-integrity.json').write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    def run_audit(self,**kwargs):
        with redirect_stdout(io.StringIO()):
            code=audit.Audit(self.root,self.out,**kwargs).run()
        return code,json.loads((self.out/'full-chinese-audit.json').read_text())

    def test_sealed_catalog_without_download_marker_and_native_count(self):
        original={path:(self.root/path).read_bytes() for path in self.proofs}
        code,report=self.run_audit()
        self.assertEqual(code,0)
        self.assertTrue(report['integrity']['complete'])
        self.assertFalse(report['integrity']['downloadEvidencePresent'])
        self.assertEqual(report['integrity']['scannedShardCount'],1024)
        self.assertEqual(report['totals']['entries_with_native_chinese'],1)
        self.assertEqual(report['totals']['entries_with_aligned_chinese'],1)
        self.assertEqual(report['totals']['entries_with_any_sense_chinese'],2)
        self.assertEqual(report['structuralErrors']['count'],0)
        self.assertEqual({path:(self.root/path).read_bytes() for path in self.proofs},original)
        before=(self.out/'full-chinese-audit.json').read_bytes()
        self.run_audit()
        self.assertEqual((self.out/'full-chinese-audit.json').read_bytes(),before)

    def test_optional_download_marker_is_verified_when_present(self):
        marker={'version':self.version,'snapshot':'frozen','inventorySha256':self.seal(),'verifiedFiles':1025}
        path=self.root/'download-evidence.json'
        path.write_text(json.dumps(marker))
        self.assertEqual(self.run_audit()[0],0)
        for field,value in [('version','other'),('snapshot','other'),
                            ('inventorySha256','0'*64),('verifiedFiles',1024)]:
            with self.subTest(field=field):
                path.write_text(json.dumps({**marker,field:value}))
                with self.assertRaisesRegex(RuntimeError,'Download evidence does not match'):
                    self.run_audit()
        for value in ({},[],None):
            with self.subTest(value=value):
                path.write_text(json.dumps(value))
                with self.assertRaisesRegex(RuntimeError,'Download evidence does not match'):
                    self.run_audit()

    def test_hash_corruption_and_missing_shards_cannot_claim_complete(self):
        path=self.base/'entries/0.json';path.write_text('[]')
        code,report=self.run_audit()
        self.assertEqual(code,2)
        self.assertFalse(report['integrity']['complete'])
        self.assertTrue(report['integrity']['errors'])
        path.unlink()
        with self.assertRaisesRegex(RuntimeError,'entry shards are missing'):
            self.run_audit()
        code,report=self.run_audit(allow_partial=True)
        self.assertEqual(code,2)
        self.assertFalse(report['integrity']['complete'])
        self.assertEqual(report['integrity']['scannedShardCount'],1023)

    def test_text_hits_are_candidates_not_confirmed_structural_errors(self):
        self.aligned['translations'][0]['glosses']=[{'text':'单词；单词'}]
        self.write(f'{self.version}/entries/1.json',[self.aligned]);self.seal()
        code,report=self.run_audit()
        self.assertEqual(code,0)
        self.assertEqual(report['structuralErrors']['count'],0)
        self.assertEqual(report['reviewCandidates']['count'],1)
        candidate=json.loads((self.out/'risk-candidates.jsonl').read_text())
        self.assertEqual(candidate['classification'],'needs_review_not_proven_error')
        self.assertEqual(candidate['entryId'],1025)
        self.assertEqual(candidate['translation'],'单词；单词')
        self.assertEqual(candidate['exactSource']['sense'],self.aligned['senses'][0])

    def test_short_names_acronyms_and_japanese_note_examples_are_not_untranslated(self):
        scanner=audit.Audit(self.root,self.out)
        for value in ['DNA','Clematis patens','JR']:
            with self.subTest(value=value):
                self.assertEqual(scanner.inspect_text(value,chinese_expected=True,kind='aligned'),[])
        self.assertEqual(scanner.inspect_text('信じられない話',chinese_expected=False,kind='notes'),[])
        self.assertIn('possible_untranslated_english_phrase',
                      scanner.inspect_text('to go into the forest',chinese_expected=True,kind='aligned'))

    def test_distinct_source_senses_can_share_target_but_duplicate_source_cannot(self):
        translation=dict(self.aligned['translations'][0])
        translation.update(source_sense=1,glosses=[{'text':'词语'}])
        self.aligned['translations'].append(translation)
        self.write(f'{self.version}/entries/1.json',[self.aligned]);self.seal()
        code,report=self.run_audit()
        self.assertEqual(code,0)
        self.assertEqual(report['structuralErrors']['count'],0)
        self.assertEqual(report['totals']['aligned_translation_records'],2)
        self.assertEqual(report['totals']['aligned_translation_senses'],1)
        self.assertEqual(report['observationsNotErrors']['multiple_source_senses_same_master_sense'],1)
        self.aligned['translations'][1]['source_sense']=0
        self.write(f'{self.version}/entries/1.json',[self.aligned]);self.seal()
        code,report=self.run_audit()
        self.assertEqual(code,2)
        self.assertIn('duplicate_aligned_source_sense',report['structuralErrors']['byCode'])


if __name__=='__main__':unittest.main()
