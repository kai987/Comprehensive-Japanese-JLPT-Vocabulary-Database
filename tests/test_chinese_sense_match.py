import unittest
from scripts.chinese_sense_match import proposals,normalize_gloss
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
if __name__=='__main__':unittest.main()
