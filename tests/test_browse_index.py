import json,tempfile,unittest
from pathlib import Path
from scripts.browse_index import BLOCK_SIZE,write_browse_index,validate_browse_index,allowed_file
from scripts.kana_index import GROUPS,shard_name
from scripts.pos_index import POS_KEYS
from scripts.chinese_buckets import write_chinese_buckets,validate_chinese_buckets

class BrowseIndexTests(unittest.TestCase):
    def test_every_combination_preserves_legacy_pairs_order_and_block_boundaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);version='b'*20;dest=root/version;dest.mkdir();(dest/'kana').mkdir();(dest/'pos').mkdir()
            kana={g:[] for g in GROUPS}
            kana['あ']=[(i,'語'+str(i),'あ'+str(i)) for i in range(1,1023)]
            kana['せ']=[(2000,'生','せい')];kana['な']=[(2000,'生','なま')]
            tags={i:('noun',) if i<=961 else ('verb','adj-na') for i in range(1,1023)};tags[2000]=('noun',)
            levels={i:'N1' for i in range(1,961)};levels[2000]='N2'
            all_rows=[];seen=set()
            for group in GROUPS:
                rows=[[*r,levels.get(r[0],'')] for r in kana[group]]
                (dest/'kana'/shard_name(group)).write_text(json.dumps(rows,ensure_ascii=False))
                for row in rows:
                    if row[0] not in seen:all_rows.append(row);seen.add(row[0])
            (dest/'pos/all.json').write_text(json.dumps(all_rows,ensure_ascii=False))
            result=write_browse_index(dest,kana,tags,levels)
            files={p.relative_to(root).as_posix() for p in dest.rglob('*.json')}
            checked=validate_browse_index(root,{'version':version},files,tags)
            self.assertEqual(checked['combinations'],48*6*len(POS_KEYS));self.assertEqual(checked['files'],result['files'])
            count=lambda name:json.loads((dest/'browse'/name).read_text())
            n1=count('all-N1.json')[0]
            self.assertEqual(n1[:2],['all',BLOCK_SIZE]);self.assertEqual(n1[2],all_rows[:960])
            self.assertEqual(count('12354-all-noun-0.json'),all_rows[:960])
            self.assertEqual(count('12354-all-noun-1.json'),[all_rows[960]])
            # A different reading group must retain its own valid display pair.
            self.assertEqual(count('12394-N2.json')[0][2],[[2000,'生','なま','N2']])
            self.assertEqual(count('all-N2.json')[0][2],[[2000,'生','せい','N2']])
            path=dest/'browse/12354-all-noun-0.json';old=path.read_text();rows=json.loads(old);rows[0],rows[1]=rows[1],rows[0];path.write_text(json.dumps(rows))
            with self.assertRaisesRegex(ValueError,'membership or order mismatch'):validate_browse_index(root,{'version':version},files,tags)
            path.write_text(old)
            extra=version+'/browse/other-N5-all-0.json';(root/extra).write_text('[]')
            with self.assertRaisesRegex(ValueError,'unexpected browse block'):validate_browse_index(root,{'version':version},files|{extra},tags)
            for name in ['../all-all.json','all-N6.json','all-all-all-01.json','all-all-all-99999.json','12355-all.json','all-all-unknown-0.json']:
                self.assertFalse(allowed_file(name,219427),name)

    def test_chinese_buckets_preserve_all_original_rows_and_empty_buckets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);version='c'*20;dest=root/version;dest.mkdir()
            refs=[{'id':i,'references':[{'sourceSense':0,'status':'unmatched','glosses':['参考']}]} for i in [1,2,65]]
            supplements=[{'id':65,'sense':1},{'id':65,'sense':2},{'id':130,'sense':1}]
            result=write_chinese_buckets(dest,refs,supplements);self.assertEqual(result['files'],129)
            files={p.relative_to(root).as_posix() for p in dest.rglob('*.json')}
            self.assertEqual(validate_chinese_buckets(root,{'version':version},files,refs,supplements),{'files':129,'buckets':64})
            index=json.loads((dest/'chinese/index.json').read_text())
            self.assertEqual(index[1],[1,2,2,1]);self.assertEqual(index[2],[2,1,1,1]);self.assertEqual(index[3],[3,0,0,0])
            self.assertEqual((dest/'chinese/references/3.json').read_text(),'[]')
            path=dest/'chinese/references/1.json';path.write_text(json.dumps([refs[2],refs[0]]))
            with self.assertRaisesRegex(ValueError,'differs from full sidecar'):validate_chinese_buckets(root,{'version':version},files,refs,supplements)
            changed=json.loads(json.dumps([refs[0],refs[2]]));changed[0]['id']=True;path.write_text(json.dumps(changed))
            with self.assertRaisesRegex(ValueError,'differs from full sidecar'):validate_chinese_buckets(root,{'version':version},files,refs,supplements)
