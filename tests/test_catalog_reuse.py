"""Artifact promotion/reuse must preserve identity, freshness and full hashes."""
import copy
from datetime import timedelta
import json
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch
import warnings
import zipfile

from ci import catalog_reuse as reuse
from ci import catalog_transport as transport
from scripts import public_catalog as pc, chinese_search
from tests import test_public_catalog as catalog_fixture


class CatalogReuseTests(unittest.TestCase):
    # Keep the public Actions job contract independent of the implementation's
    # allowlist so accidentally dropping a mandatory gate cannot repair fixtures.
    full_source_jobs = {'route', 'cold', 'seed', 'quality', 'db-cache',
                        'json-cache (json-warm)', 'json-cache (json-recovery)',
                        'browser', 'full-source'}
    legacy_full_source_jobs = full_source_jobs | {'assemble'}
    assembly_step = 'Require all nine complete and equivalent scenarios'

    def setUp(self):
        self.fixture = catalog_fixture.PublicCatalogTests(methodName='runTest')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root, self.today = self.fixture.root, self.fixture.today
        self.work = self.root.parent
        self.producer = self.fixture.producer
        self.fixture.add_extensions()
        self.manifest = self.fixture.m
        self.manifest.update(japaneseIndex=1, japaneseBucketCount=256,
                             **{name: 0 for name in pc.JAPANESE_COUNTS},
                             japaneseLearning=1, japaneseLearningEntryCount=0, japaneseLearningNoteCount=0,
                             pitchAccent=1, pitchAccentEntryCount=0, pitchAccentPatternCount=0,
                             pitchAccentTargetCount=0)
        for name in pc.JAPANESE_FILES | {'japanese-learning.json', *pc.PITCH_FILES}:
            self.fixture.write(self.fixture.version + '/' + name, [])
        self.manifest.update(pc.english_search.FIELDS)
        for name in pc.english_search.FILES:
            self.fixture.write(self.fixture.version + '/' + name, [])
        self.manifest.update(chinese_search.FIELDS)
        for name in chinese_search.FILES:
            self.fixture.write(self.fixture.version + '/' + name, [])
        self.manifest.update(pc.lookup_indexes.write_indexes(self.root / self.fixture.version, self.manifest))
        self.fixture.write('manifest.json', self.manifest)
        # This transport fixture has every capability/file and exact checksums.
        # Existing public/layer seal suites separately test content semantics.
        self.inventory()
        self.lock = self.work / 'source-lock.json'
        self.lock.write_text(json.dumps({
            'schema': 1, 'kind': 'source-pair', 'created': self.today.isoformat(),
            'files': {'JMdict_NG.gz': {'sha256': self.manifest['snapshot'], 'bytes': 12},
                      'JMdict_e_NG_examp.gz': {'sha256': 'd' * 64, 'bytes': 13}}}))
        self.repository = 'owner/vocabulary'
        self.tree, self.commit, self.head, self.base = (letter * 40 for letter in '1234')
        self.run = {
            'id': 101, 'run_attempt': 2, 'repository': {'full_name': self.repository},
            'head_repository': {'full_name': self.repository}, 'status': 'completed',
            'conclusion': 'success', 'head_sha': self.head, 'head_branch': 'feature',
            'path': reuse.BUILD_WORKFLOW, 'event': 'pull_request',
            # GitHub can return an empty association on a completed PR run.
            'pull_requests': [],
        }
        self.pulls = [{'state': 'closed', 'merged_at': '2026-12-07T12:00:00Z',
                       'merge_commit_sha': '5' * 40,
                       'head': {'sha': self.head, 'repo': {'full_name': self.repository}},
                       'base': {'ref': 'main', 'sha': self.base, 'repo': {'full_name': self.repository}}}]
        self.commit_info = {'sha': self.commit, 'tree': {'sha': self.tree},
                            'parents': [{'sha': self.base}, {'sha': self.head}]}
        self.jobs = self.complete_jobs()
        self.prepared = self.work / 'prepared'
        self.preparation = self.prepare()
        self.archive = self.work / 'artifact.zip'
        self.zip_prepared()

    def complete_jobs(self, *, legacy=False):
        names = self.legacy_full_source_jobs if legacy else self.full_source_jobs
        owner = 'assemble' if legacy else 'full-source'
        return {'total_count': len(names), 'jobs': [
            {'name': name, 'run_id': self.run['id'], 'run_attempt': self.run['run_attempt'],
             'head_sha': self.head, 'status': 'completed', 'conclusion': 'success',
             'steps': ([{'name': self.assembly_step, 'number': 5,
                         'status': 'completed', 'conclusion': 'success'}] if name == owner else [])}
            for name in sorted(names)]}

    def inventory(self):
        files = pc.file_inventory(self.root, self.manifest)
        self.fixture.write(pc.INVENTORY, {'schema': 1, 'producer': self.producer, 'files': files})

    def prepare(self, **changes):
        args = dict(source_lock=self.lock, repository=self.repository, run_id=self.run['id'],
                    run_attempt=self.run['run_attempt'], head_sha=self.head,
                    tested_commit=self.commit, tested_tree=self.tree, today=self.today)
        args.update(changes)
        return reuse.prepare(self.root, self.prepared, self.producer, **args)

    def zip_prepared(self, names=None):
        with zipfile.ZipFile(self.archive, 'w', zipfile.ZIP_STORED) as archive:
            for name in names or [transport.BUNDLE, reuse.RECORD]:
                archive.write(self.prepared / name, name)
        self.artifact = {
            'id': 202, 'name': self.preparation['artifact'], 'expired': False,
            'size_in_bytes': self.archive.stat().st_size,
            'digest': 'sha256:' + pc.hash_file(self.archive)['sha256'],
            'workflow_run': {'id': self.run['id'], 'head_sha': self.head, 'head_branch': 'feature'},
        }

    def restore(self, name='restored', **changes):
        args = dict(repository=self.repository, mode='publish', tree=self.tree,
                    run=self.run, artifact=self.artifact, live=self.manifest,
                    source_lock=self.lock, commit_lookup=lambda value: self.commit_info,
                    jobs=self.jobs, pull_requests=self.pulls, today=self.today)
        args.update(changes)
        return reuse.restore_archive(self.archive, self.work / name, self.producer, **args)

    def main_artifact(self):
        self.zip_prepared([transport.BUNDLE])
        run = copy.deepcopy(self.run)
        run.update(path=reuse.PAGES_WORKFLOW, event='push', head_branch='main')
        artifact = copy.deepcopy(self.artifact)
        artifact['name'] = 'public-catalog-101-2'
        artifact['workflow_run']['head_branch'] = 'main'
        return run, artifact

    def change_record(self, change):
        path = self.prepared / reuse.RECORD
        record = json.loads(path.read_text())
        change(record)
        path.write_text(json.dumps(record))
        self.zip_prepared()

    def test_exact_pr_roundtrip_keeps_all_public_bytes(self):
        self.assertTrue(self.preparation['eligible'])
        result = self.restore()
        self.assertTrue(result['reused'])
        self.assertEqual((result['run_id'], result['run_attempt'], result['artifact_id']), (101, 2, 202))
        self.assertEqual(result['source_snapshot'], self.manifest['snapshot'])
        original = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*.json')}
        restored = self.work / 'restored'
        self.assertEqual(original, {p.relative_to(restored): p.read_bytes() for p in restored.rglob('*.json')})
        self.assertFalse((restored / reuse.RECORD).exists())

    def test_ui_input_can_use_main_pages_with_older_ui_tree(self):
        run, artifact = self.main_artifact()
        self.assertTrue(self.restore(mode='test', tree='9' * 40, run=run, artifact=artifact)['reused'])

    def test_api_run_and_artifact_identity_fail_closed(self):
        cases = [
            ('run', 'status', 'in_progress'), ('run', 'conclusion', 'failure'),
            ('run', 'repository', {'full_name': 'different/repo'}),
            ('run', 'head_repository', {'full_name': 'fork/repo'}),
            ('run', 'path', '.github/workflows/unrelated.yml'),
            ('run', 'event', 'pull_request_target'),
            ('run', 'run_attempt', 3), ('run', 'head_sha', '8' * 40),
            ('artifact', 'expired', True), ('artifact', 'name', 'public-catalog-101-2'),
            ('artifact', 'digest', None), ('artifact', 'size_in_bytes', 1),
            ('artifact', 'digest', 'sha256:' + '0' * 64),
            ('artifact', 'workflow_run', {'id': 999, 'head_sha': self.head, 'head_branch': 'feature'}),
        ]
        for subject, key, value in cases:
            with self.subTest(subject=subject, key=key):
                objects = {'run': copy.deepcopy(self.run), 'artifact': copy.deepcopy(self.artifact)}
                objects[subject][key] = value
                with self.assertRaises(ValueError):
                    self.restore(**objects)
                self.assertFalse((self.work / 'restored').exists())

    def test_test_mode_rejects_pr_and_nonmain_or_untrusted_pages(self):
        run, artifact = self.main_artifact()
        for field, value in [('head_branch', 'feature'), ('path', reuse.BUILD_WORKFLOW),
                             ('event', 'pull_request'), ('conclusion', 'failure')]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.restore(mode='test', run={**run, field: value}, artifact=artifact)

    def test_every_full_source_gate_must_succeed_in_this_attempt(self):
        self.assertEqual(reuse.FULL_SOURCE_JOBS, self.full_source_jobs)
        self.assertEqual(reuse.LEGACY_FULL_SOURCE_JOBS, self.legacy_full_source_jobs)
        for legacy in (False, True):
            expected = self.complete_jobs(legacy=legacy)
            for name in (self.legacy_full_source_jobs if legacy else self.full_source_jobs):
                for change in ('skipped', 'failure', 'cancelled', 'missing', 'duplicate',
                               'wrong-run', 'wrong-attempt', 'wrong-head'):
                    jobs = copy.deepcopy(expected)
                    job = next(row for row in jobs['jobs'] if row['name'] == name)
                    if change == 'duplicate':
                        jobs['jobs'].append(copy.deepcopy(job)); jobs['total_count'] += 1
                    elif change == 'missing':
                        jobs['jobs'].remove(job); jobs['total_count'] -= 1
                    elif change == 'wrong-run':
                        job['run_id'] = 999
                    elif change == 'wrong-attempt':
                        job['run_attempt'] += 1
                    elif change == 'wrong-head':
                        job['head_sha'] = '8' * 40
                    else:
                        job['conclusion'] = change
                    with self.subTest(legacy=legacy, name=name, change=change), self.assertRaises(ValueError):
                        self.restore(jobs=jobs)
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            self.restore(jobs={**self.jobs, 'total_count': 100})

    def test_legacy_standalone_assembly_can_still_promote_exact_public_bytes(self):
        self.assertTrue(self.restore(jobs=self.complete_jobs(legacy=True))['reused'])
        restored = self.work / 'restored'
        self.assertEqual({p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*.json')},
                         {p.relative_to(restored): p.read_bytes() for p in restored.rglob('*.json')})

    def test_assembly_step_must_really_complete_in_its_topology_owner(self):
        for legacy in (False, True):
            for change in ('missing', 'duplicate', 'wrong-owner', 'wrong-name', 'failure',
                           'cancelled', 'skipped', 'in-progress', 'missing-number', 'boolean-number',
                           'missing-steps'):
                jobs = self.complete_jobs(legacy=legacy)
                owner = next(row for row in jobs['jobs'] if row['name'] == ('assemble' if legacy else 'full-source'))
                step = owner['steps'][0]
                if change == 'missing':
                    owner['steps'].clear()
                elif change == 'duplicate':
                    owner['steps'].append(copy.deepcopy(step))
                elif change == 'wrong-owner':
                    other = next(row for row in jobs['jobs'] if row['name'] == 'quality')
                    other['steps'] = owner['steps']; owner['steps'] = []
                elif change == 'wrong-name':
                    step['name'] = 'Upload an already prepared report'
                elif change == 'in-progress':
                    step['status'] = 'in_progress'
                elif change == 'missing-number':
                    del step['number']
                elif change == 'boolean-number':
                    step['number'] = True
                elif change == 'missing-steps':
                    del owner['steps']
                else:
                    step['conclusion'] = change
                with self.subTest(legacy=legacy, change=change), self.assertRaisesRegex(ValueError, 'assembly step'):
                    self.restore(jobs=jobs)
                self.assertFalse((self.work / 'restored').exists())

    def test_removing_legacy_job_without_running_inline_assembly_cannot_promote(self):
        jobs = self.complete_jobs(legacy=True)
        jobs['jobs'] = [job for job in jobs['jobs'] if job['name'] != 'assemble']
        jobs['total_count'] -= 1
        with self.assertRaisesRegex(ValueError, 'assembly step'):
            self.restore(jobs=jobs)

    def test_new_and_legacy_assembly_cannot_be_mixed(self):
        jobs = self.complete_jobs(legacy=True)
        inline = next(job for job in self.jobs['jobs'] if job['name'] == 'full-source')
        next(job for job in jobs['jobs'] if job['name'] == 'full-source')['steps'] = copy.deepcopy(inline['steps'])
        with self.assertRaisesRegex(ValueError, 'assembly step'):
            self.restore(jobs=jobs)
        next(job for job in jobs['jobs'] if job['name'] == 'assemble')['steps'] = []
        with self.assertRaisesRegex(ValueError, 'assembly step'):
            self.restore(jobs=jobs)

    def test_previous_full_graph_cannot_promote_without_new_quality_and_cache_gates(self):
        previous = ('route', 'seed', 'cache (db-cache)', 'cache (json-cache)',
                    'assemble', 'browser', 'full-source')
        jobs = {'total_count': len(previous), 'jobs': [
            {'name': name, 'run_id': self.run['id'], 'status': 'completed', 'conclusion': 'success'}
            for name in previous]}
        with self.assertRaisesRegex(ValueError, 'full-source gate'):
            self.restore(jobs=jobs)

    def test_removed_or_unexpected_jobs_cannot_extend_the_promotion_contract(self):
        for name in ('db-seed', 'json-seed', 'unrelated'):
            jobs = copy.deepcopy(self.jobs)
            jobs['jobs'].append({'name': name, 'run_id': self.run['id'],
                                 'status': 'completed', 'conclusion': 'success'})
            jobs['total_count'] += 1
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'job set'):
                self.restore(jobs=jobs)

    def test_seed_stage_jobs_do_not_substitute_for_the_successful_combined_seed(self):
        jobs = copy.deepcopy(self.jobs)
        jobs['jobs'] = [job for job in jobs['jobs'] if job['name'] != 'seed']
        jobs['jobs'].extend({'name': name, 'run_id': self.run['id'],
                             'status': 'completed', 'conclusion': 'success'}
                            for name in ('db-seed', 'json-seed'))
        jobs['total_count'] = len(jobs['jobs'])
        with self.assertRaisesRegex(ValueError, 'job set'):
            self.restore(jobs=jobs)

    def test_api_tested_commit_tree_and_merge_parents_are_required(self):
        for change in ({'sha': '5' * 40}, {'tree': {'sha': '5' * 40}},
                       {'parents': [{'sha': self.head}]},
                       {'parents': [{'sha': '5' * 40}, {'sha': self.head}]},
                       {'parents': [{'sha': self.base}, {'sha': '5' * 40}]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.restore(commit_lookup=lambda value: {**self.commit_info, **change})
        with self.assertRaisesRegex(ValueError, 'artifact name'):
            self.restore(tree='5' * 40)

    def test_merged_main_pr_association_cannot_be_missing_or_forged(self):
        cases = [None, [], [{**self.pulls[0], 'state': 'open'}],
                 [{**self.pulls[0], 'merged_at': None}],
                 [{**self.pulls[0], 'head': {'sha': self.head, 'repo': {'full_name': 'fork/repo'}}}],
                 [{**self.pulls[0], 'base': {'ref': 'other', 'sha': self.base,
                                           'repo': {'full_name': self.repository}}}]]
        for pulls in cases:
            with self.subTest(pulls=pulls), self.assertRaises(ValueError):
                self.restore(pull_requests=pulls)

    def test_record_cannot_change_run_source_or_complete_inventory(self):
        original = (self.prepared / reuse.RECORD).read_bytes()
        cases = [
            lambda r: r.update(runAttempt=1), lambda r: r.update(testedTree='5' * 40),
            lambda r: r['sourceLock']['value']['files']['JMdict_e_NG_examp.gz'].update(sha256='0' * 64),
            lambda r: r['bundle'].update(sha256='0' * 64),
            lambda r: r['catalog']['manifest'].update(sha256='0' * 64),
            lambda r: r['catalog']['inventory'].update(sha256='0' * 64),
        ]
        for change in cases:
            (self.prepared / reuse.RECORD).write_bytes(original)
            self.change_record(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.restore()
            self.assertFalse((self.work / 'restored').exists())

    def test_producer_mismatch_is_rejected_for_main_ui_input(self):
        run, artifact = self.main_artifact()
        self.producer = 'f' * 64
        with self.assertRaisesRegex(ValueError, 'producer mismatch'):
            self.restore(mode='test', run=run, artifact=artifact)

    def test_expired_regression_is_neither_promoted_nor_restored(self):
        shutil.rmtree(self.prepared)
        result = self.prepare(today=self.today + timedelta(days=32))
        self.assertFalse(result['eligible'])
        self.assertFalse(self.prepared.exists())
        with self.assertRaisesRegex(ValueError, 'stale'):
            self.restore(today=self.today + timedelta(days=32))
        with self.assertRaisesRegex(ValueError, 'future'):
            self.restore(today=self.today - timedelta(days=2))
        self.assertFalse((self.work / 'restored').exists())

    def test_no_older_or_ambiguous_same_date_snapshot_can_replace_live(self):
        for live in ({**self.manifest, 'created': (self.today + timedelta(days=1)).isoformat()},
                     {**self.manifest, 'snapshot': 'e' * 64}):
            with self.subTest(live=live), self.assertRaises(ValueError):
                self.restore(live=live)
            self.assertFalse((self.work / 'restored').exists())
        earlier = {**self.manifest, 'created': (self.today - timedelta(days=1)).isoformat(), 'snapshot': 'e' * 64}
        self.assertTrue(self.restore(live=earlier)['reused'])

    def test_missing_current_layer_cannot_be_used_as_complete_ui_catalog(self):
        for key in list(self.manifest):
            if key.startswith('pitchAccent'):
                del self.manifest[key]
        for name in pc.PITCH_FILES:
            (self.root / self.fixture.version / name).unlink()
        self.fixture.write('manifest.json', self.manifest)
        self.inventory()
        (self.prepared / transport.BUNDLE).unlink()
        transport.pack(self.root, self.prepared / transport.BUNDLE, self.producer, self.today)
        run, artifact = self.main_artifact()
        with self.assertRaisesRegex(ValueError, 'current public layer'):
            self.restore(mode='test', run=run, artifact=artifact)
        self.assertFalse((self.work / 'restored').exists())
        shutil.rmtree(self.prepared)
        with self.assertRaisesRegex(ValueError, 'current public layer'):
            self.prepare()

    def test_full_inventory_rehash_rejects_changed_or_missing_catalog_file(self):
        entry = self.root / self.fixture.version / 'entries/1.json'
        for change in ('changed', 'missing'):
            if change == 'changed':
                entry.write_text('[]')
            else:
                entry.unlink()
            (self.prepared / transport.BUNDLE).unlink()
            # Build deliberately invalid transport bytes without calling pack's
            # check, then bind the genuine outer archive hash to these bytes.
            with subprocess.Popen(['tar', '--format=ustar', '-C', str(self.root), '-cf', '-', '.'],
                                  stdout=subprocess.PIPE) as tar:
                subprocess.run(['zstd', '-q', '-T2', '-3', '-o', str(self.prepared / transport.BUNDLE)],
                               stdin=tar.stdout, check=True)
                tar.stdout.close()
                self.assertEqual(tar.wait(), 0)
            run, artifact = self.main_artifact()
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.restore(mode='test', run=run, artifact=artifact)
            self.assertFalse((self.work / 'restored').exists())

    def test_outer_zip_member_allowlist_and_file_types_are_strict(self):
        for bad in ('extra', 'symlink', 'duplicate'):
            with zipfile.ZipFile(self.archive, 'w') as archive, warnings.catch_warnings():
                warnings.simplefilter('ignore', UserWarning)
                archive.write(self.prepared / transport.BUNDLE, transport.BUNDLE)
                if bad != 'symlink':
                    archive.write(self.prepared / reuse.RECORD, reuse.RECORD)
                member = zipfile.ZipInfo(reuse.RECORD if bad == 'duplicate' else 'extra.json')
                if bad == 'symlink':
                    member = zipfile.ZipInfo(reuse.RECORD)
                    member.create_system = 3
                    member.external_attr = 0o120777 << 16
                archive.writestr(member, b'../outside')
            self.artifact.update(size_in_bytes=self.archive.stat().st_size,
                                 digest='sha256:' + pc.hash_file(self.archive)['sha256'])
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.restore()
            self.assertFalse((self.work / 'restored').exists())

    def test_duplicate_record_json_keys_are_rejected(self):
        path = self.prepared / reuse.RECORD
        path.write_text(path.read_text().replace('{', '{"schema": 99,', 1))
        self.zip_prepared()
        with self.assertRaisesRegex(ValueError, 'duplicate JSON key'):
            self.restore()

    def client(self, run, artifact):
        test = self
        class Client:
            def get(self, path):
                if '/workflows/' in path:
                    return {'workflow_runs': [copy.deepcopy(run)]}
                if path.endswith('/artifacts?per_page=100'):
                    return {'artifacts': [copy.deepcopy(artifact)]}
                if path.endswith('/jobs?per_page=100'):
                    return copy.deepcopy(test.jobs)
                if path.startswith('git/commits/'):
                    return copy.deepcopy(test.commit_info)
                if path.startswith('commits/'):
                    return copy.deepcopy(test.pulls)
                return copy.deepcopy(run)

            def download(self, artifact_id, path):
                shutil.copyfile(test.archive, path)
        return Client()

    def test_network_selection_uses_same_strict_local_archive_verifier(self):
        result = reuse.restore(self.work / 'selected', self.producer, repository=self.repository,
                               mode='publish', tree=self.tree, github=self.client(self.run, self.artifact),
                               fetch_live=lambda repo: self.manifest, source_lock=self.lock, today=self.today)
        self.assertTrue(result['reused'])

    def test_unavailable_corrupt_or_ineligible_optimization_returns_clean_miss(self):
        for problem in ('api', 'live', 'bytes', 'no-candidate', 'failed-gate'):
            client = self.client(self.run, self.artifact)
            live = lambda repo: self.manifest
            if problem == 'api':
                client.get = lambda path: (_ for _ in ()).throw(OSError('API unavailable'))
            elif problem == 'live':
                live = lambda repo: (_ for _ in ()).throw(OSError('live manifest unavailable'))
            elif problem == 'bytes':
                client.download = lambda artifact_id, path: path.write_bytes(b'corrupt archive')
            elif problem == 'no-candidate':
                client = self.client(self.run, {**self.artifact, 'name': 'wrong'})
            else:
                self.jobs['jobs'][0]['conclusion'] = 'skipped'
            output = self.work / ('miss-' + problem)
            result = reuse.restore(output, self.producer, repository=self.repository,
                                   mode='publish', tree=self.tree, github=client, fetch_live=live,
                                   source_lock=self.lock, today=self.today)
            with self.subTest(problem=problem):
                self.assertFalse(result['reused'])
                self.assertTrue(result['reason'])
                self.assertFalse(output.exists())

    def test_github_outputs_have_explicit_boolean_and_single_line_reason(self):
        output = self.work / 'github-output'
        with patch('builtins.print'):
            reuse.emit({'reused': False, 'reason': 'line one\nreused=true'}, output)
        self.assertEqual(output.read_text(), 'reused=false\nreason=line one reused=true\n')


if __name__ == '__main__':
    unittest.main()
