import unittest
from scripts.chinese_sense_match import proposals,normalize_gloss,OPTIONAL_POS
def sig(*glosses,pos=('prefix',),misc=()):return (tuple(('',x) for x in glosses),pos,(),misc)
class Tests(unittest.TestCase):
 def test_form(self):
  old=sig('together','mutually','fellow')
  master={sig('together','mutually','reciprocally','equally'):[(1,False)],sig('adds a nuance of solemnity or formality',misc=('formal',)):[(2,False)]}
  result=proposals([({},old)],master,{0:('unmatched',None)})[0]
  self.assertEqual((result['tier'],result['target']),('overlap_review',1))
  self.assertEqual(result['sharedGlosses'],['mutually','together'])
 def test_normalized(self):
  self.assertEqual(normalize_gloss('  cafe\u0301  '),'café')
  self.assertEqual(proposals([({},sig('a  b'))],{sig('a b'):[(1,False)]},{0:('unmatched',None)})[0]['tier'],'normalized_equal')
  self.assertEqual(proposals([({},sig('US'))],{sig('us'):[(1,False)]},{0:('unmatched',None)}),{})
 def test_blocks(self):
  s=sig('a','b','c');old={0:('unmatched',None)}
  for targets in ({s:[(1,False),(2,False)]},{s:[(1,True)]},{sig('a','b','d'):[(1,False)],sig('a','b','e'):[(2,False)]},{sig('a','b','d',pos=('noun',)):[(1,False)]}):
   self.assertEqual(proposals([({},s)],targets,old),{})
  self.assertEqual(proposals([({'stagk':['甲']},s)],{s:[(1,False)]},old),{})
  self.assertEqual(proposals([({},s),({},sig('a','b','d'))],{sig('a','b','d'):[(1,False)]},{0:('unmatched',None),1:('aligned_candidate',1)}),{})
  self.assertEqual(proposals([({},s),({},sig('a','b','e'))],{sig('a','b','d'):[(1,False)]},{0:('unmatched',None),1:('unmatched',None)}),{})

 def test_metadata_changes_need_complete_glosses_and_supported_pos(self):
  noun='noun (common) (futsuumeishi)';adj_no=next(iter(OPTIONAL_POS))
  old=sig('lipstick',pos=(noun,adj_no))
  target=sig('lipstick',pos=(noun,))
  self.assertEqual(proposals([({},old)],{target:[(1,False)]},{0:('unmatched',None)})[0]['tier'],'metadata_review')
  for other in (sig('lipstick','rouge',pos=(noun,)),sig('lipstick',pos=('transitive verb',)),sig('lipstick',pos=(noun,),misc=('colloquial',)),
                (target[0],target[1],('medicine',),target[3])):
   self.assertEqual(proposals([({},old)],{other:[(1,False)]},{0:('unmatched',None)}),{})
  optional_only=sig('same',pos=(adj_no,),misc=('word usually written using kana alone',))
  self.assertEqual(proposals([({},optional_only)],{sig('same',pos=(adj_no,)):[(1,False)]},{0:('unmatched',None)}),{})
  literal=((( 'lit','lipstick'),),target[1],(),())
  self.assertEqual(proposals([({},old)],{literal:[(1,False)]},{0:('unmatched',None)}),{})

 def test_single_gloss_subset_requires_one_english_sense_on_both_sides(self):
  old=sig('full moon');target=sig('full moon','fullness of the moon')
  self.assertEqual(proposals([({},old)],{target:[(1,False)]},{0:('unmatched',None)})[0]['tier'],'gloss_subset_review')
  self.assertEqual(proposals([({},old)],{target:[(1,False)],sig('another meaning'):[(2,False)]},{0:('unmatched',None)}),{})
  self.assertEqual(proposals([({},old),({},sig('another meaning'))],{target:[(1,False)]},{0:('unmatched',None),1:('unmatched',None)}),{})
  self.assertEqual(proposals([({},old)],{sig('full moon','moon','fullness'):[(1,False)]},{0:('unmatched',None)}),{})

 def test_reverse_competition_includes_ineligible_source(self):
  sources=[({},sig('a','b','c')),({'unknown_restriction':['x']},sig('a','b','c','e'))]
  self.assertEqual(proposals(sources,{sig('a','b','c','d'):[(1,False)]},{0:('unmatched',None),1:('unmatched',None)}),{})

 def test_forward_competition_includes_below_threshold_and_reserved(self):
  source=sig('a','b','c');master={sig('a','b','x'):[(1,False)],sig('a'):[(2,False)]}
  self.assertEqual(proposals([({},source)],master,{0:('unmatched',None)}),{})
  self.assertEqual(proposals([({},source)],{source:[(1,True)],sig('a','b','x'):[(2,False)]},{0:('unmatched',None)}),{})

 def test_real_split_cases_do_not_assign_broad_old_chinese_to_narrow_sense(self):
  # 1597790 付き合う: old Chinese also means dating; a clear Jaccard winner
  # for ordinary association must not absorb that separate new sense.
  old=sig('to associate with','to keep company with','to go out with','to go steady with','to get on with')
  master={sig('to associate with','to keep company with','to get on with'):[(1,False)],
          sig('to date','to go out with','to see each other'):[(2,False)]}
  self.assertEqual(proposals([({},old)],master,{0:('unmatched',None)}),{})
  # 1177510 縁の下: a formerly literal gloss becomes a separate ordinary
  # gloss. The split guard deliberately catches it across gloss_type.
  old=((('', 'out of sight'),('', 'in the background'),('', 'unnoticed'),('lit','under the veranda')),('noun',),(),('idiomatic expression',))
  master={sig('out of sight','in the background','unnoticed',pos=('noun',),misc=('idiomatic expression',)):[(2,False)],
          sig('under the veranda','under the floor',pos=('noun',)):[(1,False)]}
  self.assertEqual(proposals([({},old)],master,{0:('unmatched',None)}),{})

 def test_single_word_polysemy_film_and_nursery_stays_unassigned(self):
  for word,other,new in [('film','photographic film','movie'),('nursery','day nursery',"children's room")]:
   self.assertEqual(proposals([({},sig(word))],{sig(word,new):[(2,False)],sig(other):[(1,False)]},{0:('unmatched',None)}),{})

 def test_context_mismatch_dialect_and_source_restriction_block_output(self):
  source=sig('a','b');target=sig('a','b','c')
  for raw,context in [({'notes':'earlier use'},{'notes':['current use']}),({}, {'dial':['&ksb;']}),({'stagr':['こう']},{})]:
   self.assertEqual(proposals([(raw,source)],{target:[(1,False)]},{0:('unmatched',None)},contexts={1:context}),{})

 def test_restricted_candidate_needs_actual_form_reading_intersection(self):
  sense=sig('meanwhile');restriction=[{'type':'stagr','value':'このかん'}]
  source={'kanji':[{'text':'此の間'}],'kana':[{'text':'このかん'},{'text':'このあいだ'}]}
  kwargs={'contexts':{2:{'restrictions':restriction}},'source_entry':source,'master_pairs':[('此の間','このかん'),('このかん','このかん')]}
  result=proposals([({},sense)],{sense:[(2,True)]},{0:('restricted_review',None)},**kwargs)[0]
  self.assertEqual(result['tier'],'restricted_exact');self.assertEqual(result['restrictions'],restriction)
  self.assertEqual(result['sourcePairs'],[{'form':'このかん','reading':'このかん'},{'form':'此の間','reading':'このかん'}])
  kwargs['master_pairs']=[('此の間','このあいだ')]
  self.assertEqual(proposals([({},sense)],{sense:[(2,True)]},{0:('restricted_review',None)},**kwargs),{})

 def test_restriction_combination_does_not_kana_fold_into_nonexistent_pair(self):
  # 1339160: seeing 出し and ダシ separately does not prove 出し/ダシ.
  sense=sig('stock','broth');source={'kanji':[{'text':'出し'},{'text':'出汁'}],'kana':[{'text':'だし'},{'text':'ダシ'}]}
  context={'restrictions':[{'type':'stagk','value':'出し'},{'type':'stagr','value':'ダシ'}]}
  self.assertEqual(proposals([({},sense)],{sense:[(2,True)]},{0:('restricted_review',None)},
      contexts={2:context},source_entry=source,master_pairs=[('出し','だし'),('ダシ','ダシ')]),{})

 def test_exact_ambiguous_hey_can_use_complete_bijective_usage_notes(self):
  sense=sig('hey!',pos=('interjection',));master={sense:[(1,False),(2,False)]}
  sources=[({'notes':'used to scold or reprove'},sense),({'notes':'used to call out to someone'},sense)]
  contexts={1:{'notes':['used to scold or reprove']},2:{'notes':['used to call out to someone']}}
  previous={0:('ambiguous',None),1:('ambiguous',None)}
  result=proposals(sources,master,previous,contexts=contexts)
  self.assertEqual([(r['tier'],r['target']) for r in result.values()],[('notes_equal',1),('notes_equal',2)])
  self.assertEqual(result[0]['sharedNotes'],['used to scold or reprove'])
  for other in ({1:contexts[1]}, {1:contexts[1],2:contexts[1]}, {1:contexts[1],2:{**contexts[2],'dial':['&ksb;']}}):
   self.assertEqual(proposals(sources,master,previous,contexts=other),{})
  self.assertEqual(proposals([sources[0],sources[0]],master,previous,contexts=contexts),{})

 def test_notes_ambiguity_includes_compatible_nonwinning_competitors(self):
  noun='noun (common) (futsuumeishi)';adj_no=next(iter(OPTIONAL_POS))
  base=sig('word',pos=(noun,));compatible=sig('word',pos=(noun,adj_no))
  sources=[({'notes':'same usage'},base),({'notes':'same usage'},compatible)]
  master={base:[(1,False),(2,False)]};contexts={1:{'notes':['same usage']},2:{'notes':['other usage']}}
  previous={0:('ambiguous',None),1:('unmatched',None)}
  self.assertEqual(proposals(sources,master,previous,contexts=contexts),{})
  self.assertEqual(proposals([sources[0]],{**master,compatible:[(3,False)]},{0:('ambiguous',None)},
      contexts={**contexts,3:{'notes':['same usage']}}),{})
if __name__=='__main__':unittest.main()
