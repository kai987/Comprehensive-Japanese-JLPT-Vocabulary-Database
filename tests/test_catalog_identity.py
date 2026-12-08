import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import catalog_identity as identity,catalog_export,catalog_core
from tests import test_catalog


class CatalogIdentityTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);(self.root/'scripts').mkdir()
        (self.root/'requirements.txt').write_text('lxml==6.1.1\n')
        (self.root/'scripts'/'catalog_common.py').write_text('assembly = 1\n')

    def test_every_new_nested_input_and_dependency_change_invalidates(self):
        first=identity.producer_fingerprint(self.root)
        nested=self.root/'scripts'/'future'/'browse';nested.mkdir(parents=True)
        (nested/'index.py').write_text('index = 1\n')
        second=identity.producer_fingerprint(self.root)
        self.assertNotEqual(first,second)
        (nested/'rules.csv').write_text('rule,value\nnew,1\n')
        third=identity.producer_fingerprint(self.root);self.assertNotEqual(second,third)
        (self.root/'requirements.txt').write_text('lxml==6.1.2\n')
        self.assertNotEqual(third,identity.producer_fingerprint(self.root))
        self.assertIn('scripts/future/browse/rules.csv',identity.producer_inputs(self.root))

    def test_generated_bytecode_does_not_invalidate_but_symlinks_fail(self):
        before=identity.producer_fingerprint(self.root)
        cache=self.root/'scripts'/'__pycache__';cache.mkdir();(cache/'runtime.pyc').write_bytes(b'generated')
        self.assertEqual(before,identity.producer_fingerprint(self.root))
        (self.root/'scripts'/'alias.py').symlink_to(self.root/'requirements.txt')
        with self.assertRaisesRegex(ValueError,'symlinks'):identity.producer_fingerprint(self.root)

    def test_assembly_change_changes_version_without_source_or_manual_marker_change(self):
        fixture=test_catalog.CatalogTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        source_hash=hashlib.sha256(fixture.master.read_bytes()).hexdigest()
        with patch.object(identity,'ROOT',self.root):
            before=catalog_export.export(fixture.master,fixture.root/'first')
            original=catalog_core.base_entries
            def changed(*args,**kwargs):
                for entry in original(*args,**kwargs):
                    entry['senses'][0]['glosses'][0]['text']+=' transformed'
                    yield entry
            # Only the assembly source and its output behavior change. Source
            # data, output schema marker and all other inputs stay identical.
            (self.root/'scripts'/'catalog_common.py').write_text('assembly = 2\n')
            with patch.object(catalog_core,'base_entries',changed):
                after=catalog_export.export(fixture.master,fixture.root/'second')
        self.assertNotEqual(before['version'],after['version'])
        self.assertEqual(source_hash,hashlib.sha256(fixture.master.read_bytes()).hexdigest())
        a=fixture.root/'first'/before['version']/'entries'/'1.json'
        b=fixture.root/'second'/after['version']/'entries'/'1.json'
        self.assertNotEqual(a.read_bytes(),b.read_bytes())
