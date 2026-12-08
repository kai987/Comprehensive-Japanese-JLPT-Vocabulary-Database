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

 def test_descriptive_metadata_changes_keep_complete_english_and_context(self):
  noun='noun (common) (futsuumeishi)'
  for tag in ('abbreviation','idiomatic expression','yojijukugo','proverb'):
   with self.subTest(tag=tag):
    plain=sig('same full meaning',pos=(noun,));marked=sig('same full meaning',pos=(noun,),misc=(tag,))
    for source,target in ((plain,marked),(marked,plain)):
     result=proposals([({},source)],{target:[(1,False)]},{0:('unmatched',None)})
     self.assertEqual(result[0]['tier'],'metadata_review')
    self.assertEqual(proposals([({},plain)],{sig('same full meaning','extra meaning',pos=(noun,),misc=(tag,)):[(1,False)]},{0:('unmatched',None)}),{})
    self.assertEqual(proposals([({},plain)],{marked:[(1,False)]},{0:('unmatched',None)},contexts={1:{'notes':['figuratively']}}),{})
    literal=((('lit','same full meaning'),),marked[1],(),marked[3])
    self.assertEqual(proposals([({},plain)],{literal:[(1,False)]},{0:('unmatched',None)}),{})
  for tag in ('quotation','slang','vulgar expression or word','archaism','dated term','colloquial','honorific or respectful (sonkeigo) language'):
   self.assertEqual(proposals([({},sig('same',pos=(noun,)))],{sig('same',pos=(noun,),misc=(tag,)):[(1,False)]},{0:('unmatched',None)}),{})

 def test_expression_and_suru_modifiers_require_the_shared_pos_core(self):
  noun='noun (common) (futsuumeishi)';vs='noun or participle which takes the aux. verb suru';exp='expressions (phrases, clauses, etc.)'
  for base,extended in ((('conjunction',),('conjunction',exp)),((noun,),(noun,vs))):
   for a,b in ((base,extended),(extended,base)):
    result=proposals([({},sig('same',pos=a))],{sig('same',pos=b):[(1,False)]},{0:('unmatched',None)})
    self.assertEqual(result[0]['tier'],'metadata_review')
  for a,b in (((exp,),('conjunction',)),((vs,),(noun,vs)),((noun,'transitive verb'),(noun,vs,'intransitive verb')),((noun,),(noun,vs,'intransitive verb')),((noun,),('adverb (fukushi)',exp))):
   self.assertEqual(proposals([({},sig('same',pos=a))],{sig('same',pos=b):[(1,False)]},{0:('unmatched',None)}),{})
  # Shared exp/vs remain legitimate cores for an independent misc change.
  for core in (exp,vs):
   result=proposals([({},sig('same',pos=(core,)))],{sig('same',pos=(core,),misc=('word usually written using kana alone',)):[(1,False)]},{0:('unmatched',None)})
   self.assertEqual(result[0]['tier'],'metadata_review')

 def test_new_metadata_compatibility_keeps_all_competitors(self):
  plain=sig('same');marked=sig('same',misc=('abbreviation',))
  self.assertEqual(proposals([({},plain)],{plain:[(1,False)],marked:[(2,False)]},{0:('unmatched',None)}),{})
  # The competing source has no output eligibility, but still blocks a tie.
  self.assertEqual(proposals([({},plain),({'unknown':['x']},marked)],{plain:[(1,False)]},{0:('unmatched',None),1:('unmatched',None)}),{})

 def test_real_chugoku_region_and_grassroots_do_not_move_to_the_literal_sense(self):
  noun='noun (common) (futsuumeishi)'
  for english,literal,tag in ((('Chūgoku region (western part of Honshu comprising the prefectures of Okayama, Hiroshima, Yamaguchi, Tottori and Shimane)',),('China',),'abbreviation'),(('grassroots (e.g. of a political party)','rank and file'),('roots of grass',),'idiomatic expression')):
   source=sig(*english,pos=(noun,));master={sig(*literal,pos=(noun,)):[(1,False)],sig(*english,pos=(noun,),misc=(tag,)):[(2,False)]}
   result=proposals([({},source)],master,{0:('unmatched',None)})[0]
   self.assertEqual((result['tier'],result['target']),('metadata_review',2))

 def test_complete_spelling_evidence_is_distinct_from_shared_original_glosses(self):
  old=sig('room-service');target=sig('room service')
  result=proposals([({},old)],{target:[(1,False)]},{0:('unmatched',None)})[0]
  self.assertEqual(result['tier'],'spelling_review');self.assertEqual(result['sharedGlosses'],[])
  self.assertEqual(result['glossPairs'],[{'kind':'','source':'room-service','target':'room service','rule':'hyphen_phrase'}])
  for other in (sig('room service',misc=('abbreviation',)),sig('room service',pos=('noun',)),sig('room service','extra service')):
   self.assertEqual(proposals([({},old)],{other:[(1,False)]},{0:('unmatched',None)}),{})
  self.assertEqual(proposals([({},old)],{target:[(1,True)]},{0:('unmatched',None)}),{})
  self.assertEqual(proposals([({'notes':'restricted usage'},old)],{target:[(1,False)]},{0:('unmatched',None)}),{})
  literal=((('lit','room service'),),target[1],(),())
  self.assertEqual(proposals([({},old)],{literal:[(1,False)]},{0:('unmatched',None)}),{})

 def test_spelling_collision_does_not_drop_source_glosses(self):
  old=sig('ice cream soda','icecream soda');target=sig('ice cream soda')
  self.assertEqual(proposals([({},old)],{target:[(1,False)]},{0:('unmatched',None)}),{})
  self.assertEqual(proposals([({},sig('room-service','room-service'))],{sig('room service'):[(1,False)]},{0:('unmatched',None)}),{})
  self.assertEqual(proposals([({},sig('room-service'))],{sig('room service','room service'):[(1,False)]},{0:('unmatched',None)}),{})
  # A collision-bearing, ineligible source still competes with a one-to-one
  # spelling match; dropping it would manufacture reverse uniqueness.
  self.assertEqual(proposals([({},sig('icecream soda')),({'unknown':['x']},old)],{target:[(1,False)]},{0:('unmatched',None),1:('unmatched',None)}),{})

 def test_partial_spelling_competitors_block_unjustified_unique_winner(self):
  source=sig(*(f'icecream item {i}' for i in range(10)))
  exact=sig(*(f'ice cream item {i}' for i in range(10)))
  near=sig(*(f'ice cream item {i}' for i in range(9)),'different meaning')
  self.assertEqual(proposals([({},source)],{exact:[(1,False)],near:[(2,False)]},{0:('unmatched',None)}),{})
  near_source=sig(*(f'icecream item {i}' for i in range(9)),'different meaning')
  self.assertEqual(proposals([({},source),({'unknown':['x']},near_source)],{exact:[(1,False)]},{0:('unmatched',None),1:('unmatched',None)}),{})

 def test_partial_spelling_score_cannot_promote_raw_overlap(self):
  source=sig('icecream cup','a','b')
  master={sig('ice cream cup','a','b','c'):[(1,False)],sig('a','b','x'):[(2,False)]}
  # Normalized 3/4 beats 2/4; its actual overlap evidence is only 2/5.
  self.assertEqual(proposals([({},source)],master,{0:('unmatched',None)}),{})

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
