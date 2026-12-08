import copy
import gzip
import json
import tempfile
import types
import unittest
from unittest.mock import patch
from datetime import date
from pathlib import Path
from scripts import frozen_validation as fv,public_sources as ps,public_catalog as pc,production_build as pb
from ci import catalog_transport as ct
from benchmarks.historical_context import catalog_context
from tests import test_public_catalog,test_production_build


def source_lock(root,created):
    return {'schema':1,'kind':'source-pair','created':created,
            'files':{name:{'sha256':fv.digest(root/name),'bytes':(root/name).stat().st_size} for name in ps.FILES}}


class FrozenSourceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        for name in ps.FILES:
            with gzip.open(self.root/name,'wb') as stream:stream.write(b'<JMdict version="1.10" created="2000-01-01"><entry/></JMdict>')
        self.lock=source_lock(self.root,'2000-01-01')

    def test_frozen_pair_survives_calendar_time_with_original_metadata(self):
        sealed=ps.seal(self.root,frozen=self.lock)
        self.assertEqual(ps.check(self.root,date(2030,1,1),frozen=self.lock),sealed)
        self.assertEqual(sealed['created'],'2000-01-01')
        with self.assertRaisesRegex(ValueError,'expired'):ps.check(self.root,date(2030,1,1))

    def test_frozen_pair_cannot_accept_wrong_bytes_dates_or_structure(self):
        for mutation in ('hash','size','date','version','truncated'):
            with self.subTest(mutation=mutation):
                lock=copy.deepcopy(self.lock);name=ps.FILES[0];original=(self.root/name).read_bytes()
                try:
                    if mutation=='hash':lock['files'][name]['sha256']='0'*64
                    elif mutation=='size':lock['files'][name]['bytes']+=1
                    elif mutation=='date':lock['created']='2000-01-02'
                    elif mutation=='version':
                        with gzip.open(self.root/name,'wb') as stream:stream.write(b'<JMdict version="1.0" created="2000-01-01"/>')
                        lock=source_lock(self.root,'2000-01-01')
                    else:
                        (self.root/name).write_bytes(original[:-5]);lock=source_lock(self.root,'2000-01-01')
                    with self.assertRaises((ValueError,EOFError,OSError)):ps.inspect_pair(self.root,frozen=lock)
                finally:(self.root/name).write_bytes(original)

    def test_lock_schema_is_explicit_and_strict(self):
        for change in ({'schema':True},{'kind':'ignore-age'},{'created':'2000-1-1'},{'ignore_age':True}):
            lock={**self.lock,**change}
            with self.subTest(change=change),self.assertRaises(ValueError):fv.validate_lock(lock)


class FrozenCatalogTests(unittest.TestCase):
    def setUp(self):
        self.fixture=test_public_catalog.PublicCatalogTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.root=self.fixture.root;self.producer=self.fixture.producer;self.fixture.seal()
        self.lock={'schema':1,'kind':'catalog','created':self.fixture.m['created'],
                   'snapshot':self.fixture.m['snapshot'],'version':self.fixture.version,'producer':self.producer,
                   'inventory_sha256':fv.digest(self.root/pc.INVENTORY)}

    def test_translation_queue_preserves_explicit_historical_context(self):
        from scripts.chinese_supplements import queue
        path=self.fixture.version+'/entries/1.json'
        rows=pc.read_json(self.root/path)
        rows[0]['translations']=[{'master_sense':1,'glosses':[{'text':'纸'}]}]
        self.fixture.write(path,rows)
        (self.root/pc.INVENTORY).unlink()
        self.fixture.seal()
        self.lock['inventory_sha256']=fv.digest(self.root/pc.INVENTORY)
        class Future(date):
            @classmethod
            def today(cls):return cls(2030,1,1)
        with patch.object(pc,'date',Future):
            with self.assertRaisesRegex(ValueError,'stale'):queue(self.root,limit=1)
            result=queue(self.root,limit=1,frozen=self.lock)
        self.assertEqual(result['snapshot'],self.fixture.m['snapshot'])
        self.assertEqual(result['version'],self.fixture.version)

    def test_frozen_catalog_is_bound_to_original_inventory_and_identity(self):
        summary=pc.check(self.root,self.producer,date(2030,1,1),frozen=self.lock)
        self.assertEqual(summary['created'],'2026-12-07')
        with self.assertRaisesRegex(ValueError,'stale'):pc.check(self.root,self.producer,date(2030,1,1))
        for field,value in (('snapshot','0'*64),('created','2026-12-08'),('version','0'*20),
                            ('producer','0'*64),('inventory_sha256','0'*64)):
            with self.subTest(field=field),self.assertRaises(ValueError):
                pc.check(self.root,self.producer,frozen={**self.lock,field:value})

    def test_rewriting_shard_and_inventory_does_not_escape_frozen_pin(self):
        self.fixture.write(self.fixture.version+'/search/1.json',[])
        inventory=pc.read_json(self.root/pc.INVENTORY)
        inventory['files']=pc.file_inventory(self.root,self.fixture.m)
        (self.root/pc.INVENTORY).write_text(json.dumps(inventory))
        with self.assertRaisesRegex(ValueError,'inventory checksum'):pc.check(self.root,self.producer,frozen=self.lock)

    def test_historical_transport_roundtrip_still_checks_compressed_and_content_hashes(self):
        download=Path(self.fixture.tmp.name)/'archive';download.mkdir()
        info=ct.pack(self.root,download/ct.BUNDLE,self.producer,date(2030,1,1),frozen=self.lock)
        output=Path(self.fixture.tmp.name)/'restored'
        with self.assertRaisesRegex(ValueError,'SHA-256 mismatch'):
            ct.restore(download,output,self.producer,expected_sha='0'*64,frozen=self.lock)
        result=ct.restore(download,output,self.producer,expected_sha=info['sha256'],today=date(2030,1,1),frozen=self.lock)
        self.assertEqual(result,pc.check(self.root,self.producer,frozen=self.lock))
        self.assertEqual((output/pc.INVENTORY).read_bytes(),(self.root/pc.INVENTORY).read_bytes())

    def test_old_producer_adapter_is_scoped_and_rejects_wrong_snapshot(self):
        lock={'schema':1,'kind':'source-pair','created':self.lock['created'],'files':{
            name:{'sha256':self.lock['snapshot'] if name==ps.FILES[0] else 'd'*64,'bytes':1} for name in ps.FILES}}
        calls=[]
        def original(root,today=None):
            calls.append(today);return pc.manifest(root,today)
        old=types.SimpleNamespace(manifest=original)
        with catalog_context(old,lock) as options:
            self.assertEqual(options,{})
            self.assertEqual(old.manifest(self.root,date(2030,1,1))['snapshot'],self.lock['snapshot'])
            self.assertEqual(calls,[date(2026,12,7)])
            bad={**self.fixture.m,'snapshot':'f'*64};self.fixture.write('manifest.json',bad)
            with self.assertRaisesRegex(ValueError,'snapshot/date'):old.manifest(self.root)
            self.assertEqual(len(calls),1)
        self.assertIs(old.manifest,original)


class FrozenProductionTests(unittest.TestCase):
    def test_historical_build_uses_explicit_context_and_preserves_freshness_default(self):
        fixture=test_production_build.ProductionBuildTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        for name in ps.FILES:
            path=fixture.source/name
            with gzip.open(path,'rt') as stream:xml=stream.read()
            with gzip.open(path,'wt') as stream:stream.write(xml.replace(date.today().isoformat(),'2000-01-01',1))
        lock=source_lock(fixture.source,'2000-01-01');ps.seal(fixture.source,frozen=lock)
        out=fixture.root/'historical'
        report=pb.build(fixture.source,fixture.tomoshi,fixture.root/'work',out,fixture.producer,workers=1,expected_entries=5,frozen=lock)
        self.assertEqual(pc.check(out,fixture.producer,frozen=lock),report['summary'])
        with self.assertRaisesRegex(ValueError,'stale'):pc.check(out,fixture.producer)
        invalid=copy.deepcopy(lock);invalid['files'][ps.FILES[0]]['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'checksum'):
            pb.build(fixture.source,fixture.tomoshi,fixture.root/'invalid-work',fixture.root/'invalid',fixture.producer,workers=1,frozen=invalid)
        self.assertFalse((fixture.root/'invalid-work').exists())
