import json,tempfile,unittest,subprocess,io,tarfile,shutil
from pathlib import Path
from datetime import date,timedelta
from unittest.mock import patch
from scripts import public_catalog as pc
from ci import catalog_transport as ct
from scripts.kana_index import GROUPS,shard_name
from scripts.pos_index import POS_KEYS

class PublicCatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/'catalog';self.root.mkdir()
        self.today=date(2026,12,7);self.producer='a'*64;self.version='b'*20
        self.m={'mode':'public','snapshot':'c'*64,'version':self.version,'created':self.today.isoformat(),'entries':1,'levelCount':1,'chineseCount':1,'exampleCount':1,'sources':sorted(pc.SOURCES),'kanaIndex':True,'kanaCounts':{g:int(g=='か') for g in GROUPS},'posIndex':True,'posCounts':{g:int(g in ('all','other')) for g in POS_KEYS}}
        self.write('manifest.json',self.m)
        self.write(self.version+'/entries/1.json',[{'id':1,'forms':['紙'],'readings':['かみ'],'pairs':[{'form':'紙','reading':'かみ'}],'senses':[],'levels':[{'level':'N1'}],'translations':[{}],'examples':[{}]}])
        self.write(self.version+'/search/1.json',[['かみ',1,'紙','かみ','かみ','N1']])
        for i in range(1,6):self.write(self.version+f'/levels/N{i}.json',[[1,'紙','かみ']] if i==1 else [])
        for g in GROUPS:self.write(self.version+'/kana/'+shard_name(g),[[1,'紙','かみ','N1']] if g=='か' else [])
        for g in POS_KEYS:self.write(self.version+'/pos/'+g+'.json',[[1,'紙','かみ','N1']] if g in ('all','other') else [])
        self.limits=patch.object(pc,'MIN_COUNTS',{k:1 for k in pc.MIN_COUNTS});self.limits.start();self.addCleanup(self.limits.stop)
    def write(self,path,value):
        p=self.root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8')
    def seal(self):return pc.seal(self.root,self.producer,self.today)
    def check(self,producer=None,today=None):return pc.check(self.root,producer or self.producer,today or self.today)
    def test_seal_and_restore(self):
        a=self.seal();b=self.check();self.assertEqual(a,b);self.assertEqual(b['entries'],1)
        with self.assertRaisesRegex(ValueError,'producer mismatch'):self.check('d'*64)
        with self.assertRaisesRegex(ValueError,'stale'):self.check(today=self.today+timedelta(days=32))
    def test_corrupt_or_missing_shard(self):
        self.seal()
        self.write(self.version+'/search/1.json',[])
        with self.assertRaisesRegex(ValueError,'checksum mismatch'):self.check()
        (self.root/self.version/'kana'/shard_name('か')).unlink()
        with self.assertRaisesRegex(ValueError,'missing required'):self.check()
    def test_private_or_unexpected_file(self):
        self.seal();(self.root/'private.sqlite').write_bytes(b'private')
        with self.assertRaisesRegex(ValueError,'unexpected public file'):self.check()
    def test_symlink(self):
        self.seal();(self.root/'leak').symlink_to(self.root/'manifest.json')
        with self.assertRaisesRegex(ValueError,'symlink'):self.check()
    def test_incomplete_cold_build(self):
        self.write(self.version+'/kana/'+shard_name('か'),[])
        with self.assertRaisesRegex(ValueError,'kana shard count mismatch'):self.seal()
        self.assertFalse((self.root/pc.INVENTORY).exists())
    def test_private_fields_fail_seal(self):
        p=self.version+'/entries/1.json';r=pc.read_json(self.root/p);r[0]['examEvidence']=[]
        self.write(p,r)
        with self.assertRaisesRegex(ValueError,'unexpected entry fields'):self.seal()
    def test_shell_syntax(self):
        script=Path(__file__).resolve().parents[1]/'scripts'/'build_public_catalog.sh'
        subprocess.run(['bash','-n',str(script)],check=True)

    def add_second_entry(self):
        # Two independent shards, two kana memberships, and different POS.
        self.m.update(entries=2,levelCount=2,chineseCount=2,exampleCount=2)
        self.m['kanaCounts']['き']=1;self.m['posCounts']['all']=2;self.m['posCounts']['verb']=1
        self.write('manifest.json',self.m)
        self.write(self.version+'/entries/2.json',[{'id':2,'forms':['切る'],'readings':['きる'],'pairs':[{'form':'切る','reading':'きる'}],'senses':[{'pos':['v5r']}],'levels':[{'level':'N2'}],'translations':[{}],'examples':[{}]}])
        self.write(self.version+'/kana/'+shard_name('き'),[[2,'切る','きる','N2']])
        self.write(self.version+'/pos/all.json',[[1,'紙','かみ','N1'],[2,'切る','きる','N2']])
        self.write(self.version+'/pos/verb.json',[[2,'切る','きる','N2']])
    def test_compact_pos_requires_exact_legacy_members_and_integer_deltas(self):
        self.add_second_entry()
        self.m.update(pc.lookup_indexes.write_indexes(self.root/self.version, self.m))
        self.write('manifest.json',self.m)
        relative = self.version+'/pos-ids/verb.json'
        for invalid in ([1], [True], [2.0], [0, 2], []):
            self.write(relative,invalid)
            with self.assertRaisesRegex(ValueError,'POS membership differs'):
                self.seal()
        self.write(relative,[2])
        self.assertEqual(self.seal(),self.check())

    def test_parallel_seal_and_check_match_serial_inventory(self):
        self.add_second_entry()
        a=pc.seal(self.root,self.producer,self.today,workers=1)
        inventory=(self.root/pc.INVENTORY).read_bytes();(self.root/pc.INVENTORY).unlink()
        b=pc.seal(self.root,self.producer,self.today,workers=2)
        self.assertEqual(a,b);self.assertEqual(inventory,(self.root/pc.INVENTORY).read_bytes())
        self.assertEqual(a,pc.check(self.root,self.producer,self.today,workers=2))
        self.assertEqual(a,pc.check(self.root,self.producer,self.today,workers=1))
    def test_parallel_worker_rejects_private_fields(self):
        self.add_second_entry()
        p=self.version+'/entries/2.json';r=pc.read_json(self.root/p);r[0]['examEvidence']=[]
        self.write(p,r)
        with self.assertRaisesRegex(ValueError,'unexpected entry fields'):
            pc.seal(self.root,self.producer,self.today,workers=2)
        self.assertFalse((self.root/pc.INVENTORY).exists())
    def test_parallel_worker_rejects_duplicate_entry(self):
        self.add_second_entry()
        p=self.version+'/entries/2.json';r=pc.read_json(self.root/p);self.write(p,r+r)
        with self.assertRaisesRegex(ValueError,'invalid/duplicate entry ID'):
            pc.seal(self.root,self.producer,self.today,workers=2)
        self.assertFalse((self.root/pc.INVENTORY).exists())
    def test_parallel_hash_checks_detect_tampering(self):
        self.add_second_entry();pc.seal(self.root,self.producer,self.today,workers=2)
        self.write(self.version+'/search/1.json',[])
        with self.assertRaisesRegex(ValueError,'checksum mismatch'):
            pc.check(self.root,self.producer,self.today,workers=2)
    def test_invalid_workers(self):
        for n in (True,0,3):
            with self.assertRaisesRegex(ValueError,'workers'):
                pc.seal(self.root,self.producer,self.today,workers=n)
    def test_wrong_pos_membership_rejected(self):
        self.write(self.version+'/pos/noun.json',[[1,'紙','かみ','N1']])
        with self.assertRaisesRegex(ValueError,'POS index membership/order mismatch'):self.seal()

    def add_extensions(self):
        from scripts.browse_index import write_browse_index
        from scripts.chinese_buckets import write_chinese_buckets
        root=self.root/self.version
        kana={g:[r[:3] for r in pc.read_json(root/'kana'/shard_name(g))] for g in GROUPS}
        write_browse_index(root,kana,{1:('other',)},{1:'N1'})
        write_chinese_buckets(root,[],[])
        self.write(self.version+'/chinese-references.json',[]);self.write(self.version+'/chinese-supplements.json',[])
        self.m.update(browseIndex=1,browseBlockSize=960,chineseIndex=1,chineseBucketCount=64,chineseReferenceCount=0,chineseReferenceOnlyCount=0,chineseSupplementCount=0,chineseSupplementEntryCount=0)
        self.write('manifest.json',self.m)

    def test_extension_files_seal_with_full_legacy_indexes(self):
        self.add_extensions();self.assertEqual(self.seal(),self.check())
        (self.root/pc.INVENTORY).unlink()
        path=self.version+'/browse/12363-N1.json';counts=pc.read_json(self.root/path)
        counts[0][2][0][1]='違う';self.write(path,counts)
        with self.assertRaisesRegex(ValueError,'membership or order mismatch'):self.seal()

    def test_extension_capability_and_allowlist_fail_closed(self):
        self.add_extensions();correct=dict(self.m)
        for patch in [{'browseIndex':True},{'browseBlockSize':60},{'chineseIndex':2},{'chineseBucketCount':32}]:
            with self.subTest(patch=patch):
                self.write('manifest.json',{**correct,**patch})
                with self.assertRaisesRegex(ValueError,'capability'):self.seal()
        self.write('manifest.json',correct)
        path=self.version+'/browse/all-all-all-0.json';self.write(path,[])
        with self.assertRaisesRegex(ValueError,'unexpected browse block'):self.seal()
        (self.root/path).unlink()
        (self.root/self.version/'chinese/references/63.json').unlink()
        with self.assertRaisesRegex(ValueError,'missing required'):self.seal()

    def test_transport_roundtrip_and_digest(self):
        self.seal()
        bundle=Path(self.tmp.name)/'transfer';bundle.mkdir()
        info=ct.pack(self.root,bundle/ct.BUNDLE,self.producer,self.today)
        restored=Path(self.tmp.name)/'restored'
        with self.assertRaisesRegex(ValueError,'SHA-256 mismatch'):
            ct.restore(bundle,restored,self.producer,expected_sha='0'*64,today=self.today)
        self.assertFalse(restored.exists())
        self.assertEqual(ct.restore(bundle,restored,self.producer,expected_sha=info['sha256'],today=self.today),self.check())
        self.assertEqual({p.relative_to(self.root):p.read_bytes() for p in self.root.rglob('*.json')},
                         {p.relative_to(restored):p.read_bytes() for p in restored.rglob('*.json')})
        with self.assertRaises(FileExistsError):ct.restore(bundle,restored,self.producer,expected_sha=info['sha256'],today=self.today)
    def test_transport_legacy_compatibility(self):
        self.seal()
        dest=Path(self.tmp.name)/'legacy-download';shutil.copytree(self.root,dest)
        out=Path(self.tmp.name)/'legacy-output'
        with self.assertRaisesRegex(ValueError,'missing compressed'):
            ct.restore(dest,out,self.producer,today=self.today)
        self.assertEqual(ct.restore(dest,out,self.producer,allow_legacy=True,today=self.today),self.check())
    def test_transport_rejects_unsafe_members(self):
        for name,kind in [('../escaped.json',tarfile.REGTYPE),('/absolute.json',tarfile.REGTYPE),('link.json',tarfile.SYMTYPE),('private.sqlite',tarfile.REGTYPE)]:
            with self.subTest(name=name):
                payload=io.BytesIO()
                with tarfile.open(fileobj=payload,mode='w') as t:
                    m=tarfile.TarInfo(name);m.type=kind
                    if kind==tarfile.SYMTYPE:m.linkname='../escaped.json';t.addfile(m)
                    else:m.size=2;t.addfile(m,io.BytesIO(b'{}'))
                payload.seek(0)
                with tempfile.TemporaryDirectory() as temp:
                    with self.assertRaises(ValueError):ct.extract_stream(payload,Path(temp))
    def test_transport_rejects_duplicate_and_oversize(self):
        payload=io.BytesIO()
        with tarfile.open(fileobj=payload,mode='w') as t:
            for _ in range(2):
                m=tarfile.TarInfo('same.json');m.size=2;t.addfile(m,io.BytesIO(b'{}'))
        for limit,message in [(ct.MAX_ARCHIVE_BYTES,'duplicate'),(1,'size budget')]:
            payload.seek(0)
            with tempfile.TemporaryDirectory() as temp,patch.object(ct,'MAX_ARCHIVE_BYTES',limit):
                with self.assertRaisesRegex(ValueError,message):ct.extract_stream(payload,Path(temp))

    def test_transport_member_budget_stays_bounded(self):
        payload=io.BytesIO()
        with tarfile.open(fileobj=payload,mode='w') as t:
            for name in ['first.json','second.json']:
                member=tarfile.TarInfo(name);member.size=2;t.addfile(member,io.BytesIO(b'[]'))
        payload.seek(0)
        with tempfile.TemporaryDirectory() as temp,patch.object(ct,'MAX_MEMBERS',1):
            with self.assertRaisesRegex(ValueError,'too many catalog archive members'):ct.extract_stream(payload,Path(temp))

    def test_chinese_reference_seal_and_counts(self):
        self.m.update(chineseReferenceCount=1,chineseReferenceOnlyCount=0)
        self.write('manifest.json',self.m)
        path=self.version+'/chinese-references.json'
        self.write(path,[{'id':1,'references':[{'sourceSense':0,'status':'unmatched','glosses':['互；相；共；同']}]}])
        self.assertEqual(self.seal(),self.check())
        (self.root/pc.INVENTORY).unlink()
        self.write(path,[{'id':1,'references':[{'sourceSense':0,'status':'identity_conflict','glosses':['wrong']}]}])
        with self.assertRaisesRegex(ValueError,'reference sense or status'):self.seal()
        self.write(path,[{'id':2,'references':[{'sourceSense':0,'status':'unmatched','glosses':['wrong']}]}])
        with self.assertRaisesRegex(ValueError,'unknown entry'):self.seal()

    def test_chinese_candidate_target_and_count(self):
        self.m.update(chineseReferenceCount=1,chineseReferenceOnlyCount=0,chineseCandidateCount=1)
        self.write('manifest.json',self.m)
        entry=self.version+'/entries/1.json'
        rows=pc.read_json(self.root/entry)
        rows[0]['senses']=[{'id':1,'pos':[],'restrictions':[],'glosses':[{'lang':'eng','text':'a'},{'lang':'eng','text':'b'}]}]
        self.write(entry,rows)
        path=self.version+'/chinese-references.json'
        candidate={'sense':1,'method':'overlap_review','sharedGlosses':['a','b']}
        refs=[{'id':1,'references':[{'sourceSense':0,'status':'unmatched','glosses':['参考'],'candidate':candidate}]}]
        self.write(path,refs)
        self.assertEqual(self.seal(),self.check())
        (self.root/pc.INVENTORY).unlink()
        candidate['sense']=2;self.write(path,refs)
        with self.assertRaisesRegex(ValueError,'candidate targets'):self.seal()
        candidate['sense']=1;self.write(path,refs)
        rows[0]['senses'][0]['restrictions']=['reading'];self.write(entry,rows)
        with self.assertRaisesRegex(ValueError,'candidate targets'):self.seal()

    def test_supplement_seal_and_source_fingerprint(self):
        from scripts import chinese_supplements as cs
        self.m.update(chineseSupplementCount=1,chineseSupplementEntryCount=1)
        self.write('manifest.json',self.m)
        rel=self.version+'/entries/1.json'
        row=pc.read_json(self.root/rel)[0]
        row['senses']=[{'id':2,'pos':[],'restrictions':[],'notes':[],'glosses':[{'lang':'eng','text':'paper','kind':None}]}]
        row['translations']=[{'master_sense':1,'glosses':[{'text':'纸'}]}]
        self.write(rel,[row])
        path=self.version+'/chinese-supplements.json'
        supplement={'id':1,'sense':2,'sourceHash':cs.source_hash(1,cs.source_of(row,row['senses'][0])),
                    'glosses':['纸张'],'source':'JMdict','method':'ai_assisted','reviewStatus':'unreviewed'}
        self.write(path,[supplement]);self.assertEqual(self.seal(),self.check())
        (self.root/pc.INVENTORY).unlink()
        supplement['sourceHash']='0'*64;self.write(path,[supplement])
        with self.assertRaisesRegex(ValueError,'supplement target'):self.seal()
