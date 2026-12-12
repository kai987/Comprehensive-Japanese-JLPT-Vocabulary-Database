import json
import tempfile
import unittest
from pathlib import Path

from scripts import english_search as search, public_catalog as catalog
from scripts.english_search_validate import verify


class EnglishSearchTests(unittest.TestCase):
    def test_scoped_pairs_ranking_and_verified_rebuild(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)/'snapshot'
            (base/'entries').mkdir(parents=True)
            entry={'id':1,'forms':['仮令','縦令'],'readings':['たとえ','たとい'],
                   'pairs':[{'form':'仮令','reading':'たとい'},{'form':'縦令','reading':'たとえ'},
                            {'form':'仮令','reading':'たとえ'}],
                   'examples':[{'ja':'一例。','sense':3},{'ja':'一例。','sense':3},{'ja':' '}],
                   'levels':[{'level':'N1'}],
                   'senses':[{'id':3,'restrictions':[{'type':'stagk','value':'縦令'}],
                              'glosses':[{'lang':'eng','text':'Even if'},{'lang':'zho','text':'即使'}]},
                             {'id':6,'glosses':[{'lang':'eng','text':'even now'}]}]}
            (base/'entries/1.json').write_text(json.dumps([entry]))
            manifest={'version':'snapshot',**search.write_index(base)}
            files={'snapshot/'+s:catalog.hash_file(base/s) for s in search.FILES}
            self.assertEqual(len(verify(Path(tmp),manifest,files)),445)
            self.assertEqual(json.loads((base/'en-search/rank.json').read_bytes()),[[1,'N1',[[3,1]]]])
            scopes=dict(json.loads((base/'en-search/pairs/1.json').read_bytes())[0][1])
            self.assertEqual(scopes[3],[['縦令','たとえ']])
            self.assertEqual(scopes[6][0],['仮令','たとえ'])
            for b in search.buckets('Even if'):
                self.assertIn([1,3,0,'Even if'],json.loads((base/f'en-search/terms/{b}.json').read_bytes()))
            files['snapshot/en-search/rank.json']['bytes']+=1
            with self.assertRaisesRegex(ValueError,'projection differs'):
                verify(Path(tmp),manifest,files)

    def test_partial_fields_are_rejected(self):
        self.assertFalse(search.validate_capability({}))
        for value in [{'englishSearch':1},{**search.FIELDS,'englishSearch':True}]:
            with self.assertRaises(ValueError):
                search.validate_capability(value)
