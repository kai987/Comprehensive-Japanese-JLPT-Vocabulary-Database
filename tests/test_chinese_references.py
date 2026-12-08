import copy
import unittest
from scripts.chinese_references import validate, candidate_fits_entry


class ReferenceEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.scope=[{'type':'stagr','value':'このかん'}]
        self.candidate={'sense':2,'method':'restricted_exact','sharedGlosses':['meanwhile'],
                        'restrictions':self.scope,'sourcePairs':[{'form':'このかん','reading':'このかん'}]}
        self.ref={'sourceSense':1,'status':'restricted_review','glosses':['与此同时；在此期间'],'candidate':self.candidate}
        self.sense={'id':2,'glosses':[{'lang':'eng','text':'meanwhile'}],'restrictions':self.scope,'notes':[]}
        self.entry={'id':1004690,'pairs':[{'form':'このかん','reading':'このかん'}],'senses':[self.sense]}

    def test_scoped_candidate_keeps_review_status_and_target_bound_proof(self):
        self.assertEqual(validate([{'id':1004690,'references':[self.ref]}]),{1004690})
        self.assertTrue(candidate_fits_entry(self.candidate,self.sense,self.entry))
        for modified in ({**self.sense,'restrictions':[{'type':'stagr','value':'このあいだ'}]},
                         {**self.sense,'notes':['&ksb;']},
                         {**self.sense,'glosses':[{'lang':'eng','text':'recently'}]}):
            self.assertFalse(candidate_fits_entry(self.candidate,modified,self.entry))
        self.assertFalse(candidate_fits_entry(self.candidate,self.sense,{**self.entry,'pairs':[]}))
        self.assertFalse(candidate_fits_entry(self.candidate,{**self.sense,'glosses':self.sense['glosses']+[{'lang':'eng','text':'in the meantime'}]},self.entry))

    def test_unknown_fields_status_forgery_and_invalid_scope_are_rejected(self):
        changes=[{'method':'overlap_review'}, {'sourcePairs':[]}, {'sharedNotes':['unrelated']},
                 {'sourcePairs':[{'form':'このあいだ','reading':'このあいだ'}]},
                 {'restrictions':self.scope*2}, {'sharedGlosses':[' meanwhile ']},
                 {'sharedGlosses':['meanwhile','meanwhile']}, {'method':['restricted_exact']}]
        for change in changes:
            with self.subTest(change=change):
                candidate={**copy.deepcopy(self.candidate),**change}
                with self.assertRaises(ValueError):validate([{'id':1,'references':[{**self.ref,'candidate':candidate}]}])
        with self.assertRaises(ValueError):validate([{'id':1,'references':[{**self.ref,'status':'ambiguous'}]}])

    def test_notes_proof_is_not_usable_on_other_usage(self):
        p={'sense':1,'method':'notes_equal','sharedGlosses':['hey!'],'sharedNotes':['used to scold or reprove']}
        ref={'sourceSense':0,'status':'ambiguous','glosses':['喂（训斥）'],'candidate':p}
        self.assertEqual(validate([{'id':1004780,'references':[ref]}]),{1004780})
        sense={'id':1,'glosses':[{'lang':'eng','text':'hey!'}],'restrictions':[],'notes':['used to scold or reprove']}
        self.assertTrue(candidate_fits_entry(p,sense,{}))
        self.assertFalse(candidate_fits_entry(p,{**sense,'notes':['used to call out to someone']},{}))
        self.assertFalse(candidate_fits_entry(p,{**sense,'notes':[]},{}))
        with self.assertRaises(ValueError):validate([{'id':1,'references':[{**ref,'status':'unmatched'}]}])

    def test_spelling_proof_preserves_original_text_and_complete_target_types(self):
        pair={'kind':'','source':'room-service','target':'room service','rule':'hyphen_phrase'}
        p={'sense':1,'method':'spelling_review','sharedGlosses':[],'glossPairs':[pair]}
        ref={'sourceSense':0,'status':'unmatched','glosses':['客房服务'],'candidate':p}
        sense={'id':1,'glosses':[{'lang':'eng','text':'room service','kind':None}],'restrictions':[],'notes':[]}
        self.assertEqual(validate([{'id':1143850,'references':[ref]}]),{1143850})
        self.assertTrue(candidate_fits_entry(p,sense,{}))
        for wrong in ({**sense,'glosses':[{'lang':'eng','text':'room service','kind':'lit'}]},
                      {**sense,'glosses':[{'lang':'eng','text':'room service','kind':0}]},
                      {**sense,'glosses':[{'lang':'eng','text':'room service','kind':False}]},
                      {**sense,'glosses':sense['glosses']+[{'lang':'eng','text':'another service'}]},
                      {**sense,'glosses':sense['glosses']*2},
                      {**sense,'glosses':sense['glosses']+[{'lang':'eng','text':'room  service'}]},
                      {**sense,'glosses':sense['glosses']+[{'lang':'eng','text':' '}]},
                      {**sense,'restrictions':[{'type':'stagr','value':'ルームサービス'}]},
                      {**sense,'notes':['&ksb;']}):
            self.assertFalse(candidate_fits_entry(p,wrong,{}))
        for change in ({'sharedGlosses':['room service']},{'glossPairs':[]},
                       {'glossPairs':[pair,pair]},
                       {'glossPairs':[{**pair,'source':'re-creation','target':'recreation'}]},
                       {'glossPairs':[{**pair,'rule':'exact'}]}):
            with self.subTest(change=change):
                with self.assertRaises(ValueError):validate([{'id':1,'references':[{**ref,'candidate':{**p,**change}}]}])

    def test_spelling_shared_glosses_are_only_actual_unchanged_pairs(self):
        pairs=[{'kind':'','source':'CHI','target':'CHI','rule':'exact'},
               {'kind':'','source':'computer human interface','target':'computer-human interface','rule':'hyphen_phrase'}]
        p={'sense':1,'method':'spelling_review','sharedGlosses':['CHI'],'glossPairs':pairs}
        ref={'sourceSense':0,'status':'unmatched','glosses':['人机界面'],'candidate':p}
        self.assertEqual(validate([{'id':1104090,'references':[ref]}]),{1104090})
        with self.assertRaises(ValueError):validate([{'id':1104090,'references':[{**ref,'candidate':{**p,'sharedGlosses':[]}}]}])


if __name__=='__main__':unittest.main()
