import json,tempfile,unittest
from pathlib import Path
from scripts.json_shards import JsonShards

class JsonShardsTests(unittest.TestCase):
    def test_exact_bytes_interleaving_large_rows_and_empty_buckets(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); writer=JsonShards(root,8,17); expected={}
            for i in range(250):
                bucket=i%5; row={'id':i,'word':'漢字𠮷"\\\n'+('あ'*i),'values':[None,True,i]}
                expected.setdefault(bucket,[]).append(row);writer.add(bucket,row)
                self.assertTrue(all(len(b)<=17 for b in writer.buffers.values()))
            writer.finish()
            self.assertEqual({p.name for p in root.iterdir()},{f'{n}.json' for n in expected})
            for n,rows in expected.items():
                self.assertEqual((root/f'{n}.json').read_bytes(),json.dumps(rows,ensure_ascii=False,separators=(',',':')).encode())
            with self.assertRaises(ValueError):writer.add(0,{})
            with self.assertRaises(ValueError):writer.finish()
    def test_invalid_buckets(self):
        with tempfile.TemporaryDirectory() as temp:
            writer=JsonShards(temp,2)
            for b in [-1,2,True]:
                with self.assertRaises(ValueError):writer.add(b,{})
