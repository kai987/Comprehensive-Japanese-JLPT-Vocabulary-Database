import gzip,json,tempfile,unittest
from pathlib import Path
from datetime import date,timedelta
from unittest.mock import patch
from scripts import public_sources as ps, recover_public_catalog as rc
from scripts import public_catalog as pc

class SourcePairTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.today=date(2026,12,7)
    def write(self,name,day='2026-12-07',version='1.10'):
        with gzip.open(self.root/name,'wb') as f:f.write(f'<JMdict version="{version}" created="{day}"><entry><ent_seq>1</ent_seq></entry></JMdict>'.encode())
    def test_pair_seal_and_validate(self):
        for n in ps.FILES:self.write(n)
        r=ps.seal(self.root,self.today);self.assertEqual(ps.check(self.root,self.today),r)
        self.write(ps.FILES[0])
        # Gzip timestamps may be identical; modify the payload instead.
        with gzip.open(self.root/ps.FILES[0],'wb') as f:f.write(b'<JMdict version="1.10" created="2026-12-07"><entry><ent_seq>2</ent_seq></entry></JMdict>')
        with self.assertRaisesRegex(ValueError,'checksum'):ps.check(self.root,self.today)
    def test_mixed_and_stale_pairs(self):
        self.write(ps.FILES[0]);self.write(ps.FILES[1],'2026-12-06')
        with self.assertRaisesRegex(ValueError,'dates differ'):ps.seal(self.root,self.today)
        self.write(ps.FILES[1])
        with self.assertRaisesRegex(ValueError,'expired'):ps.seal(self.root,self.today+timedelta(days=32))
    def test_reject_legacy_and_bad_gzip(self):
        self.write(ps.FILES[0],version='1.0');self.write(ps.FILES[1])
        with self.assertRaisesRegex(ValueError,'not NG'):ps.seal(self.root,self.today)
        self.write(ps.FILES[0]);p=self.root/ps.FILES[0];p.write_bytes(p.read_bytes()[:-5])
        with self.assertRaises((OSError,EOFError)):ps.seal(self.root,self.today)

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        v=rc.SEED_VERSION
        self.m={'mode':'public','snapshot':rc.SEED_SNAPSHOT,'version':v,'created':'2026-12-07','entries':1,'levelCount':1,'chineseCount':1,'exampleCount':1,'sources':sorted(pc.SOURCES),'modifications':'test'}
        self.write('manifest.json',self.m)
        self.write(v+'/entries/1.json',[{'id':1,'forms':['紙'],'readings':['かみ'],'pairs':[{'form':'紙','reading':'かみ'}],'senses':[],'levels':[{'level':'N1'}],'translations':[{}],'examples':[{}]}])
        self.write(v+'/search/1.json',[['かみ',1,'紙','かみ','かみ','N1']])
        for i in range(1,6):self.write(v+f'/levels/N{i}.json',[[1,'紙','かみ']] if i==1 else [])
        for obj,attr,value in [(pc,'MIN_COUNTS',{k:1 for k in pc.MIN_COUNTS}),(rc,'SEED_COUNTS',{k:1 for k in rc.SEED_COUNTS})]:
            p=patch.object(obj,attr,value);p.start();self.addCleanup(p.stop)
    def write(self,path,data):
        p=self.root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
    def test_reindex_preserves_snapshot(self):
        r=rc.reindex(self.root,'a'*64,date(2026,12,7));m=pc.read_json(self.root/'manifest.json')
        self.assertEqual(m['snapshot'],self.m['snapshot']);self.assertEqual(m['created'],self.m['created']);self.assertEqual(m['kanaCounts']['か'],1);self.assertNotEqual(m['version'],rc.SEED_VERSION)
        self.assertEqual(pc.check(self.root,'a'*64,date(2026,12,7)),r)
    def test_reject_wrong_snapshot(self):
        self.m['snapshot']='f'*64;self.write('manifest.json',self.m)
        with self.assertRaisesRegex(ValueError,'wrong recovery snapshot'):rc.reindex(self.root,'a'*64,date(2026,12,7))
    def test_wrong_archive_digest(self):
        f=self.root/'bad.zip';f.write_bytes(b'not the verified artifact')
        with self.assertRaisesRegex(ValueError,'digest mismatch'):rc.extract(f,self.root/'out')
    def test_legacy_recovery_never_seals_old_glosses_under_a_revised_producer(self):
        seed=self.root/'seed.zip';seed.write_bytes(b'old artifact')
        output=self.root/'staging'/'catalog'
        before=(self.root/'manifest.json').read_bytes()
        revision={'id':1,'sourceSense':0,'sourceHash':'a'*64,'glosses':['修订'],
                  'reason':'meaning correction','method':'ai_assisted','reviewStatus':'unreviewed'}
        with patch.object(rc,'load_corrections',return_value=[revision]),patch.object(rc,'extract') as extract,patch.object(rc,'seal') as seal:
            with self.assertRaisesRegex(ValueError,'cannot apply registered Chinese revisions'):
                rc.recover(seed,output,'b'*64)
            extract.assert_not_called();seal.assert_not_called()
        self.assertFalse(output.parent.exists())
        self.assertEqual((self.root/'manifest.json').read_bytes(),before)
        # Empty registries still follow the existing archive integrity gate.
        with patch.object(rc,'load_corrections',return_value=[]):
            with self.assertRaisesRegex(ValueError,'digest mismatch'):rc.recover(seed,output,'b'*64)
        self.assertFalse(output.exists())
