"""Small-fixture checks for the independent full-source benchmark gates."""
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


PATH=Path(__file__).resolve().parents[1]/'benchmarks'/'data-build-performance.py'
SPEC=importlib.util.spec_from_file_location('data_build_performance',PATH)
benchmark=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(benchmark)


class RevisionBuildEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.repo=self.root/'repo';self.output=self.root/'public'
        (self.repo/'scripts').mkdir(parents=True)
        self.version='fixture-v1';self.base=self.output/self.version
        (self.base/'entries').mkdir(parents=True)
        self.entry={'id':1000000,'forms':['試験'],'readings':['しけん'],
                    'senses':[{'id':1,'glosses':[{'lang':'eng','text':'a test','kind':None}],
                               'pos':['n'],'restrictions':[],'notes':['source note']}],
                    'translations':[{'master_sense':1,'source_id':'1000000','source_sense':0,
                                     'glosses':[{'text':'原中文'}],'review_status':'source_unreviewed'}]}
        self.input={'id':1000000,'source':{'forms':['試験'],'readings':['しけん'],
                    'sense':deepcopy(self.entry['senses'][0]),'translation':deepcopy(self.entry['translations'][0])},
                    'glosses':['修订中文'],'reason':'Frozen-source correction',
                    'evidence':['https://www.edrdg.org/'],'method':'ai_assisted','reviewStatus':'unreviewed'}
        encoded=json.dumps({'id':self.input['id'],'source':self.input['source']},
                           ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')
        self.sidecar={'id':1000000,'sense':1,'sourceId':'1000000','sourceSense':0,
                      'sourceHash':hashlib.sha256(encoded).hexdigest(),'originalGlosses':['原中文'],
                      'glosses':['修订中文'],'source':'Tomoshi','method':'ai_assisted',
                      'reviewStatus':'unreviewed','reason':self.input['reason'],'evidence':self.input['evidence']}
        self.manifest={'version':self.version,'chineseRevisionCount':1,'chineseRevisionEntryCount':1}
        self.write_inputs([self.input]);self.write_rows([self.sidecar]);self.write_entry(self.entry)

    def write_inputs(self,rows):
        (self.repo/'scripts'/'chinese-revisions.json').write_text(json.dumps(rows,ensure_ascii=False),encoding='utf-8')

    def write_rows(self,rows):
        (self.base/'chinese-revisions.json').write_text(json.dumps(rows,ensure_ascii=False),encoding='utf-8')

    def write_entry(self,entry):
        (self.base/'entries'/f'{entry["id"]%1024}.json').write_text(json.dumps([entry],ensure_ascii=False),encoding='utf-8')

    def verify(self,manifest=None):
        return benchmark.verify_chinese_revisions(self.repo,self.output,self.manifest if manifest is None else manifest)

    def test_expected_output_source_binding_and_counts(self):
        paths=[self.repo/'scripts'/'chinese-revisions.json',self.base/'chinese-revisions.json',
               self.base/'entries'/f'{self.entry["id"]%1024}.json']
        before={path:path.read_bytes() for path in paths}
        evidence=self.verify()
        self.assertEqual((evidence['count'],evidence['entries'],evidence['source_bindings_verified']),(1,1,1))
        self.assertEqual(len(evidence['input_sha256']),64)
        self.assertEqual({path:path.read_bytes() for path in paths},before)

    def test_zero_and_multiple_inputs_do_not_require_a_fixed_count(self):
        self.write_inputs([]);self.write_rows([])
        empty=self.verify({**self.manifest,'chineseRevisionCount':0,'chineseRevisionEntryCount':0})
        self.assertEqual(empty['count'],0)
        second_input=deepcopy(self.input);second_input['id']+=1
        second_input['source']['translation']['source_id']=str(second_input['id'])
        second_entry=deepcopy(self.entry);second_entry['id']+=1
        second_entry['translations'][0]['source_id']=str(second_entry['id'])
        self.write_entry(second_entry)
        second_row=deepcopy(self.sidecar);second_row['id']+=1;second_row['sourceId']=str(second_row['id'])
        canonical=json.dumps({'id':second_input['id'],'source':second_input['source']},ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')
        second_row['sourceHash']=hashlib.sha256(canonical).hexdigest()
        self.write_inputs([second_input,self.input]);self.write_rows([self.sidecar,second_row])
        evidence=self.verify({**self.manifest,'chineseRevisionCount':2,'chineseRevisionEntryCount':2})
        self.assertEqual((evidence['count'],evidence['entries']),(2,2))

    def test_every_source_identity_and_content_change_is_rejected(self):
        changed_entries=[]
        for field,value in [('forms',['別表記']),('readings',['べつ'])]:
            entry=deepcopy(self.entry);entry[field]=value;changed_entries.append(entry)
        for field,value in [('glosses',[{'lang':'eng','text':'changed','kind':None}]),
                            ('pos',['v1']),('notes',['changed']),
                            ('restrictions',[{'type':'stagr','value':'しけん'}])]:
            entry=deepcopy(self.entry);entry['senses'][0][field]=value;changed_entries.append(entry)
        for field,value in [('glosses',[{'text':'新原中文'}]),('source_id','1000001'),
                            ('source_sense',1),('review_status','reviewed')]:
            entry=deepcopy(self.entry);entry['translations'][0][field]=value;changed_entries.append(entry)
        entry=deepcopy(self.entry);entry['translations']*=2;changed_entries.append(entry)
        for entry in changed_entries:
            with self.subTest(entry=entry):
                self.write_entry(entry)
                with self.assertRaisesRegex(ValueError,'revision (frozen source|original)'):
                    self.verify()

    def test_missing_partial_duplicate_and_tampered_output_fail(self):
        candidates=[[],[self.sidecar,self.sidecar]]
        for field,value in [('sourceHash','0'*64),('originalGlosses',['伪造原文']),
                            ('glosses',['未批准译文']),('reason','Changed reason'),
                            ('evidence',['https://example.org/']),('reviewStatus','reviewed')]:
            row=deepcopy(self.sidecar);row[field]=value;candidates.append([row])
        row=deepcopy(self.sidecar);row['extra']='field';candidates.append([row])
        for rows in candidates:
            with self.subTest(rows=rows):
                self.write_rows(rows)
                with self.assertRaisesRegex(ValueError,'not fully and exactly published'):
                    self.verify()

    def test_manifest_count_omission_or_tampering_cannot_skip_gate(self):
        for field in ('chineseRevisionCount','chineseRevisionEntryCount'):
            for value in (None,False,-1,2):
                manifest=dict(self.manifest)
                if value is None:manifest.pop(field)
                else:manifest[field]=value
                with self.subTest(field=field,value=value),self.assertRaisesRegex(ValueError,'revision .*counts|revision counts'):
                    self.verify(manifest)
        (self.base/'chinese-revisions.json').unlink()
        with self.assertRaises(FileNotFoundError):self.verify()

    def test_duplicate_inputs_and_review_promotion_fail(self):
        self.write_inputs([self.input,self.input])
        with self.assertRaisesRegex(ValueError,'duplicate revision input'):self.verify()
        promoted=deepcopy(self.input);promoted['reviewStatus']='reviewed';self.write_inputs([promoted])
        with self.assertRaisesRegex(ValueError,'unreviewed provenance'):self.verify()

    @staticmethod
    def core_fixture(version='v1'):
        return {'public_manifest':{'version':version,'bytes':10,'entries':1,'snapshot':'frozen',
                                  'chineseReferenceCount':1,'chineseReferenceOnlyCount':0,
                                  'chineseCandidateCount':1,'chineseSupplementCount':1,
                                  'chineseSupplementEntryCount':1},
                'public_files':{'manifest.json':{'sha256':'old-manifest'},
                                version+'/entries/0.json':{'sha256':'core-entry'},
                                version+'/search/0.json':{'sha256':'core-index'},
                                version+'/chinese-references.json':{'sha256':'reference'},
                                version+'/chinese-supplements.json':{'sha256':'supplement'}},
                'master':{'schema':'schema','tables':'all-logical-rows'},
                'examples':{'tables':'examples'},'chinese_sidecar':{'tables':'old-chinese'},
                'translation_statuses':{'aligned':1},'note_statuses':{'source_unreviewed':1},
                'chinese_references':{'sha256':'original-references'},
                'chinese_candidates':{'sha256':'original-candidates'},
                'chinese_supplements':{'sha256':'original-supplements'}}

    def test_only_new_revision_layer_is_excluded_from_core(self):
        baseline=self.core_fixture('v1');candidate=self.core_fixture('v2')
        candidate['public_manifest'].update(chineseRevisionCount=4,chineseRevisionEntryCount=3)
        candidate['public_files']['v2/chinese-revisions.json']={'sha256':'new-revisions'}
        candidate['chinese_revisions']={'count':4,'entries':3,'sha256':'independently-verified'}
        left,right,extensions=benchmark.comparison_inputs(baseline,candidate)
        self.assertEqual(left,right)
        self.assertTrue(extensions['chinese_revisions'])
        self.assertIn('chinese_revisions',candidate)
        for scope,field in [('public_files','v2/entries/0.json'),('public_files','v2/search/0.json'),
                            ('public_manifest','snapshot'),('master','tables'),
                            ('chinese_sidecar','tables'),('translation_statuses','aligned')]:
            changed=deepcopy(candidate);changed[scope][field]='tampered'
            with self.subTest(scope=scope,field=field):
                left,right,_=benchmark.comparison_inputs(baseline,changed)
                self.assertNotEqual(left,right)
        changed=deepcopy(candidate);changed['public_files']['v2/unexpected.json']={'sha256':'unexpected'}
        left,right,_=benchmark.comparison_inputs(baseline,changed)
        self.assertNotEqual(left,right)

    def test_existing_extra_changes_cannot_hide_behind_revision_extension(self):
        baseline=self.core_fixture();candidate=deepcopy(baseline)
        candidate['chinese_revisions']={'sha256':'new-revisions'}
        for layer in ('chinese_references','chinese_candidates','chinese_supplements'):
            for remove in (False,True):
                changed=deepcopy(candidate)
                if remove:changed.pop(layer)
                else:changed[layer]={'sha256':'changed'}
                with self.subTest(layer=layer,remove=remove),self.assertRaisesRegex(ValueError,'existing Chinese data changed'):
                    benchmark.comparison_inputs(baseline,changed)

    def test_without_new_extensions_comparison_remains_exact(self):
        baseline=self.core_fixture();candidate=deepcopy(baseline)
        candidate['chinese_supplements']={'sha256':'changed'}
        left,right,extensions=benchmark.comparison_inputs(baseline,candidate)
        self.assertFalse(any(extensions.values()))
        self.assertNotEqual(left,right)

    def test_old_repository_without_revision_layer_is_supported(self):
        (self.repo/'scripts'/'chinese-revisions.json').unlink()
        self.assertIsNone(self.verify({'version':self.version}))
        (self.repo/'scripts'/'chinese_revisions.py').write_text('# available module\n')
        with self.assertRaisesRegex(ValueError,'revision manifest counts'):
            self.verify({'version':self.version})


if __name__=='__main__':unittest.main()
