import copy
from datetime import date
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from scripts import export_cache as cache
from scripts import public_catalog as pc
from scripts import layer_cache
from tests import test_public_catalog
from tests import test_production_build
from scripts import catalog_core,catalog_export,production_build


class StableIdentityTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        (self.root/'scripts').mkdir();(self.root/'requirements.txt').write_text('lxml==6.1.1\n')
        for name in ('catalog_core.py','catalog_export.py','chinese_sense_match.py','chinese_references.py',
                     'chinese-supplements.json','chinese_buckets.py','chinese-corrections.json'):
            (self.root/'scripts'/name).write_text('original\n')
        self.layers={name:{'source':'raw-'+name,'python':'3.12','build':'original'} for name in cache.LAYERS}
        mock=patch.object(cache,'database_identities',side_effect=lambda *args:self.layers)
        mock.start();self.addCleanup(mock.stop)

    def key(self):return cache.fingerprint(cache.identity('source','tomoshi',repo=self.root))

    def test_dynamic_policy_and_reference_changes_preserve_core_identity(self):
        before=self.key()
        for name in ('catalog_export.py','chinese_sense_match.py','chinese_references.py',
                     'chinese-supplements.json','chinese_buckets.py'):
            (self.root/'scripts'/name).write_text('changed\n')
            with self.subTest(name=name):self.assertEqual(before,self.key())

    def test_stable_code_future_modules_dependencies_and_layers_invalidate(self):
        for change in ('stable','new_module','requirements','correction','source','runtime'):
            before=self.key()
            if change=='stable':(self.root/'scripts'/'catalog_core.py').write_text('new stable bytes\n')
            elif change=='new_module':
                directory=self.root/'scripts'/'future';directory.mkdir();(directory/'browse.py').write_text('new index\n')
            elif change=='requirements':(self.root/'requirements.txt').write_text('lxml==6.1.2\n')
            elif change=='correction':(self.root/'scripts'/'chinese-corrections.json').write_text('new aligned correction\n')
            elif change=='source':self.layers['master']['source']='different raw source'
            else:self.layers['master']['python']='3.13'
            with self.subTest(change=change):self.assertNotEqual(before,self.key())


class RealIdentityTests(unittest.TestCase):
    def test_real_layer_dependency_graph_excludes_only_dynamic_changes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);repo=root/'repo';repo.mkdir()
            original=Path(__file__).resolve().parents[1]
            shutil.copytree(original/'scripts',repo/'scripts',ignore=shutil.ignore_patterns('__pycache__','*.pyc','*.pyo'))
            shutil.copyfile(original/'requirements.txt',repo/'requirements.txt')
            source=root/'source';source.mkdir()
            for name in ('JMdict_NG.gz','JMdict_e_NG_examp.gz'):(source/name).write_bytes(name.encode())
            tomoshi=root/'tomoshi.db';tomoshi.write_bytes(b'raw Tomoshi identity')
            with patch.object(layer_cache,'ROOT',repo):
                before=cache.identity(source,tomoshi,repo=repo)
                for name in ('chinese_sense_match.py','chinese_gloss_variants.py','chinese_references.py',
                             'chinese_supplements.py','chinese-supplements.json','chinese_buckets.py'):
                    path=repo/'scripts'/name
                    with path.open('a') as stream:stream.write('\n# dynamic policy change\n')
                    with self.subTest(name=name):self.assertEqual(before,cache.identity(source,tomoshi,repo=repo))
                with (repo/'scripts/chinese.py').open('a') as stream:stream.write('\n# aligned byte change\n')
                self.assertNotEqual(before,cache.identity(source,tomoshi,repo=repo))


class ExportCacheTests(unittest.TestCase):
    def setUp(self):
        self.fixture=test_public_catalog.PublicCatalogTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.root=Path(self.fixture.tmp.name);self.core=self.fixture.root/self.fixture.version
        self.summary={name:copy.deepcopy(self.fixture.m[name]) for name in cache.SUMMARY_FIELDS}
        identity={'schema':1,'kind':'stable-public-core','layers':dict.fromkeys(cache.LAYERS,'a'*64),
                  'code':{'scripts/catalog_core.py':'b'*64}}
        self.cache=cache.ExportCache(self.root/'cache',identity)

    @staticmethod
    def contents(root):
        return {path.relative_to(root).as_posix():path.read_bytes() for path in root.rglob('*') if path.is_file()}

    def test_cold_store_and_warm_restore_are_byte_identical_independent_copies(self):
        destination=self.root/'restored'
        self.assertIsNone(self.cache.load_into(destination))
        self.cache.store_from(self.core,self.summary)
        self.assertEqual(self.cache.load_into(destination,1),self.summary)
        self.assertEqual(self.contents(destination),self.contents(self.core))
        cached=self.cache.path/'entries/1.json';restored=destination/'entries/1.json'
        self.assertNotEqual(cached.stat().st_ino,restored.stat().st_ino)
        old=cached.read_bytes();restored.write_bytes(b'changed staging')
        self.assertEqual(cached.read_bytes(),old)

    def test_corrupt_missing_identity_and_unsafe_cache_are_independent_misses(self):
        for mutation in ('bytes','missing','identity','summary','schema_bool','extra','symlink','deep_directory','manifest_files'):
            self.cache.store_from(self.core,self.summary);manifest=self.cache.path/cache.MANIFEST
            info=json.loads(manifest.read_text());entry=self.cache.path/'entries/1.json'
            if mutation=='bytes':entry.write_bytes(entry.read_bytes()+b' ')
            elif mutation=='missing':entry.unlink()
            elif mutation=='identity':info['identity']['layers']['master']='0'*64
            elif mutation=='summary':info['summary']['entries']=2
            elif mutation=='schema_bool':info['schema']=True
            elif mutation=='extra':(self.cache.path/'private.sqlite').write_bytes(b'private')
            elif mutation=='symlink':entry.unlink();entry.symlink_to(self.core/'entries/1.json')
            elif mutation=='deep_directory':(self.cache.path/'entries'/'nested').mkdir()
            else:info['files']['../outside.json']=info['files']['entries/1.json']
            if mutation in ('identity','summary','schema_bool','manifest_files'):manifest.write_text(json.dumps(info))
            destination=self.root/('restore-'+mutation)
            with self.subTest(mutation=mutation):
                self.assertIsNone(self.cache.load_into(destination,1))
                self.assertFalse(destination.exists())
                self.assertFalse(list(self.root.glob('core-restore-*')))
        # A rejected core never damages the original or prevents a clean rebuild.
        self.cache.store_from(self.core,self.summary)
        self.assertEqual(self.cache.load_into(self.root/'rebuilt',1),self.summary)

    def test_directory_links_and_budget_fail_before_publication(self):
        self.cache.store_from(self.core,self.summary)
        moved=self.root/'real-cache';self.cache.path.rename(moved);self.cache.path.symlink_to(moved,target_is_directory=True)
        self.assertIsNone(self.cache.load_into(self.root/'linked'))
        self.cache.path.unlink();moved.rename(self.cache.path)
        for name,value in (('MAX_BYTES',1),('MAX_MANIFEST_BYTES',1),('MAX_FILES',1)):
            with self.subTest(name=name),patch.object(cache,name,value):
                self.assertIsNone(self.cache.load_into(self.root/name))
                self.assertFalse((self.root/name).exists())

    def test_unknown_source_files_and_nonempty_destination_are_rejected(self):
        (self.core/'chinese-references.json').write_text('[]')
        with self.assertRaisesRegex(ValueError,'unexpected core file'):self.cache.store_from(self.core,self.summary)
        self.assertFalse(self.cache.path.exists())
        destination=self.root/'occupied';destination.mkdir();(destination/'keep').write_text('keep')
        with self.assertRaisesRegex(ValueError,'not empty'):self.cache.load_into(destination)
        self.assertEqual((destination/'keep').read_text(),'keep')

    def test_browse_is_explicitly_bound_to_capability_summary(self):
        directory=self.core/'browse';directory.mkdir();(directory/'all-all.json').write_text('[]')
        with self.assertRaisesRegex(ValueError,'browse capability'):self.cache.store_from(self.core,self.summary)
        summary={**self.summary,'browseIndex':1,'browseBlockSize':960}
        self.cache.store_from(self.core,summary)
        self.assertEqual(self.cache.load_into(self.root/'browse-restored'),summary)

    def test_only_successfully_sealed_public_core_is_saved(self):
        class Clock(date):
            @classmethod
            def today(cls):return date(2026,12,7)
        with patch.object(pc,'date',Clock):
            with self.assertRaisesRegex(ValueError,'inventory missing'):
                self.cache.store_sealed(self.fixture.root,self.fixture.producer)
            self.assertFalse(self.cache.path.exists())
            stable=self.contents(self.core)
            self.fixture.m.update(chineseReferenceCount=0,chineseReferenceOnlyCount=0,chineseCandidateCount=0)
            self.fixture.write('manifest.json',self.fixture.m)
            self.fixture.write(self.fixture.version+'/chinese-references.json',[])
            self.fixture.seal()
            self.cache.store_sealed(self.fixture.root,self.fixture.producer)
            self.assertEqual(self.cache.load_into(self.root/'sealed'),self.summary)
            self.assertEqual(self.contents(self.root/'sealed'),stable)
            self.assertFalse((self.cache.path/'chinese-references.json').exists())
            previous=self.contents(self.cache.path)
            (self.core/'entries/1.json').write_text('[]')
            with self.assertRaisesRegex(ValueError,'checksum mismatch'):
                self.cache.store_sealed(self.fixture.root,self.fixture.producer)
            self.assertEqual(self.contents(self.cache.path),previous)


class ExportCacheBuildTests(unittest.TestCase):
    def setUp(self):
        self.fixture=test_production_build.ProductionBuildTests();self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups);self.root=self.fixture.root
        self.layers=self.root/'layers';self.exports=self.root/'exports'

    def build(self,label):
        return self.fixture.build(1,label,layer_cache=self.layers,export_cache=self.exports)

    def test_production_cold_warm_missing_and_corrupt_are_exactly_equivalent(self):
        uncached,expected=self.fixture.build(1,'uncached')
        cold,actual=self.build('cold')
        self.assertEqual(actual,expected);self.assertFalse(cold['export_cache_reuse'])
        with patch.object(catalog_core,'base_entries',side_effect=AssertionError('warm core must not reassemble entries')):
            warm,actual=self.build('warm')
        self.assertEqual(actual,expected);self.assertTrue(warm['export_cache_reuse'])
        self.assertEqual(warm['layer_reuse'],dict.fromkeys(layer_cache.LAYERS,True))
        for mode in ('missing','corrupt'):
            entry=self.exports/cold['export_cache_key']/'entries/1.json'
            if mode=='missing':entry.unlink()
            else:entry.write_bytes(entry.read_bytes()+b'\n')
            rebuilt,actual=self.build(mode)
            self.assertFalse(rebuilt['export_cache_reuse']);self.assertEqual(actual,expected)
        for key in ('master_counts','example_counts','translation_statuses','note_statuses','manifest','summary'):
            self.assertEqual(uncached[key],warm[key])
        self.assertNotIn('export_cache_key',warm['manifest'])

    def test_dynamic_rebuild_queries_only_reference_and_registered_target_ids(self):
        with sqlite3.connect(self.fixture.tomoshi) as db:
            value=json.loads(db.execute("SELECT data FROM entries WHERE id='1'").fetchone()[0])
            value['senses'][0]['glosses'][0]['text']='unmatched original source'
            db.execute("UPDATE entries SET data=? WHERE id='1'",(json.dumps(value),));db.commit()
        with patch.object(catalog_export,'load_supplements',return_value={}):cold,_=self.build('original')
        original=self.root/'original'/cold['manifest']['version']
        row=json.loads((original/'entries/1.json').read_text())[0]
        record={'id':1,'source':{'forms':row['forms'],'readings':row['readings'],'sense':row['senses'][0]},
                'glosses':['明确的词义'],'method':'ai_assisted','reviewStatus':'unreviewed'}
        with patch.object(catalog_export,'load_supplements',return_value={(1,1):record}), \
             patch.object(catalog_export,'producer_fingerprint',return_value='f'*64), \
             patch.object(catalog_core,'base_entries',side_effect=AssertionError('stable core rebuilt')), \
             patch.object(catalog_export,'base_entries',wraps=catalog_export.base_entries) as entries, \
             patch.object(catalog_export,'chinese_lookup_many',wraps=catalog_export.chinese_lookup_many) as translated:
            warm,_=self.build('dynamic')
        self.assertTrue(warm['export_cache_reuse'])
        self.assertNotEqual(cold['manifest']['version'],warm['manifest']['version'])
        self.assertEqual(warm['manifest']['chineseReferenceOnlyCount'],1)
        self.assertEqual(warm['manifest']['chineseSupplementCount'],1)
        self.assertEqual([call.args[1] for call in entries.call_args_list],[(1,)])
        self.assertEqual([call.args[1] for call in translated.call_args_list],[(1,),(1,)])
        current=self.root/'dynamic'/warm['manifest']['version']
        for directory in cache.CORE_DIRS:
            self.assertEqual(ExportCacheTests.contents(original/directory),ExportCacheTests.contents(current/directory))
        self.assertEqual(json.loads((current/'chinese/supplements/1.json').read_text())[0]['glosses'],['明确的词义'])

    def test_failed_final_seal_never_saves_core_cache(self):
        with patch.object(pc,'MIN_COUNTS',{key:9999 for key in pc.MIN_COUNTS}):
            with self.assertRaisesRegex(ValueError,'catalog below minimum'):
                production_build.build(self.fixture.source,self.fixture.tomoshi,self.root/'failed-work',
                    self.root/'failed',self.fixture.producer,workers=1,export_cache=self.exports)
        self.assertFalse((self.root/'failed').exists());self.assertFalse(self.exports.exists())
