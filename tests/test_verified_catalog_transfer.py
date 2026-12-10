from datetime import timedelta
import json
from pathlib import Path
import unittest

from ci import verified_catalog_transfer as transfer
from tests import test_public_catalog as catalog_fixture


class VerifiedTransferTests(unittest.TestCase):
    def setUp(self):
        self.fixture = catalog_fixture.PublicCatalogTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.seal()
        self.root = Path(self.fixture.tmp.name)

    def test_complete_roundtrip_and_both_transport_hashes(self):
        f = self.fixture
        bundle = self.root / 'transfer'
        info = transfer.pack(f.root, bundle, f.producer, today=f.today)
        kwargs = {key: info[key] for key in ('bundle_sha256', 'lock_sha256')}
        for key in kwargs:
            with self.subTest(key=key):
                with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
                    transfer.restore(bundle, self.root / 'rejected', f.producer,
                                     **{**kwargs, key: '0' * 64})
                self.assertFalse((self.root / 'rejected').exists())
        output = self.root / 'restored'
        self.assertEqual(transfer.restore(bundle, output, f.producer, **kwargs), f.check())
        self.assertEqual({p.relative_to(f.root): p.read_bytes() for p in f.root.rglob('*.json')},
                         {p.relative_to(output): p.read_bytes() for p in output.rglob('*.json')})

    def test_only_explicit_verified_regression_lock_accepts_old_source(self):
        f = self.fixture
        later = f.today + timedelta(days=100)
        with self.assertRaisesRegex(ValueError, 'stale'):
            transfer.pack(f.root, self.root / 'stale', f.producer, today=later)
        source = {'schema': 1, 'kind': 'source-pair', 'created': f.today.isoformat(),
                  'files': {'JMdict_NG.gz': {'sha256': f.m['snapshot'], 'bytes': 1},
                            'JMdict_e_NG_examp.gz': {'sha256': 'd' * 64, 'bytes': 1}}}
        lock = self.root / 'source-lock.json'
        lock.write_text(json.dumps(source))
        info = transfer.pack(f.root, self.root / 'historical', f.producer,
                             source_lock=lock, today=later)
        self.assertEqual(info['catalog_version'], f.version)
        source['files']['JMdict_NG.gz']['sha256'] = 'e' * 64
        lock.write_text(json.dumps(source))
        with self.assertRaisesRegex(ValueError, 'snapshot/date mismatch'):
            transfer.pack(f.root, self.root / 'wrong-source', f.producer,
                          source_lock=lock, today=later)

    def test_extra_file_and_wrong_producer_are_rejected(self):
        f = self.fixture
        bundle = self.root / 'transfer'
        info = transfer.pack(f.root, bundle, f.producer, today=f.today)
        kwargs = {key: info[key] for key in ('bundle_sha256', 'lock_sha256')}
        with self.assertRaisesRegex(ValueError, 'producer mismatch'):
            transfer.restore(bundle, self.root / 'rejected', 'e' * 64, **kwargs)
        (bundle / 'extra.json').write_text('{}')
        with self.assertRaisesRegex(ValueError, 'unexpected'):
            transfer.restore(bundle, self.root / 'rejected', f.producer, **kwargs)


if __name__ == '__main__':
    unittest.main()
