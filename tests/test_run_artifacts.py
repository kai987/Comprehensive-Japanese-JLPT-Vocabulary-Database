import copy
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from ci.run_artifacts import checked_metadata, download, extract


class RunArtifactTests(unittest.TestCase):
    def test_metadata_binds_run_attempt_repo_commit_and_digest(self):
        run = {'id': 12, 'run_attempt': 2, 'head_sha': 'a' * 40,
               'repository': {'full_name': 'owner/repo'}}
        row = {'id': 8, 'name': 'db-cache-12-2', 'expired': False,
               'workflow_run': {'id': 12, 'head_sha': 'a' * 40},
               'size_in_bytes': 500, 'digest': 'sha256:' + 'a' * 64}
        listing = {'total_count': 1, 'artifacts': [row]}
        def check(r=run, data=listing):
            return checked_metadata(r, data, repository='owner/repo', run_id=12,
                                    attempt=2, name='db-cache-12-2')
        self.assertEqual(check(), row)
        for key, value in [('run_attempt', 1), ('head_sha', 'different'),
                           ('repository', {'full_name': 'other/repo'})]:
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    check({**run, key: value})
        for key, value in [('name', 'db-cache-12-1'), ('expired', True),
                           ('digest', None), ('size_in_bytes', 100 * 1024 * 1024),
                           ('workflow_run', {'id': 14, 'head_sha': 'a' * 40})]:
            with self.subTest(key=key):
                altered = copy.deepcopy(listing)
                altered['artifacts'][0][key] = value
                with self.assertRaises(ValueError):
                    check(data=altered)
        with self.assertRaises(ValueError):
            check(data={'total_count': 2, 'artifacts': [row, row]})

    def test_zip_digest_allowlist_and_regular_files_are_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / 'result.zip'
            def make(name='result.json', mode=None):
                with zipfile.ZipFile(archive, 'w') as z:
                    info = zipfile.ZipInfo(name)
                    if mode is not None:
                        info.external_attr = mode << 16
                    z.writestr(info, '{"equivalent":true}')
                return {'id': 7, 'name': 'result', 'size_in_bytes': archive.stat().st_size,
                        'digest': 'sha256:' + hashlib.sha256(archive.read_bytes()).hexdigest()}
            metadata = make()
            out = root / 'valid'
            result = extract(archive, out, metadata, ['result.json'])
            self.assertEqual((out / 'result.json').read_text(), '{"equivalent":true}')
            self.assertEqual(result['artifact_id'], 7)
            with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
                extract(archive, root / 'rejected', {**metadata, 'digest': 'sha256:' + '0' * 64}, ['result.json'])
            for name, mode, reason in (('../result.json', None, 'unexpected'),
                                       ('result.json', 0o120777, 'regular file')):
                metadata = make(name, mode)
                with self.assertRaisesRegex(ValueError, reason):
                    extract(archive, root / 'rejected', metadata, ['result.json'])
                self.assertFalse((root / 'rejected').exists())

    def test_download_preserves_checked_gh_command_and_supplied_deadline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / 'source.zip'
            with zipfile.ZipFile(archive, 'w') as source:
                source.writestr('cold.json', '{"stage":"cold"}')
            raw = archive.read_bytes()
            metadata = {'id': 8, 'name': 'ci-cold-result-12-2', 'size_in_bytes': len(raw),
                        'digest': 'sha256:' + hashlib.sha256(raw).hexdigest()}

            def gh(command, *, stdout, check, timeout):
                self.assertEqual(command, ['gh', 'api', '/repos/owner/repo/actions/artifacts/8/zip'])
                self.assertIs(check, True)
                self.assertEqual(timeout, 2.5)
                stdout.write(raw)

            with patch('ci.run_artifacts.subprocess.run', side_effect=gh) as process:
                receipt = download('owner/repo', metadata, root / 'checked', ['cold.json'], timeout=2.5)
            self.assertEqual(process.call_count, 1)
            self.assertEqual(receipt['artifact_id'], 8)
            self.assertEqual((root / 'checked/cold.json').read_text(), '{"stage":"cold"}')


if __name__ == '__main__':
    unittest.main()
