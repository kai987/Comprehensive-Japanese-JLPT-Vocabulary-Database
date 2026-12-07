import unittest
from scripts.pos_index import groups_for,collect_pos,POS_KEYS,_groups_for
from scripts.kana_index import collect_kana
class PosTests(unittest.TestCase):
    def test_exact_groups(self):
        self.assertEqual(groups_for(['&n;','&vs-i;','vt']),('noun','verb'))
        self.assertEqual(groups_for(['adj-i','adj-ix','adj-na','adv-to']),('adj-i','adj-na','adverb'))
        self.assertEqual(groups_for(['n-adv','n-suf']),('noun','adverb','prefix-suffix'))
        self.assertEqual(groups_for(['aux-v']),('auxiliary',))
        self.assertEqual(groups_for(['adj-t','adj-pn','adj-no']),('adj-no','adj-pn','adj-other'))
        self.assertEqual(groups_for(['unc']),('other',))
        self.assertEqual(groups_for([]),('other',))
    def test_cached_group_sets_preserve_order_and_bound(self):
        self.assertEqual(groups_for(iter(['v1','n','n','adj-na'])),groups_for(['adj-na','n','v1']))
        for i in range(2100):self.assertEqual(groups_for([str(i)]),('other',))
        self.assertLessEqual(_groups_for.cache_info().currsize,2048)
    def test_multiclass_and_multiple_readings(self):
        kana=collect_kana([(1,'生','なま'),(1,'生','せい'),(2,'明瞭','めいりょう'),(3,'一','いち')])
        rows=collect_pos(kana,{1:groups_for(['n','adj-na']),2:groups_for(['adj-na']),3:groups_for(['num'])})
        self.assertEqual([r[0] for r in rows['all']],[3,1,2])
        self.assertEqual(rows['noun'],[(1,'生','せい')])
        self.assertEqual([r[0] for r in rows['adj-na']],[1,2])
        self.assertEqual(set(rows),set(POS_KEYS))
