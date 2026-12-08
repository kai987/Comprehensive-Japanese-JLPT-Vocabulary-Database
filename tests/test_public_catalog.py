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
        self.write(self.version+'/entries/1.json',[{'id':1,'forms':['紙'],'readings':['かみ'],'pairs':[{'form':'紙','reading':'かみ'}],'senses':[{'id':1,'pos':[],'restrictions':[],'notes':[],'glosses':[{'lang':'eng','text':'paper','kind':None}]}],'levels':[{'level':'N1'}],'translations':[{'master_sense':1,'source_id':'1','source_sense':0,'glosses':[{'text':'纸'}],'review_status':'source_unreviewed'}],'examples':[{}]}])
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
        self.write(self.version+'/entries/2.json',[{'id':2,'forms':['切る'],'readings':['きる'],'pairs':[{'form':'切る','reading':'きる'}],'senses':[{'id':1,'pos':['v5r'],'restrictions':[],'notes':[],'glosses':[{'lang':'eng','text':'to cut','kind':None}]}],'levels':[{'level':'N2'}],'translations':[{'master_sense':1,'source_id':'2','source_sense':0,'glosses':[{'text':'切'}],'review_status':'source_unreviewed'}],'examples':[{}]}])
        self.write(self.version+'/kana/'+shard_name('き'),[[2,'切る','きる','N2']])
        self.write(self.version+'/pos/all.json',[[1,'紙','かみ','N1'],[2,'切る','きる','N2']])
        self.write(self.version+'/pos/verb.json',[[2,'切る','きる','N2']])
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
        rows[0]['senses'].append({'id':2,'pos':[],'restrictions':[],'glosses':[{'lang':'eng','text':'a'},{'lang':'eng','text':'b'}]})
        self.write(entry,rows)
        path=self.version+'/chinese-references.json'
        candidate={'sense':2,'method':'overlap_review','sharedGlosses':['a','b']}
        refs=[{'id':1,'references':[{'sourceSense':1,'status':'unmatched','glosses':['参考'],'candidate':candidate}]}]
        self.write(path,refs)
        self.assertEqual(self.seal(),self.check())
        (self.root/pc.INVENTORY).unlink()
        candidate['sense']=3;self.write(path,refs)
        with self.assertRaisesRegex(ValueError,'candidate targets'):self.seal()
        candidate['sense']=2;self.write(path,refs)
        rows[0]['senses'][1]['restrictions']=['reading'];self.write(entry,rows)
        with self.assertRaisesRegex(ValueError,'candidate targets'):self.seal()

    def test_supplement_seal_and_source_fingerprint(self):
        from scripts import chinese_supplements as cs
        self.m.update(chineseSupplementCount=1,chineseSupplementEntryCount=1)
        self.write('manifest.json',self.m)
        rel=self.version+'/entries/1.json'
        row=pc.read_json(self.root/rel)[0]
        row['senses'].append({'id':2,'pos':[],'restrictions':[],'notes':[],'glosses':[{'lang':'eng','text':'sheet of paper','kind':None}]})
        self.write(rel,[row])
        path=self.version+'/chinese-supplements.json'
        supplement={'id':1,'sense':2,'sourceHash':cs.source_hash(1,cs.source_of(row,row['senses'][1])),
                    'glosses':['纸张'],'source':'JMdict','method':'ai_assisted','reviewStatus':'unreviewed'}
        self.write(path,[supplement]);self.assertEqual(self.seal(),self.check())
        (self.root/pc.INVENTORY).unlink()
        supplement['sourceHash']='0'*64;self.write(path,[supplement])
        with self.assertRaisesRegex(ValueError,'supplement target'):self.seal()

    def test_aligned_chinese_rejects_invalid_target_source_and_text(self):
        rel=self.version+'/entries/1.json';original=pc.read_json(self.root/rel)[0]
        cases=[('master_sense',2,'aligned target'),('master_sense',True,'aligned target'),
               ('source_id','2','source identity'),('source_sense',-1,'source identity'),
               ('source_sense',True,'source identity'),('glosses',[],'translation text'),
               ('glosses',[{'text':'  '}],'translation text'),('glosses',[{'text':None}],'translation text')]
        for field,value,error in cases:
            with self.subTest(field=field,value=value):
                row=json.loads(json.dumps(original));row['translations'][0][field]=value
                self.write(rel,[row])
                with self.assertRaisesRegex(ValueError,error):self.seal()
                self.assertFalse((self.root/pc.INVENTORY).exists())
        row=json.loads(json.dumps(original));row['senses'][0]['restrictions']=[{'type':'stagr','value':'かみ'}]
        self.write(rel,[row])
        with self.assertRaisesRegex(ValueError,'aligned target'):self.seal()
        row=json.loads(json.dumps(original));row['translations'].append(dict(row['translations'][0]))
        self.write(rel,[row])
        with self.assertRaisesRegex(ValueError,'duplicate Chinese aligned source'):self.seal()

    def test_distinct_source_senses_can_share_aligned_target(self):
        rel=self.version+'/entries/1.json';row=pc.read_json(self.root/rel)[0]
        row['translations'].append({**row['translations'][0],'source_sense':1,'glosses':[{'text':'纸张'}]})
        self.write(rel,[row])
        self.assertEqual(self.seal(),self.check())

    def add_revision(self,eid=1):
        from scripts import chinese_revisions as cr
        row=pc.read_json(self.root/self.version/'entries'/f'{eid}.json')[0]
        sense,translation=row['senses'][0],row['translations'][0]
        revision={'id':eid,'sense':sense['id'],'sourceId':str(eid),'sourceSense':translation['source_sense'],
                  'sourceHash':cr.source_hash(eid,cr.source_of(row,sense,translation)),
                  'originalGlosses':[g['text'] for g in translation['glosses']],
                  'glosses':['修订释义'],'source':'Tomoshi','method':'ai_assisted','reviewStatus':'unreviewed',
                  'reason':'Clarify the source meaning','evidence':['https://www.edrdg.org/']}
        self.m.update(chineseRevisionCount=1,chineseRevisionEntryCount=1);self.write('manifest.json',self.m)
        path=self.version+'/'+cr.FILENAME;self.write(path,[revision])
        return path,revision

    def test_revision_seal_binds_source_and_original_chinese(self):
        path,revision=self.add_revision();entry=self.version+'/entries/1.json'
        original=(self.root/entry).read_bytes()
        self.assertEqual(self.seal(),self.check());self.assertEqual((self.root/entry).read_bytes(),original)
        self.write(path,[{**revision,'sourceHash':'0'*64}])
        with self.assertRaisesRegex(ValueError,'checksum mismatch'):self.check()
        (self.root/pc.INVENTORY).unlink()
        with self.assertRaisesRegex(ValueError,'revision target'):self.seal()
        self.write(path,[revision]);rows=json.loads(original);rows[0]['translations'][0]['glosses']=[{'text':'changed source'}]
        self.write(entry,rows)
        with self.assertRaisesRegex(ValueError,'revision target'):self.seal()
        self.assertFalse((self.root/pc.INVENTORY).exists())

    def test_revision_counts_and_unknown_entry_rejected(self):
        path,revision=self.add_revision()
        for count,entries in [(2,1),(1,0)]:
            with self.subTest(count=count,entries=entries):
                self.m.update(chineseRevisionCount=count,chineseRevisionEntryCount=entries);self.write('manifest.json',self.m)
                with self.assertRaisesRegex(ValueError,'revision count mismatch'):self.seal()
        self.m.update(chineseRevisionCount=1,chineseRevisionEntryCount=1);self.write('manifest.json',self.m)
        self.write(path,[{**revision,'id':2,'sourceId':'2'}])
        with self.assertRaisesRegex(ValueError,'revision contains unknown entry'):self.seal()

    def test_revision_manifest_and_required_sidecar(self):
        path,revision=self.add_revision()
        valid=dict(self.m)
        for changes in [{'chineseRevisionCount':True},{'chineseRevisionEntryCount':-1},{'chineseRevisionEntryCount':2}]:
            with self.subTest(changes=changes):
                self.write('manifest.json',{**valid,**changes})
                with self.assertRaisesRegex(ValueError,'invalid Chinese revision counts'):self.seal()
        missing_pair=dict(valid);del missing_pair['chineseRevisionEntryCount'];self.write('manifest.json',missing_pair)
        with self.assertRaisesRegex(ValueError,'invalid Chinese revision counts'):self.seal()
        self.write('manifest.json',valid);(self.root/path).unlink()
        with self.assertRaisesRegex(ValueError,'missing required catalog files'):self.seal()
        self.write(path,[revision]);legacy={k:v for k,v in valid.items() if not k.startswith('chineseRevision')}
        self.write('manifest.json',legacy)
        with self.assertRaisesRegex(ValueError,'unexpected public file'):self.seal()
        self.m.update(chineseRevisionCount=0,chineseRevisionEntryCount=0);self.write('manifest.json',self.m);self.write(path,[])
        self.assertEqual(self.seal(),self.check())

    def test_parallel_worker_validates_revision_source(self):
        self.add_second_entry();path,revision=self.add_revision(2)
        self.assertEqual(pc.seal(self.root,self.producer,self.today,workers=2),self.check())
        (self.root/pc.INVENTORY).unlink();self.write(path,[{**revision,'sourceHash':'0'*64}])
        with self.assertRaisesRegex(ValueError,'revision target'):
            pc.seal(self.root,self.producer,self.today,workers=2)
        self.assertFalse((self.root/pc.INVENTORY).exists())
