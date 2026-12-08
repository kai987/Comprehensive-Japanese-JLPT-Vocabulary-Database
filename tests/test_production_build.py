import gzip,json,sqlite3,tempfile,unittest
from contextlib import closing
from datetime import date
from pathlib import Path
from unittest.mock import patch
from scripts import production_build as pb,public_catalog as pc,chinese,layer_cache as lc

class ProductionBuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.source=self.root/'source';self.source.mkdir()
        self.tomoshi=self.root/'tomoshi.sqlite';self.producer='a'*64
        root=f'<JMdict version="1.10" created="{date.today().isoformat()}">'
        header='<!DOCTYPE JMdict [<!ENTITY n "noun">]>'+root
        master=[];examples=[]
        with closing(sqlite3.connect(self.tomoshi)) as db:
            db.executescript("""CREATE TABLE table_licenses(table_name,license,source_db,attribution);
                CREATE TABLE entries(id TEXT PRIMARY KEY,data);
                CREATE TABLE zh_defs(entry_id,locale,data);
                CREATE TABLE vocab_jlpt(entry_id,level);
                CREATE TABLE cn_contrast(cn,summary,items,pitfall,pitfall_tokens,locale);""")
            for table in chinese.NOTE_TABLES[:-1]:db.execute(f'CREATE TABLE {table}(entry_id,locale,data)')
            for table in ('entries','zh_defs','vocab_jlpt',*chinese.NOTE_TABLES):
                db.execute('INSERT INTO table_licenses VALUES(?,?,?,?)',(table,'CC-BY-SA-4.0','fixture','credit'))
            for i in range(1,6):
                form=f'語{i}';reading=f'ご{i}';gloss=f'word {i}'
                start=f'<entry><ent_seq>{i}</ent_seq><k_ele><keb>{form}</keb></k_ele><r_ele><reb>{reading}</reb></r_ele><sense><pos>&n;</pos><gloss>{gloss}</gloss>'
                master.append(start+'</sense></entry>')
                examples.append(start+f'<example><ex_srce exsrc_type="tat">{i}</ex_srce><ex_text>{form}</ex_text><ex_sent xml:lang="jpn">{form}。</ex_sent><ex_sent xml:lang="eng">{gloss}.</ex_sent></example></sense></entry>')
                data={'id':str(i),'kanji':[{'text':form}],'kana':[{'text':reading}],'senses':[{'pos':['noun'],'glosses':[{'lang':'eng','text':gloss}]}]}
                tr={'senses':{'0':{'glosses':[{'text':f'词{i}'}]}}}
                db.execute('INSERT INTO entries VALUES(?,?)',(str(i),json.dumps(data)))
                db.execute('INSERT INTO zh_defs VALUES(?,?,?)',(str(i),'zh-CN',json.dumps(tr)))
                db.execute('INSERT INTO vocab_jlpt VALUES(?,?)',(str(i),f'N{i}'))
            db.commit()
        for name,items in [('JMdict_NG.gz',master),('JMdict_e_NG_examp.gz',examples)]:
            with gzip.open(self.source/name,'wb') as f:f.write((header+''.join(items)+'</JMdict>').encode())
        self.limits=patch.object(pc,'MIN_COUNTS',{k:1 for k in pc.MIN_COUNTS});self.limits.start();self.addCleanup(self.limits.stop)
    def build(self,workers,label,**kwargs):
        out=self.root/label
        report=pb.build(self.source,self.tomoshi,self.root/(label+'-work'),out,self.producer,workers=workers,expected_entries=5,**kwargs)
        self.assertEqual(pc.check(out,self.producer),report['summary'])
        self.assertFalse(list(out.rglob('*.sqlite')))
        return report,json.loads((out/pc.INVENTORY).read_text())
    def test_parallel_serial_match(self):
        a,inv_a=self.build(1,'serial');b,inv_b=self.build(2,'parallel')
        self.assertEqual(inv_a,inv_b)
        for key in ('master_counts','example_counts','translation_statuses','note_statuses','manifest','summary'):
            self.assertEqual(a[key],b[key])
        self.assertEqual(b['workers'],2)
        self.assertEqual(b['translation_statuses']['sense_statuses'],{'aligned_candidate':5})
    def test_failed_worker_never_publishes(self):
        with closing(sqlite3.connect(self.tomoshi)) as db:
            db.execute("UPDATE table_licenses SET license='not allowed' WHERE table_name='entries'");db.commit()
        with self.assertRaisesRegex(ValueError,'license not allowlisted'):
            pb.build(self.source,self.tomoshi,self.root/'failed-work',self.root/'failed',self.producer,workers=2)
        self.assertFalse((self.root/'failed').exists())
        self.assertFalse(list(self.root.glob('catalog-build-*')))
    def test_seal_failure_and_existing_output(self):
        good,_=self.build(1,'existing')
        with self.assertRaises(FileExistsError):
            pb.build(self.source,self.tomoshi,self.root/'unused',self.root/'existing',self.producer,workers=2)
        self.assertEqual(pc.check(self.root/'existing',self.producer),good['summary'])
        with patch.object(pc,'MIN_COUNTS',{k:9999 for k in pc.MIN_COUNTS}):
            with self.assertRaisesRegex(ValueError,'catalog below minimum'):
                pb.build(self.source,self.tomoshi,self.root/'seal-work',self.root/'unsealed',self.producer,workers=1)
        self.assertFalse((self.root/'unsealed').exists())
        self.assertFalse(list(self.root.glob('catalog-build-*')))

    def test_layer_cache_cold_warm_and_corrupt_recovery(self):
        cache=self.root/'layers'
        original,inv=self.build(1,'uncached')
        cold,cold_inv=self.build(2,'cold',layer_cache=cache)
        self.assertEqual(cold['layer_reuse'],dict.fromkeys(lc.LAYERS,False))
        warm,warm_inv=self.build(2,'warm',layer_cache=cache)
        self.assertEqual(warm['layer_reuse'],dict.fromkeys(lc.LAYERS,True))
        self.assertEqual(inv,cold_inv);self.assertEqual(inv,warm_inv)
        for k in ('master_counts','example_counts','translation_statuses','note_statuses','manifest','summary'):
            self.assertEqual(original[k],warm[k])
        layers=lc.LayerCache(cache,self.source,self.tomoshi)
        (layers.path('examples')/lc.DB).write_bytes(b'corrupt')
        repaired,rep_inv=self.build(2,'repaired',layer_cache=cache)
        self.assertEqual(repaired['layer_reuse'],{'master':True,'examples':False,'chinese':True})
        self.assertEqual(rep_inv,inv)
    def test_layer_keys_invalidate_only_affected_sources(self):
        before=lc.LayerCache(self.root/'layers',self.source,self.tomoshi)
        with gzip.open(self.source/'JMdict_e_NG_examp.gz','rb') as f:xml=f.read()
        with gzip.open(self.source/'JMdict_e_NG_examp.gz','wb') as f:f.write(xml.replace(b'word 1.',b'new example.'))
        after=lc.LayerCache(self.root/'layers',self.source,self.tomoshi)
        self.assertEqual(before.key('master'),after.key('master'))
        self.assertEqual(before.key('chinese'),after.key('chinese'))
        self.assertNotEqual(before.key('examples'),after.key('examples'))
        with closing(sqlite3.connect(self.tomoshi)) as db:
            db.execute("UPDATE zh_defs SET data=? WHERE entry_id='1'",(json.dumps({'senses':{'0':{'glosses':[{'text':'changed'}]}}}),));db.commit()
        changed=lc.LayerCache(self.root/'layers',self.source,self.tomoshi)
        self.assertEqual(after.key('master'),changed.key('master'))
        self.assertEqual(after.key('examples'),changed.key('examples'))
        self.assertNotEqual(after.key('chinese'),changed.key('chinese'))
    def test_layer_cache_report_corruption_and_wrong_identity(self):
        cache=self.root/'layers';_,inv=self.build(1,'seed',layer_cache=cache)
        layers=lc.LayerCache(cache,self.source,self.tomoshi)
        p=layers.path('master')/lc.MANIFEST
        data=json.loads(p.read_text());data['report']['entries']=99;p.write_text(json.dumps(data))
        p=layers.path('chinese')/lc.MANIFEST
        data=json.loads(p.read_text());data['identity']['source']='wrong';p.write_text(json.dumps(data))
        result,out=self.build(1,'recovered',layer_cache=cache)
        self.assertEqual(result['layer_reuse'],{'master':False,'examples':True,'chinese':False})
        self.assertEqual(inv,out)

    def test_unmatched_reference_preserves_aligned_fields_and_signature_inputs(self):
        with closing(sqlite3.connect(self.tomoshi)) as db:
            raw=json.loads(db.execute("SELECT data FROM entries WHERE id='1'").fetchone()[0])
            raw['senses'][0]['glosses'][0]['text']='different source gloss'
            db.execute("UPDATE entries SET data=? WHERE id='1'",(json.dumps(raw),));db.commit()
        report,inventory=self.build(2,'references')
        root=self.root/'references'/report['manifest']['version']
        self.assertEqual(report['manifest']['chineseReferenceCount'],1)
        self.assertEqual(report['manifest']['chineseReferenceOnlyCount'],1)
        self.assertEqual(report['manifest']['chineseCount'],4)
        refs=json.loads((root/'chinese-references.json').read_text())
        self.assertEqual(refs,[{'id':1,'references':[{'sourceSense':0,'status':'unmatched','glosses':['词1']}]}])

    def test_restricted_proposal_exports_proof_without_promoting_alignment(self):
        path=self.source/'JMdict_NG.gz'
        with gzip.open(path,'rt') as f:xml=f.read()
        with gzip.open(path,'wt') as f:f.write(xml.replace('<gloss>word 1</gloss>','<stagr>ご1</stagr><gloss>word 1</gloss>',1))
        report,_=self.build(1,'scoped-reference')
        manifest=report['manifest'];root=self.root/'scoped-reference'/manifest['version']
        self.assertEqual(report['translation_statuses']['sense_statuses'],{'restricted_review':1,'aligned_candidate':4})
        self.assertEqual((manifest['chineseCount'],manifest['chineseReferenceOnlyCount'],manifest['chineseCandidateCount']),(4,1,1))
        ref=json.loads((root/'chinese-references.json').read_text())[0]['references'][0]
        self.assertEqual(ref['status'],'restricted_review');self.assertEqual(ref['candidate']['method'],'restricted_exact')
        self.assertEqual(ref['candidate']['restrictions'],[{'type':'stagr','value':'ご1'}])
        entry=json.loads((root/'entries/1.json').read_text())[0]
        self.assertEqual(entry['translations'],[])
        self.assertEqual(ref['candidate']['sourcePairs'],[{'form':'ご1','reading':'ご1'},{'form':'語1','reading':'ご1'}])
        entry=json.loads((root/'entries/1.json').read_text())[0]
        self.assertEqual(entry['translations'],[])
        self.assertNotIn('chineseReferences',entry)
