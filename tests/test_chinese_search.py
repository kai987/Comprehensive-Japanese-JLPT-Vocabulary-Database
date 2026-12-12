import json
import hashlib
from pathlib import Path
import tempfile
import unittest

from scripts.chinese_search import write_index, buckets, FILES, REVISION_FILE, validate_capability
from scripts.chinese_search_validate import verify


class ChineseSearchTests(unittest.TestCase):
    def test_revisions_are_bound_to_exact_translation_and_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = root / 'new'
            (base / 'entries').mkdir(parents=True)
            entry = {'id': 1, 'pairs': [{'form': '仮', 'reading': 'かり'}],
                     'senses': [{'id': 2, 'restrictions': [], 'glosses': []}],
                     'translations': [{'master_sense': 2, 'review_status': 'ai_revised_unreviewed',
                                       'glosses': [{'text': ' 临时；暂时 '}]}]}
            refs = [{'id': 1, 'references': [{'glosses': ['未修订']},
                     {'glosses': ['参考'], 'reviewStatus': 'ai_revised_unreviewed'}]}]
            (base / 'entries/1.json').write_text(json.dumps([entry]))
            (base / 'chinese-references.json').write_text(json.dumps(refs))
            manifest = {'version': 'new', **write_index(base)}
            self.assertTrue(validate_capability(manifest))
            self.assertEqual(manifest['chineseSearchRevisions'], 1)
            self.assertEqual(json.loads((base / REVISION_FILE).read_bytes()), [[1, 0, '参考'], [1, 2, '临时;暂时']])
            inventory = {'new/'+name: {'bytes': (base/name).stat().st_size,
                         'sha256': hashlib.sha256((base/name).read_bytes()).hexdigest()}
                         for name in FILES | {REVISION_FILE}}
            self.assertEqual(verify(root, manifest, inventory), inventory)
            for bad in ({'chineseSearchRevisions': 1}, {**manifest, 'chineseSearchRevisions': True}):
                with self.assertRaises(ValueError):
                    validate_capability(bad)
                with self.assertRaises(ValueError):
                    verify(root, bad, inventory)
            inventory['new/'+REVISION_FILE]['sha256'] = '0'*64
            with self.assertRaisesRegex(ValueError, 'revision index differs'):
                verify(root, manifest, inventory)

    def test_full_projection_and_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); version='a'*20; base=root/version
            (base/'entries').mkdir(parents=True)
            def write(name, value):
                (base/name).write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8')
            entry={'id':1,'forms':['準備'],'readings':['じゅんび','べつ'],'pairs':[{'form':'準備','reading':'じゅんび'},{'form':'じゅんび','reading':'じゅんび'},{'form':'準備','reading':'べつ'}],
                   'levels':[{'level':'N1'}],
                   'senses':[{'id':1,'restrictions':[{'type':'stagr','value':'じゅんび'}],
                              'glosses':[{'lang':'zho','text':'准备；預備'}]},
                             {'id':2,'restrictions':[{'type':'stagk','value':'準備'}],
                              'glosses':[{'lang':'eng','text':'prepare'}]}],
                   'translations':[{'master_sense':2,'glosses':[{'text':'准备工作'}]}]}
            write('entries/1.json',[entry])
            write('chinese-supplements.json',[{'id':1,'sense':2,'glosses':['正式准备']}])
            write('chinese-references.json',[{'id':1,'references':[{'glosses':['仅供参考']}]}])
            write('japanese-learning.json',[{'id':1,'sense':2,'explanationZh':'提前准备','pairs':[{'form':'準備','reading':'べつ'}]}])
            manifest={'version':version,**write_index(base)}
            def inventory():
                return {version+'/'+name:{'bytes':(base/name).stat().st_size,'sha256':hashlib.sha256((base/name).read_bytes()).hexdigest()} for name in FILES}
            self.assertEqual(len(verify(root,manifest,inventory())),384)
            rows=json.loads((base/'zh-search/entries/1.json').read_text())
            self.assertEqual(rows[0][0:2],[1,'N1'])
            self.assertEqual(rows[0][2][0], ['準備', 'じゅんび'])
            scopes={(r[0],r[1]):r[2] for r in rows[0][3]}
            self.assertEqual(len(scopes[(2,3)]),1)
            self.assertEqual(rows[0][2][scopes[(2,3)][0]],['準備','べつ'])
            b=ord('备')%128
            self.assertIn(b,buckets('准备工作'))
            p=base/f'zh-search/terms/{b}.json'
            actual=json.loads(p.read_text())
            self.assertTrue(any(r[0]=='准备工作' and [1,2,1] in r[1] for r in actual))
            p.write_text('[]')
            with self.assertRaisesRegex(ValueError,'projection differs'):
                verify(root,manifest,inventory())
