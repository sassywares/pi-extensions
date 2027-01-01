"""Offline exercise of the hosted policy. Only npm pack runs, never npm publish."""

from contextlib import chdir
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

import scoop

SHA, BEFORE, TIP, HOST, BASE_SHA, NEXT_SHA = (c * 40 for c in 'abcdef')


def ref(number, commit):
    return {'ref': 'refs/tags/v' + number, 'object': {'type': 'commit', 'sha': commit}}


def published(number, integrity, commit):
    return {'name': scoop.PACKAGE, 'version': number, 'gitHead': commit, 'dist': {'integrity': integrity}}


class Responses(unittest.TestCase):
    def test_only_authoritative_404_means_missing(self):
        with patch.object(scoop, 'build_opener') as opener, patch.dict(os.environ, GH_TOKEN='fixture'):
            for url, body in [(scoop.TAG_URL + '1.2.3', {'message': 'Not Found'}),
                              (scoop.PACKUMENT, {'error': 'Not found'})]:
                def error(status, payload, endpoint=url):
                    return HTTPError(endpoint, status, '', {}, io.BytesIO(json.dumps(payload).encode()))
                opener.return_value.open.side_effect = error(404, body)
                self.assertIs(scoop.request(url), scoop.MISSING)
                for failure in [error(404, {}), error(404, body, 'wrong'), error(500, body)]:
                    opener.return_value.open.side_effect = failure
                    with self.assertRaises(HTTPError):
                        scoop.request(url)

    def test_tarball_errors_are_not_absence(self):
        url = 'https://registry.npmjs.org/@sassywares/pi-scoop/-/pi-scoop-1.2.3.tgz'
        missing = b'{"error":"Not found"}'
        with patch.object(scoop, 'build_opener') as opener:
            for endpoint, status, body in [(url, 404, b'{}'), (url + '?wrong', 404, missing),
                                           (url, 503, missing), (url, 302, missing)]:
                opener.return_value.open.side_effect = HTTPError(endpoint, status, '', {}, io.BytesIO(body))
                with self.subTest(endpoint=endpoint, status=status), self.assertRaises(HTTPError):
                    scoop.installable('1.2.3', scoop.digest(b''))
            opener.return_value.open.side_effect = None
            response = opener.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = b'x' * (scoop.LIMIT + 1)
            with self.assertRaisesRegex(ValueError, 'oversized'):
                scoop.installable('1.2.3', scoop.digest(b''))
            response.read.assert_called_once_with(scoop.LIMIT + 1)

    def test_malformed_success_is_not_absence(self):
        with patch.object(scoop, 'build_opener') as opener, patch.dict(os.environ, GH_TOKEN='fixture'):
            response = MagicMock(status=200, headers={})
            opener.return_value.open.return_value.__enter__.return_value = response
            for body in [b'null', b'false', b'1', b'"Not found"', b'{"a":1,"a":2}', b'{']:
                response.read.return_value = body
                with self.subTest(body=body), self.assertRaises(ValueError):
                    scoop.request(scoop.PACKUMENT)
            response.status = 202
            response.read.return_value = b'{}'
            with self.assertRaisesRegex(ValueError, 'status'):
                scoop.request(scoop.PACKUMENT)

    def test_metadata_reads_are_bounded_even_for_missing_responses(self):
        limit = 64
        with patch.object(scoop, 'build_opener') as opener, patch.object(scoop, 'METADATA_LIMIT', limit), \
                patch.dict(os.environ, GH_TOKEN='fixture'):
            open_request = opener.return_value.open
            response = MagicMock(status=200, headers={})
            open_request.return_value.__enter__.return_value = response
            response.read.return_value = b'{}'.ljust(limit)
            self.assertEqual(scoop.request(scoop.PACKUMENT), {})
            response.read.assert_called_once_with(limit + 1)
            response.read.return_value = b'{}'.ljust(limit + 1)
            with self.assertRaisesRegex(ValueError, 'oversized API response'):
                scoop.request(scoop.PACKUMENT)
            for url, body in [(scoop.PACKUMENT, b'{"error":"Not found"}'),
                              (scoop.TAG_URL + '1.2.3', b'{"message":"Not Found"}')]:
                for payload, headers, reason in [(body.ljust(limit + 1), {}, 'oversized'),
                                                 (body, {'Content-Length': str(len(body) + 1)}, 'incomplete')]:
                    stream = io.BytesIO(payload)
                    stream.read = MagicMock(wraps=stream.read)
                    open_request.side_effect = HTTPError(url, 404, '', headers, stream)
                    with self.subTest(url=url, reason=reason), self.assertRaisesRegex(ValueError, reason):
                        scoop.request(url)
                    stream.read.assert_called_once_with(limit + 1)

    def test_poll_does_not_open_next_metadata_read_at_deadline(self):
        elapsed = 0

        def state(budget):
            nonlocal elapsed
            elapsed = 889
            scoop.request(scoop.PACKUMENT, budget=budget)
            scoop.request(scoop.TAG_URL + '1.2.3', budget=budget)
            return 'tag'

        def finish_response(*args):
            nonlocal elapsed
            elapsed = 900

        with patch.object(scoop, 'build_opener') as opener, patch.dict(os.environ, GH_TOKEN='fixture'), \
                patch.object(scoop.time, 'monotonic', side_effect=lambda: elapsed), \
                patch.object(scoop.time, 'sleep') as sleep:
            open_request = opener.return_value.open
            context = open_request.return_value
            context.__enter__.return_value = MagicMock(status=200, headers={}, **{'read.return_value': b'{}'})
            context.__exit__.side_effect = finish_response
            with self.assertRaisesRegex(TimeoutError, 'reconcile manually'):
                scoop.wait_for_publication(state, '1.2.3', scoop.digest(b''))
            self.assertEqual(open_request.call_count, 1)
            self.assertEqual(open_request.call_args.kwargs['timeout'], 11)
            sleep.assert_not_called()

    def test_poll_rejects_valid_tarball_completed_after_deadline(self):
        elapsed = 0
        archive = b'valid archive'

        def state(budget):
            nonlocal elapsed
            elapsed = 897
            return 'tag'

        def finish_response(*args):
            nonlocal elapsed
            elapsed = 901

        with patch.object(scoop, 'build_opener') as opener, \
                patch.object(scoop.time, 'monotonic', side_effect=lambda: elapsed), \
                patch.object(scoop.time, 'sleep') as sleep:
            open_request = opener.return_value.open
            context = open_request.return_value
            context.__enter__.return_value = MagicMock(status=200, **{'read.return_value': archive})
            context.__exit__.side_effect = finish_response
            with self.assertRaisesRegex(TimeoutError, 'reconcile manually'):
                scoop.wait_for_publication(state, '1.2.3', scoop.digest(archive))
            self.assertEqual(open_request.call_count, 1)
            self.assertEqual(open_request.call_args.kwargs['timeout'], 3)
            sleep.assert_not_called()


class ReleaseFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        checkout = Path(os.environ['SCOOP_CHECKOUT'])
        cls.files = {p: (checkout / p).read_bytes() for p in scoop.FILES}
        pkg = json.loads(cls.files['package.json'])
        cls.old = json.dumps(pkg | {'version': cls.base}).encode()
        a, b, c = scoop.version(cls.base)
        cls.target, cls.next = f'{a}.{b}.{c+1}', f'{a}.{b}.{c+2}'
        cls.files['README.md'] += b'\nFixture change\n'
        cls.files['package.json'] = json.dumps(pkg | {'version': cls.target}).encode()
        cls.archive, cls.integrity = cls.pack(cls.root, cls.files, cls.target)
        cls.data = cls.archive.read_bytes()
        following = cls.files | {'package.json': json.dumps(pkg | {'version': cls.next}).encode(),
                                 'README.md': b'Next release\n'}
        next_archive, cls.next_integrity = cls.pack(cls.root / 'next', following, cls.next)
        cls.next_data = next_archive.read_bytes()

    @staticmethod
    def pack(directory, files, target):
        for name, data in files.items():
            path = directory / 'source' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        with chdir(directory), patch.dict(os.environ, TARGET=target, RUNNER_TEMP=str(directory)), \
                patch.object(scoop, 'output') as report:
            scoop.pack()
        return directory / 'bundle/scoop.tgz', report.call_args.kwargs['integrity']

    def setUp(self):
        self.event = {'ref': 'refs/heads/main', 'after': SHA, 'before': BEFORE, 'forced': False,
                      'repository': {'full_name': scoop.REPO}}
        self.event_file = self.root / 'event.json'
        self.event_file.write_text(json.dumps(self.event))
        self.env = {'GITHUB_EVENT_PATH': str(self.event_file), 'GITHUB_EVENT_NAME': 'push',
                    'GITHUB_REF': self.event['ref'], 'GITHUB_SHA': SHA, 'GITHUB_WORKFLOW_SHA': SHA,
                    'GITHUB_REPOSITORY': scoop.REPO, 'PROTECTED': 'true', 'HOST_SHA': HOST,
                    'HOST_REF': f'{scoop.HOST}/.github/workflows/release.yml@{HOST}',
                    'GITHUB_WORKFLOW_REF': f'{scoop.REPO}/.github/workflows/release.yml@refs/heads/main',
                    'RUNNER_TEMP': str(self.root), 'PUBLISH': 'false', 'BASE': self.base, 'TARGET': self.target,
                    'BASE_SHA': self.base_sha, 'INTEGRITY': self.integrity, 'SMOKED': self.integrity}
        self.pull = {'merged_at': 'merged', 'number': 1, 'head': {'sha': TIP}, 'user': {'id': 1},
                     'base': {'ref': 'main', 'repo': self.event['repository'], 'sha': BEFORE},
                     'merge_commit_sha': SHA, 'merged_by': {'id': 1}}
        self.pulls = [self.pull]
        self.parents = (BEFORE, TIP)
        self.versions = {self.base: published(self.base, scoop.digest(b'prior'), self.base_sha)}
        self.registry = {'name': scoop.PACKAGE, 'versions': self.versions, 'dist-tags': {'latest': self.base}}
        self.tags = {self.base: ref(self.base, self.base_sha)}
        self.tree = SHA
        self.new = dict(self.files)
        self.paths = b'README.md\0package.json\0'
        self.outputs = {}
        self.enterContext(patch.dict(os.environ, self.env, clear=True))
        self.enterContext(patch.object(scoop, 'git', self.git))
        self.enterContext(patch.object(scoop, 'request', self.request))
        self.enterContext(patch.object(scoop, 'output', lambda **kw: self.outputs.update(kw)))
        self.npm = self.enterContext(patch.object(subprocess, 'run', side_effect=AssertionError('unexpected command')))
        self.opener = self.enterContext(patch.object(scoop, 'build_opener'))
        self.download = self.opener.return_value.open
        self.download.side_effect = self.tarball
        self.sleep = self.enterContext(patch.object(scoop.time, 'sleep', side_effect=AssertionError('unexpected wait')))
        self.fail_tag = False

    def tarball(self, request, timeout):
        number = os.environ['TARGET']
        self.assertEqual(request.full_url, f'https://registry.npmjs.org/@sassywares/pi-scoop/-/pi-scoop-{number}.tgz')
        self.assertEqual(request.get_method(), 'GET')
        self.assertFalse(request.header_items())
        response = io.BytesIO({self.target: self.data, self.next: self.next_data}[number])
        response.status = 200
        return response

    def pending(self, request, timeout):
        raise HTTPError(request.full_url, 404, '', {}, io.BytesIO(b'{"error":"Not found"}'))

    def simulate_publish(self, *args, **kwargs):
        number = os.environ['TARGET']
        self.assertNotIn(number, self.versions)
        self.versions[number] = published(number, os.environ['INTEGRITY'], os.environ['GITHUB_SHA'])
        self.registry['dist-tags']['latest'] = number

    def git(self, cmd, *args):
        if cmd == 'rev-list':
            return ' '.join((SHA, *self.parents)).encode()
        if cmd == 'rev-parse':
            return SHA.encode()
        if cmd == 'diff':
            return self.paths
        if cmd == 'log':
            self.assertIn('--first-parent', args)
            return f'{BEFORE}\n{self.base_sha}\n'.encode()
        self.assertEqual(cmd, 'show')
        rev, path = args[0].split(':')
        return self.old if rev in (BEFORE, self.base_sha) else self.new[path]

    def request(self, url, data=None, *, budget=None):
        if budget:
            budget()
        if data:
            self.assertEqual(url, scoop.API + 'git/refs')
            number = data['ref'].removeprefix('refs/tags/v')
            self.assertNotIn(number, self.tags)
            if self.fail_tag:
                raise TimeoutError('simulated tag failure')
            self.tags[number] = ref(number, data['sha'])
            return self.tags[number]
        if url.startswith(scoop.TAG_URL):
            return self.tags.get(url.removeprefix(scoop.TAG_URL), scoop.MISSING)
        return {scoop.API + f'commits/{SHA}/pulls': self.pulls,
                scoop.API + f'git/commits/{TIP}': {'tree': {'sha': self.tree}},
                scoop.PACKUMENT: self.registry}[url]

    def dry_run(self):
        scoop.guard()
        if self.outputs['eligible'] == 'true':
            self.assertEqual((self.outputs['base'], self.outputs['target'], self.outputs['base_sha']),
                             (self.base, self.target, self.base_sha))
            scoop.smoked()
            scoop.reconcile('inspect')
        return self.outputs['decision']

    def add_stage(self):
        stage = '0.0.0-stage'
        self.versions[stage] = {'name': scoop.PACKAGE, 'version': stage, 'stub': True,
                                'dist': {'integrity': scoop.digest(b'stub')}}
        return stage


class Release(ReleaseFixture):
    base = '0.1.3'  # Ordinary releases after the one-time gap.
    base_sha = BASE_SHA

    def test_only_valid_stage_stub_is_ignored(self):
        stage = self.add_stage()
        stub = self.versions[stage]
        self.assertEqual(self.dry_run(), 'publish')
        for bad in [None, [], {}, {k: v for k, v in stub.items() if k != 'stub'},
                    *(stub | change for change in [{'name': 'other'}, {'version': '0.0.0'}, {'stub': 1},
                                                  {'stub': False}, {'dist': {}}, {'dist': None}])]:
            with self.subTest(bad=bad), patch.dict(self.versions, {stage: bad}), self.assertRaises(ValueError):
                scoop.reconcile('inspect')
        for key in ['0.0.0-beta', '0.0.0-stage.1', '01.0.0', 'bad', self.next]:
            with patch.dict(self.versions, {key: stub | {'version': key}}), self.assertRaises(ValueError):
                scoop.reconcile('inspect')
        with patch.dict(self.registry['dist-tags'], latest=stage), self.assertRaises(ValueError):
            scoop.reconcile('inspect')
        del self.versions[self.base]
        self.registry['dist-tags']['latest'] = stage
        with self.assertRaises(ValueError):
            scoop.reconcile('inspect')

    def test_solo_merge_or_squash_publish_decision_only(self):
        for method, parents in [('merge', (BEFORE, TIP)), ('squash', (BEFORE,))]:
            with self.subTest(method=method), patch.object(self, 'parents', parents):
                self.outputs.clear()
                self.assertEqual(self.dry_run(), 'publish')
                self.assertEqual(self.outputs['integrity'], self.integrity)
                print(f'{method} dry run:', self.outputs)
        with self.assertRaisesRegex(ValueError, 'disabled'):
            scoop.reconcile('publish')
        self.registry = scoop.MISSING
        self.assertEqual(self.dry_run(), 'publish')
        os.environ['PUBLISH'] = 'true'
        with self.assertRaisesRegex(ValueError, 'bootstrap'):
            scoop.reconcile('publish')

    def test_solo_merge_internal_only(self):
        self.paths = b'test/verify.sh\0.github/workflows/verify.yml\0'
        self.new['package.json'] = self.old
        self.assertEqual(self.dry_run(), 'internal-only')
        print('dry run:', self.outputs)
        self.new = self.files
        with self.assertRaisesRegex(ValueError, 'internal-only bump'):
            scoop.guard()

    def test_same_policy_before_merge(self):
        self.event_file.write_text(json.dumps({'pull_request': self.pull}))
        os.environ['GITHUB_EVENT_NAME'] = 'pull_request'
        scoop.guard(pr=True)
        self.assertEqual(self.outputs['target'], self.target)
        self.new['package.json'] = self.old
        with self.assertRaisesRegex(ValueError, 'bump'):
            scoop.guard(pr=True)
        self.paths = b'docs/internal.md\0'
        scoop.guard(pr=True)
        self.assertEqual(self.outputs['decision'], 'internal-only')
        self.new['package.json'] = self.files['package.json']
        with self.assertRaisesRegex(ValueError, 'internal-only bump'):
            scoop.guard(pr=True)

    def test_forced_version_and_identity_failures(self):
        for change, error in [({'version': self.base}, 'bump'), ({'version': '999.1.9'}, 'bump'),
                              ({'version': ''}, 'stable'), ({'name': '@other/pkg'}, 'identity'),
                              ({'publishConfig': {}}, 'identity')]:
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, error):
                self.new['package.json'] = json.dumps(json.loads(self.old) | change).encode()
                self.dry_run()
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            scoop.manifest(b'{"version":"0.0.1","version":"0.0.2"}')
        self.assertNotIn('decision', self.outputs)

    def test_caller_and_protected_merge_binding(self):
        for field in ('GITHUB_SHA', 'GITHUB_WORKFLOW_REF', 'HOST_REF', 'GITHUB_REPOSITORY', 'PROTECTED'):
            with self.subTest(field=field), self.assertRaises(ValueError):
                scoop.context(self.env | {field: 'wrong'}, self.event)
        with self.assertRaisesRegex(ValueError, 'protected'):
            scoop.context(self.env, self.event | {'forced': True})
        with patch.object(self, 'parents', (TIP,)), self.assertRaises(ValueError):
            scoop.guard()
        for pulls in ([], [self.pull, self.pull]):
            with patch.object(self, 'pulls', pulls), self.assertRaisesRegex(ValueError, 'exactly one'):
                scoop.guard()
        for change in ({'merged_at': None}, {'merge_commit_sha': TIP}, {'head': {'sha': BEFORE}}):
            with patch.dict(self.pull, change), self.assertRaisesRegex(ValueError, 'wrong merged PR'):
                scoop.guard()
        self.tree = TIP
        with self.assertRaisesRegex(ValueError, 'tree skew'):
            scoop.guard()
        self.assertFalse(self.outputs)

    def test_malformed_archive_tampering_and_version_skew(self):
        with self.assertRaises(OSError):
            scoop.verify(b'not a tarball', self.files.get, self.target)
        with self.assertRaisesRegex(ValueError, 'version skew'):
            scoop.verify(self.data, self.files.get, self.base)
        self.new['README.md'] += b'tampered'
        with self.assertRaisesRegex(ValueError, 'differs'):
            self.dry_run()
        self.assertNotIn('decision', self.outputs)

    def test_digest_bound_before_after_and_on_download(self):
        os.environ['SMOKED'] = scoop.digest(b'other')
        with self.assertRaisesRegex(ValueError, 'smoke digest'):
            scoop.reconcile('inspect')
        # The queued archive is a valid npm pack but not the archive tested for this release.
        os.environ['RUNNER_TEMP'] = str(self.root / 'next')
        with self.assertRaisesRegex(ValueError, 'during tests'):
            scoop.smoked()
        for action in ['inspect', 'publish']:
            os.environ['PUBLISH'] = str(action == 'publish').lower()
            with self.assertRaisesRegex(ValueError, 'download digest'):
                scoop.reconcile(action)
        os.environ['INTEGRITY'] = 'sha512-fake'
        with self.assertRaisesRegex(ValueError, 'malformed'):
            scoop.reconcile('tag')
        self.npm.assert_not_called()

    def test_ambiguous_registry_stops(self):
        with patch.object(scoop, 'request', side_effect=TimeoutError), self.assertRaises(TimeoutError):
            scoop.reconcile('inspect')
        for bad in [None, [], {}, {'name': 'other'}, {'error': 'Not found'}]:
            with self.subTest(response=bad), self.assertRaisesRegex(ValueError, 'registry'):
                with patch.object(self, 'registry', bad):
                    scoop.reconcile('inspect')
            for number in (self.target, self.base):
                with patch.dict(self.tags, {number: bad}), self.assertRaisesRegex(ValueError, 'tag conflict'):
                    scoop.reconcile('inspect')
        for change in [{'version': self.target}, {'name': 'wrong'}, {'gitHead': BEFORE},
                       {'dist': {}}, {'dist': {'integrity': 'sha512-short'}}]:
            with patch.dict(self.versions[self.base], change), self.assertRaises(ValueError):
                scoop.reconcile('inspect')
        self.assertNotIn('decision', self.outputs)

    def test_privileged_recheck_and_ambiguous_publish_no_retry(self):
        os.environ.update(PUBLISH='true', DECISION='publish')
        self.npm.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            scoop.reconcile('publish')
        self.npm.assert_called_once()
        args = self.npm.call_args.args[0]
        self.assertEqual(args[:3], ['npm', 'publish', str(self.archive)])
        self.assertIn('--ignore-scripts', args)
        self.assertIn('--fetch-retries=0', args)

    def test_recovery_duplicate_and_tag_conflicts(self):
        self.tags[self.target] = ref(self.target, SHA)
        with self.assertRaisesRegex(ValueError, 'skew'):
            self.dry_run()
        item = self.versions[self.target] = published(self.target, self.integrity, SHA)
        self.registry['dist-tags']['latest'] = self.target
        self.assertEqual(self.dry_run(), 'done')
        self.tags[self.target]['object']['sha'] = BEFORE
        with self.assertRaisesRegex(ValueError, 'tag conflict'):
            self.dry_run()
        del self.tags[self.target]
        self.assertEqual(self.dry_run(), 'tag')
        item['dist']['integrity'] = scoop.digest(b'wrong')
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            self.dry_run()

    def test_success_waits_for_metadata_then_public_bytes_without_republishing(self):
        os.environ.update(PUBLISH='true', DECISION='publish', GH_TOKEN='fixture')
        self.npm.side_effect = None

        def advance(delay):
            if self.target not in self.versions:
                self.download.assert_not_called()
                self.simulate_publish()
                self.versions[self.target]['dist']['tarball'] = 'https://untrusted.invalid/archive'
            else:
                self.download.side_effect = self.tarball

        self.sleep.side_effect = advance
        self.download.side_effect = self.pending
        scoop.reconcile('publish')
        self.assertEqual([call.args[0] for call in self.sleep.call_args_list], [5, 10])
        self.assertEqual(self.download.call_count, 2)
        self.assertNotIn(self.target, self.tags)
        scoop.reconcile('tag')
        self.assertEqual(self.download.call_count, 3)
        self.opener.assert_called_with(scoop.NoRedirect)
        self.assertEqual(self.tags[self.target], ref(self.target, SHA))
        self.npm.assert_called_once()

    def test_pending_archive_times_out_then_recovery_still_requires_bytes(self):
        os.environ.update(PUBLISH='true', DECISION='publish')
        self.npm.side_effect = self.simulate_publish
        elapsed = 0

        def pending(request, timeout):
            self.assertLess(elapsed, 900)
            self.assertEqual(timeout, min(20, 900 - elapsed))
            return self.pending(request, timeout)

        self.download.side_effect = pending

        def advance(delay):
            nonlocal elapsed
            self.assertTrue(0 < delay <= 60)
            elapsed += delay
            self.assertLessEqual(elapsed, 900)

        self.sleep.side_effect = advance
        with patch.object(scoop.time, 'monotonic', side_effect=lambda: elapsed), \
                self.assertRaisesRegex(TimeoutError, 'reconcile manually'):
            scoop.reconcile('publish')
        self.assertEqual(elapsed, 900)
        self.download.side_effect = self.pending
        scoop.reconcile('publish')
        with self.assertRaisesRegex(ValueError, 'unconfirmed'):
            scoop.reconcile('tag')
        self.assertNotIn(self.target, self.tags)
        self.download.side_effect = self.tarball
        scoop.reconcile('tag')
        self.assertEqual(self.tags[self.target], ref(self.target, SHA))
        self.npm.assert_called_once()

    def test_wrong_public_bytes_fail_immediately_in_publish_and_tag(self):
        os.environ.update(PUBLISH='true', DECISION='publish')
        self.npm.side_effect = self.simulate_publish
        self.data = b'wrong bytes'
        for action in ('publish', 'tag'):
            with self.assertRaisesRegex(ValueError, 'tarball integrity conflict'):
                scoop.reconcile(action)
        self.assertNotIn(self.target, self.tags)
        self.npm.assert_called_once()
        self.sleep.assert_not_called()

    def test_publish_tag_failure_blocks_queue_then_repair_and_advance(self):
        self.npm.side_effect = self.simulate_publish
        self.assertEqual(self.dry_run(), 'publish')
        os.environ.update(PUBLISH='true', DECISION='publish')
        scoop.reconcile('publish')
        self.fail_tag = True
        with self.assertRaisesRegex(TimeoutError, 'tag failure'):
            scoop.reconcile('tag')
        queued = dict(BASE=self.target, BASE_SHA=SHA, TARGET=self.next, GITHUB_SHA=NEXT_SHA,
                      RUNNER_TEMP=str(self.root / 'next'), INTEGRITY=self.next_integrity)
        with patch.dict(os.environ, queued):
            for bad in [scoop.MISSING, ref(self.target, BEFORE), ref(self.base, SHA)]:
                with patch.dict(self.tags, {self.target: bad}), self.assertRaisesRegex(ValueError, 'tag conflict'):
                    scoop.reconcile('publish')
        self.npm.assert_called_once()
        self.fail_tag = False
        scoop.reconcile('publish')
        scoop.reconcile('tag')
        self.npm.assert_called_once()
        with patch.dict(os.environ, queued):
            scoop.reconcile('publish')
            scoop.reconcile('tag')
        self.assertEqual(self.npm.call_count, 2)
        # Simulate previously advanced npm state with a missing historical tag.
        del self.tags[self.target]
        item = self.versions[self.target]
        for conflict in [{'gitHead': BEFORE}, {'version': self.next}, {'dist': {'integrity': self.next_integrity}}]:
            with patch.dict(item, conflict), self.assertRaises(ValueError):
                scoop.reconcile('tag')
        scoop.reconcile('publish')
        scoop.reconcile('tag')
        scoop.reconcile('tag')
        self.assertEqual(self.npm.call_count, 2)
        self.assertEqual(self.tags[self.target], ref(self.target, SHA))
        self.assertEqual(self.registry['dist-tags']['latest'], self.next)


class Recovery(ReleaseFixture):
    base = '0.1.2'
    base_sha = '72ff0eb2fdee30e2b1e1c7f6be04a3c57ae0c065'
    original = '56399436a48dd1cbf5312ab1cb5f444d655db98e'
    sri = 'sha512-RKyWv3BWRFZwGSTyjhnjADeNU530IBCuzzk+zSRIXAE3xo2im2ucO5d+Ml3va0m0qgrJJkroJNp65NmKF7eLlA=='

    def setUp(self):
        super().setUp()
        del self.versions[self.base], self.tags[self.base]
        self.versions['0.1.1'] = published('0.1.1', self.sri, self.original)
        self.tags['0.1.1'] = ref('0.1.1', self.original)
        self.registry['dist-tags']['latest'] = '0.1.1'
        self.add_stage()
        os.environ.update(PUBLISH='true', DECISION='publish')

    def test_premerge_only_allows_the_recovery_patch(self):
        self.event_file.write_text(json.dumps({'pull_request': self.pull}))
        os.environ['GITHUB_EVENT_NAME'] = 'pull_request'
        scoop.guard(pr=True)
        self.assertEqual(self.outputs, dict(eligible='true', base='0.1.2', target='0.1.3', base_sha=''))
        pkg = json.loads(self.old)
        for base, target, error in [('0.1.2', '0.2.0', 'may only advance'),
                                    ('0.1.2', '1.0.0', 'may only advance'),
                                    ('0.1.1', '0.1.2', 'must remain unpublished')]:
            self.outputs.clear()
            self.old = json.dumps(pkg | {'version': base}).encode()
            self.new['package.json'] = json.dumps(pkg | {'version': target}).encode()
            with self.subTest(base=base, target=target), self.assertRaisesRegex(ValueError, error):
                scoop.guard(pr=True)
            self.assertFalse(self.outputs)

    def test_exact_merge_publish_once_then_tag_and_historical_repair(self):
        del self.versions['0.1.1']['gitHead']  # Optional for a tarball publish.
        self.assertEqual(self.dry_run(), 'publish')
        self.assertEqual(self.outputs['target'], '0.1.3')
        self.npm.side_effect = self.simulate_publish
        with patch.object(scoop, 'request', wraps=self.request) as reads:
            scoop.reconcile('publish')
            for number in ('0.1.1', '0.1.2'):
                self.assertTrue(any(c.args == (scoop.TAG_URL + number,) and callable(c.kwargs['budget'])
                                    for c in reads.call_args_list))
        self.assertEqual(self.dry_run(), 'tag')
        scoop.reconcile('publish')
        scoop.reconcile('tag')
        self.assertEqual(self.dry_run(), 'done')
        self.assertEqual(self.tags[self.target], ref(self.target, SHA))
        del self.tags[self.target]
        self.versions[self.next] = published(self.next, self.next_integrity, NEXT_SHA)
        self.registry['dist-tags']['latest'] = self.next
        scoop.reconcile('tag')
        self.assertEqual(self.dry_run(), 'done')
        self.assertEqual(self.registry['dist-tags']['latest'], self.next)
        self.npm.assert_called_once()
        self.assertNotIn(self.base, self.tags)
        self.assertNotIn(self.base, self.versions)

    def test_conflicts_stop_before_publish_tag_and_confirmation(self):
        prior = self.versions['0.1.1']
        for state, action in [('publish', 'publish'), ('tag', 'tag'), ('done', 'tag')]:
            if state == 'tag':
                self.simulate_publish()
            if state == 'done':
                self.tags[self.target] = ref(self.target, SHA)
            for mapping, change in [
                (os.environ, {'BASE_SHA': BEFORE}),
                (self.versions, {self.base: published(self.base, self.sri, self.base_sha)}),
                (self.registry['dist-tags'], {'other': self.base}),
                (self.tags, {self.base: ref(self.base, self.base_sha)}),
                (self.tags, {self.base: {}}),
                (self.tags, {'0.1.1': ref('0.1.1', BEFORE)}),
                (self.tags, {'0.1.1': scoop.MISSING}),
                (prior, {'name': 'other'}), (prior, {'gitHead': BEFORE}),
                (prior, {'dist': {'integrity': scoop.digest(b'wrong')}}),
                (self.tags, {self.target: ref(self.target, BEFORE)}),
            ]:
                with self.subTest(state=state, change=change), patch.dict(mapping, change), self.assertRaises(ValueError):
                    scoop.reconcile(action)
        self.npm.assert_not_called()
        self.download.assert_not_called()

    def test_skipped_version_appearing_during_polling_stops_after_one_publish(self):
        self.assertEqual(self.dry_run(), 'publish')
        self.npm.side_effect = None  # Succeeds while the registry still shows only the bootstrap and stub.
        elapsed = 0

        def advance(delay):
            nonlocal elapsed
            elapsed += delay
            self.simulate_publish()
            self.versions[self.base] = published(self.base, self.sri, self.base_sha)

        self.sleep.side_effect = advance
        with patch.object(scoop.time, 'monotonic', side_effect=lambda: elapsed), \
                patch.object(scoop, 'request', wraps=self.request) as requests, \
                self.assertRaisesRegex(ValueError, r'0\.1\.2 is not absent'):
            scoop.reconcile('publish')

        self.npm.assert_called_once()
        self.assertEqual(self.npm.call_args.args[0][:3], ['npm', 'publish', str(self.archive)])
        self.sleep.assert_called_once_with(5)
        self.download.assert_not_called()
        self.assertFalse(any(c.args[0] == scoop.API + 'git/refs' for c in requests.call_args_list))
        self.assertNotIn(self.target, self.tags)

    def test_no_other_target_skew_or_retry(self):
        for change in [dict(TARGET='0.2.0'), dict(BASE='0.1.1', BASE_SHA=self.original),
                       dict(BASE='0.1.1', BASE_SHA=self.original, TARGET=self.base)]:
            with self.subTest(change=change), patch.dict(os.environ, change), self.assertRaises(ValueError):
                scoop.reconcile('publish')
        with patch.object(self, 'registry', scoop.MISSING), self.assertRaises(ValueError):
            scoop.reconcile('publish')
        with patch.dict(self.versions, {'0.1.4': published('0.1.4', self.next_integrity, NEXT_SHA)}), \
                patch.dict(self.registry['dist-tags'], latest='0.1.4'), self.assertRaises(ValueError):
            scoop.reconcile('publish')
        with patch.dict(self.tags, {self.target: ref(self.target, SHA)}), self.assertRaises(ValueError):
            scoop.reconcile('publish')
        self.npm.assert_not_called()
        self.npm.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            scoop.reconcile('publish')
        self.npm.assert_called_once()
        self.sleep.assert_not_called()


if __name__ == '__main__':
    unittest.main(verbosity=2)
