"""Run-local snapshots tested against caches written by the real exporter."""

import copy
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch

from ci import cache_snapshot as snapshot
from scripts.export_cache import ExportCache
from tests import test_production_build as production_fixture


class CacheSnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # One five-entry production build creates the actual sealed cache
        # protocol, optional browse files and summary. No handmade manifest.
        cls.fixture = production_fixture.ProductionBuildTests()
        cls.fixture.setUp()
        cls.addClassCleanup(cls.fixture.doCleanups)
        cls.generated = cls.fixture.root / 'actual-export-cache'
        report, _ = cls.fixture.build(1, 'actual-sealed-catalog', export_cache=cls.generated)
        cls.key = report['export_cache_key']

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / 'source'
        shutil.copytree(self.generated, self.source)
        self.binding = {'execution_id': '123-1-tested-commit', 'db_seed_sha256': 'a' * 64}
        self.description = snapshot.describe(self.source, self.key, **self.binding)
        self.core_path = self.source / self.key / snapshot.MANIFEST
        self.entry_name = next(name for name in self.description['core']['files'] if name.startswith('entries/'))

    def clone(self, destination, description=None, source=None):
        return snapshot.clone(source or self.source, destination,
                              self.description if description is None else description, **self.binding)

    @staticmethod
    def encoded(value):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode() + b'\n'

    @staticmethod
    def bytes_in(root):
        return {path.relative_to(root).as_posix(): path.read_bytes()
                for path in root.rglob('*') if path.is_file()}

    def fresh(self, label):
        path = self.root / label
        shutil.copytree(self.generated, path)
        return path

    def test_actual_sealed_cache_describes_clones_and_restores_through_production(self):
        snapshot.validate_description(self.description, **self.binding)
        self.assertEqual(self.description['schema'], 2)
        self.assertEqual(self.description['kind'], 'json-core-snapshot')
        self.assertEqual(self.description['parent'], {'kind': 'db-seed-pending', 'sha256': self.binding['db_seed_sha256']})
        self.assertNotIn('seed_reference_sha256', self.description)
        self.assertEqual(self.description['core'], json.loads(self.core_path.read_bytes()))
        self.assertEqual(self.core_path.read_bytes(), self.encoded(self.description['core']))
        self.assertIn(self.key + '/' + snapshot.MANIFEST, self.description['files'])
        destination = self.root / 'restored-cache'
        self.clone(destination)
        self.assertEqual(snapshot.inventory(destination, self.key), self.description['files'])
        self.assertEqual(self.bytes_in(destination), self.bytes_in(self.source))
        restored = self.root / 'production-restored-core'
        cache = ExportCache(destination, self.description['core']['identity'])
        self.assertEqual(cache.load_into(restored, 5), self.description['core']['summary'])
        expected = {name: (self.source / self.key / name).read_bytes()
                    for name in self.description['core']['files']}
        self.assertEqual(self.bytes_in(restored), expected)

    def test_two_consumers_have_independent_inodes_and_mutable_branches(self):
        warm, recovery = self.root / 'warm', self.root / 'recovery'
        self.clone(warm)
        self.clone(recovery)
        for name in self.description['files']:
            states = [(root / name).stat() for root in (self.source, warm, recovery)]
            self.assertEqual(len({(s.st_dev, s.st_ino) for s in states}), 3)
            self.assertTrue(all(s.st_nlink == 1 for s in states))
        (recovery / self.key / self.entry_name).unlink()
        self.assertEqual(snapshot.inventory(self.source, self.key), self.description['files'])
        self.assertEqual(snapshot.inventory(warm, self.key), self.description['files'])
        self.assertIsNotNone(ExportCache(warm, self.description['core']['identity']).load_into(self.root / 'warm-output', 5))
        with redirect_stderr(io.StringIO()):
            self.assertIsNone(ExportCache(recovery, self.description['core']['identity']).load_into(self.root / 'missing-output', 5))

    def test_read_only_snapshot_becomes_a_writable_private_copy(self):
        paths = [self.source, *self.source.rglob('*')]
        def reset_source_modes():
            for path in paths:
                path.chmod(0o700 if path.is_dir() else 0o600)
        self.addCleanup(reset_source_modes)
        for path in paths:
            path.chmod(0o500 if path.is_dir() else 0o400)
        destination = self.root / 'writable-copy'
        self.clone(destination)
        for path in [destination, *destination.rglob('*')]:
            self.assertEqual(path.stat().st_mode & 0o777, 0o700 if path.is_dir() else 0o600)
        for path in paths:
            self.assertEqual(path.stat().st_mode & 0o777, 0o500 if path.is_dir() else 0o400)
        entry = destination / self.key / self.entry_name
        with entry.open('ab') as stream:
            stream.write(b'\n')
        entry.unlink()
        self.assertEqual(snapshot.inventory(self.source, self.key), self.description['files'])

    def test_metadata_only_validation_binds_execution_db_seed_and_exact_schema(self):
        for label, change in (
            ('execution', lambda d: d.__setitem__('execution_id', 'another-run')),
            ('db-seed', lambda d: d['parent'].__setitem__('sha256', 'b' * 64)),
            ('schema-bool', lambda d: d.__setitem__('schema', True)),
            ('schema-float', lambda d: d.__setitem__('schema', 2.0)),
            ('kind', lambda d: d.__setitem__('kind', 'another-cache')),
            ('extra', lambda d: d.__setitem__('unbound', True)),
            ('key', lambda d: d.__setitem__('key', '../outside')),
            ('files-type', lambda d: d.__setitem__('files', [])),
            ('missing-file', lambda d: d['files'].pop(self.key + '/' + self.entry_name)),
        ):
            description = copy.deepcopy(self.description)
            change(description)
            with self.subTest(label=label), self.assertRaises(ValueError):
                snapshot.validate_description(description, **self.binding)
        for binding in ({**self.binding, 'execution_id': ''},
                        {**self.binding, 'execution_id': True},
                        {**self.binding, 'db_seed_sha256': 'A' * 64},
                        {**self.binding, 'db_seed_sha256': True},
                        {**self.binding, 'db_seed_sha256': 'b' * 64}):
            with self.subTest(binding=binding), self.assertRaises(ValueError):
                snapshot.validate_description(self.description, **binding)

    def test_pending_db_parent_requires_exact_fields_kind_and_sha256(self):
        for parent in (
            None, [], True, 'db-seed-pending', {},
            {'kind': 'db-seed-pending'},
            {'sha256': self.binding['db_seed_sha256']},
            {'kind': 'db-seed-pending', 'sha256': self.binding['db_seed_sha256'], 'accepted': True},
            {'kind': 'seed-reference', 'sha256': self.binding['db_seed_sha256']},
            {'kind': 'db-seed', 'sha256': self.binding['db_seed_sha256']},
            {'kind': True, 'sha256': self.binding['db_seed_sha256']},
            {'kind': 'db-seed-pending', 'sha256': 'A' * 64},
            {'kind': 'db-seed-pending', 'sha256': 'a' * 63},
            {'kind': 'db-seed-pending', 'sha256': 'a' * 64 + '\n'},
            {'kind': 'db-seed-pending', 'sha256': True},
            {'kind': 'db-seed-pending', 'sha256': None},
        ):
            description = copy.deepcopy(self.description)
            description['parent'] = parent
            with self.subTest(parent=parent), self.assertRaisesRegex(ValueError, 'pending DB parent'):
                snapshot.validate_description(description, **self.binding)

    def test_legacy_and_mixed_description_protocols_are_rejected(self):
        legacy = copy.deepcopy(self.description)
        legacy['schema'] = 1
        legacy['seed_reference_sha256'] = legacy.pop('parent')['sha256']
        old_schema = {**self.description, 'schema': 1}
        mixed = {**self.description, 'seed_reference_sha256': self.binding['db_seed_sha256']}
        for description in (legacy, old_schema, mixed):
            with self.subTest(schema=description['schema'], keys=sorted(description)), self.assertRaisesRegex(ValueError, 'schema'):
                snapshot.validate_description(description, **self.binding)
            destination = self.root / 'legacy-destination'
            with self.assertRaises(ValueError):
                self.clone(destination, description=description)
            self.assertFalse(destination.exists())

    def test_legacy_and_mixed_keywords_are_rejected_by_all_snapshot_helpers(self):
        old_binding = {'execution_id': self.binding['execution_id'],
                       'seed_reference_sha256': self.binding['db_seed_sha256']}
        destination = self.root / 'legacy-keyword-destination'
        operations = (
            ('describe', lambda **binding: snapshot.describe(self.source, self.key, **binding)),
            ('validate', lambda **binding: snapshot.validate_description(self.description, **binding)),
            ('clone', lambda **binding: snapshot.clone(self.source, destination, self.description, **binding)),
        )
        for name, operation in operations:
            for binding in (old_binding, {**self.binding, **old_binding}):
                with self.subTest(operation=name, keys=sorted(binding)), self.assertRaises(TypeError):
                    operation(**binding)
        self.assertFalse(destination.exists())

    def test_core_key_identity_summary_and_metadata_bytes_are_all_bound(self):
        mutations = (
            ('core-schema', lambda d: d['core'].__setitem__('schema', True)),
            ('identity-schema', lambda d: d['core']['identity'].__setitem__('schema', 1.0)),
            ('layer', lambda d: d['core']['identity']['layers'].__setitem__('master', '0' * 64)),
            ('code-hash', lambda d: d['core']['identity']['code'].__setitem__('requirements.txt', 'x' * 64)),
            ('code-path', lambda d: d['core']['identity']['code'].__setitem__('.', '0' * 64)),
            ('summary', lambda d: d['core']['summary'].__setitem__('entries', True)),
            ('index-count', lambda d: d['core']['summary']['posCounts'].__setitem__('all', 0)),
            ('summary-sha', lambda d: d['core'].__setitem__('summary_sha256', '0' * 64)),
            ('payload-bytes', lambda d: d['core']['files'][self.entry_name].__setitem__('bytes', True)),
            ('payload-sha', lambda d: d['core']['files'][self.entry_name].__setitem__('sha256', 'bad')),
            ('manifest-sha', lambda d: d['files'][self.key + '/' + snapshot.MANIFEST].__setitem__('sha256', '0' * 64)),
        )
        for label, change in mutations:
            description = copy.deepcopy(self.description)
            change(description)
            with self.subTest(label=label), self.assertRaises(ValueError):
                snapshot.validate_description(description, **self.binding)

    def test_path_traversal_aliases_and_nonproduction_names_are_rejected(self):
        for name in ('../outside.json', '/outside.json', './entries/1.json',
                     'entries//1.json', 'entries/../1.json', 'entries/1.json/',
                     'entries\\1.json', 'entries/0001.json', 'entries/1024.json',
                     'search/256.json', 'entries/-1.json', 'levels/N6.json',
                     'pos/unregistered.json', 'kana/invalid.json', 'browse/unknown.json',
                     'entries/\x00.json'):
            description = copy.deepcopy(self.description)
            description['core']['files'][name] = description['core']['files'][self.entry_name]
            with self.subTest(name=name), self.assertRaises(ValueError):
                snapshot.validate_description(description, **self.binding)

    def test_payload_budgets_and_browse_completeness_are_validated_without_files(self):
        for attribute, value in (('MAX_FILES', 1), ('MAX_FILE_BYTES', 0),
                                 ('MAX_BYTES', 1), ('MAX_MANIFEST_BYTES', 1)):
            with self.subTest(attribute=attribute), patch.object(snapshot, attribute, value), self.assertRaises(ValueError):
                snapshot.validate_description(self.description, **self.binding)
        # Even a rehashed descriptor must retain all production count files.
        missing = copy.deepcopy(self.description)
        name = next(name for name in missing['core']['files'] if name.startswith('browse/'))
        del missing['core']['files'][name]
        del missing['files'][self.key + '/' + name]
        encoded = self.encoded(missing['core'])
        missing['files'][self.key + '/' + snapshot.MANIFEST] = {
            'bytes': len(encoded), 'sha256': hashlib.sha256(encoded).hexdigest()}
        with self.assertRaisesRegex(ValueError, 'incomplete snapshot'):
            snapshot.validate_description(missing, **self.binding)

    def test_actual_missing_extra_corrupt_and_unexpected_directory_reject_before_copy(self):
        for label in ('missing', 'extra-payload', 'extra-key', 'extra-file', 'nested', 'corrupt', 'empty-directory'):
            source = self.fresh(label)
            folder = source / self.key
            entry = folder / self.entry_name
            if label == 'missing':
                entry.unlink()
            elif label == 'extra-payload':
                (folder / 'entries/777.json').write_text('[]')
            elif label == 'extra-key':
                (source / ('0' * 64)).mkdir()
            elif label == 'extra-file':
                (folder / 'private.sqlite').write_bytes(b'private')
            elif label == 'nested':
                (folder / 'entries/nested').mkdir()
            elif label == 'empty-directory':
                (source / 'unused').mkdir()
            else:
                entry.write_bytes(entry.read_bytes() + b'\n')
            destination = self.root / (label + '-destination')
            with self.subTest(label=label), self.assertRaises((ValueError, OSError)):
                self.clone(destination, source=source)
            self.assertFalse(destination.exists())
        self.assertFalse(list(self.root.glob('json-snapshot-copy-*')))

    def test_symlinked_root_key_directory_payload_and_manifest_are_rejected(self):
        for label in ('root', 'key', 'directory', 'payload', 'manifest'):
            source = self.fresh('linked-' + label)
            target = (source if label == 'root' else source / self.key if label == 'key'
                      else source / self.key / 'entries' if label == 'directory'
                      else source / self.key / self.entry_name if label == 'payload'
                      else source / self.key / snapshot.MANIFEST)
            moved = self.root / ('real-' + label)
            target.rename(moved)
            target.symlink_to(moved, target_is_directory=moved.is_dir())
            destination = self.root / ('symlink-destination-' + label)
            with self.subTest(label=label), self.assertRaises((ValueError, OSError)):
                self.clone(destination, source=source)
            self.assertFalse(destination.exists())

    @unittest.skipUnless(hasattr(os, 'mkfifo'), 'FIFO checks need POSIX')
    def test_special_files_are_rejected_without_opening_them(self):
        entry = self.source / self.key / self.entry_name
        entry.unlink()
        os.mkfifo(entry)
        with self.assertRaisesRegex(ValueError, 'snapshot file'):
            snapshot.inventory(self.source, self.key)

    def test_duplicate_nonfinite_and_noncanonical_manifest_json_are_rejected(self):
        for label in ('duplicate', 'nonfinite', 'float', 'pretty', 'bad-json'):
            source = self.fresh('json-' + label)
            manifest = source / self.key / snapshot.MANIFEST
            core = copy.deepcopy(self.description['core'])
            if label == 'duplicate':
                manifest.write_bytes(b'{"schema":1,' + self.encoded(core)[1:])
            elif label == 'nonfinite':
                core['summary']['entries'] = float('inf')
                manifest.write_text(json.dumps(core))
            elif label == 'float':
                core['summary']['entries'] = 5.0
                manifest.write_text(json.dumps(core))
            elif label == 'pretty':
                manifest.write_text(json.dumps(core, indent=2))
            else:
                manifest.write_bytes(b'{invalid')
            with self.subTest(label=label), self.assertRaises(ValueError):
                snapshot.inventory(source, self.key)

    def test_existing_symlinked_parent_and_overlapping_destinations_are_never_modified(self):
        occupied = self.root / 'occupied'
        occupied.mkdir()
        (occupied / 'keep').write_bytes(b'keep')
        linked = self.root / 'linked-parent'
        linked.symlink_to(occupied, target_is_directory=True)
        for destination in (occupied, self.source, self.source / 'nested', self.root, linked / 'child'):
            with self.subTest(destination=destination), self.assertRaises(ValueError):
                self.clone(destination)
        self.assertEqual((occupied / 'keep').read_bytes(), b'keep')
        self.assertEqual(snapshot.inventory(self.source, self.key), self.description['files'])

    def test_copy_error_corruption_and_hardlinks_never_publish_partial_snapshot(self):
        original_copy = shutil.copy2
        for mode in ('error', 'corrupt', 'hardlink', 'symlink'):
            def altered_copy(source, destination, *, follow_symlinks=True):
                if mode == 'error':
                    raise OSError('injected copy failure')
                if mode == 'hardlink':
                    os.link(source, destination)
                    return destination
                if mode == 'symlink':
                    Path(destination).symlink_to(source)
                    return destination
                result = original_copy(source, destination, follow_symlinks=follow_symlinks)
                Path(destination).write_bytes(Path(destination).read_bytes() + b'changed')
                return result
            destination = self.root / ('failed-' + mode)
            with self.subTest(mode=mode), patch.object(snapshot.shutil, 'copy2', side_effect=altered_copy):
                with self.assertRaises((ValueError, OSError)):
                    self.clone(destination)
            self.assertFalse(destination.exists())
            self.assertFalse(list(self.root.glob('json-snapshot-copy-*')))
            self.assertEqual(snapshot.inventory(self.source, self.key), self.description['files'])


if __name__ == '__main__':
    unittest.main()
