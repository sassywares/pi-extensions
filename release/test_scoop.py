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


class Release(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        checkout = Path(os.environ['SCOOP_CHECKOUT'])
        cls.files = {p: (checkout / p).read_bytes() for p in scoop.FILES}
        cls.old = cls.files['package.json']
        pkg = json.loads(cls.old)
        cls.base = pkg['version']
        a, b, c = scoop.version(cls.base)
        cls.target, cls.next = f'{a}.{b}.{c+1}', f'{a}.{b}.{c+2}'
        cls.files['README.md'] += b'\nFixture change\n'
        cls.files['package.json'] = json.dumps(pkg | {'version': cls.target}).encode()
        cls.archive, cls.integrity = cls.pack(cls.root, cls.files, cls.target)
        cls.data = cls.archive.read_bytes()
        following = cls.files | {'package.json': json.dumps(pkg | {'version': cls.next}).encode(),
                                 'README.md': b'Next release\n'}
        _, cls.next_integrity = cls.pack(cls.root / 'next', following, cls.next)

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
                    'BASE_SHA': BASE_SHA, 'INTEGRITY': self.integrity, 'SMOKED': self.integrity}
        self.pull = {'merged_at': 'merged', 'number': 1, 'head': {'sha': TIP}, 'user': {'id': 1},
                     'base': {'ref': 'main', 'repo': self.event['repository'], 'sha': BEFORE},
                     'merge_commit_sha': SHA, 'merged_by': {'id': 1}}
        self.pulls = [self.pull]
        self.parents = (BEFORE, TIP)
        self.versions = {self.base: published(self.base, scoop.digest(b'prior'), BASE_SHA)}
        self.registry = {'name': scoop.PACKAGE, 'versions': self.versions, 'dist-tags': {'latest': self.base}}
        self.tags = {self.base: ref(self.base, BASE_SHA)}
        self.tree = SHA
        self.new = dict(self.files)
        self.paths = b'README.md\0package.json\0'
        self.outputs = {}
        self.enterContext(patch.dict(os.environ, self.env, clear=True))
        self.enterContext(patch.object(scoop, 'git', self.git))
        self.enterContext(patch.object(scoop, 'request', self.request))
        self.enterContext(patch.object(scoop, 'output', lambda **kw: self.outputs.update(kw)))
        self.npm = self.enterContext(patch.object(subprocess, 'run', side_effect=AssertionError('unexpected command')))

    def git(self, cmd, *args):
        if cmd == 'rev-list':
            return ' '.join((SHA, *self.parents)).encode()
        if cmd == 'rev-parse':
            return SHA.encode()
        if cmd == 'diff':
            return self.paths
        if cmd == 'log':
            self.assertIn('--first-parent', args)
            return f'{BEFORE}\n{BASE_SHA}\n'.encode()
        self.assertEqual(cmd, 'show')
        rev, path = args[0].split(':')
        return self.old if rev in (BEFORE, BASE_SHA) else self.new[path]

    def request(self, url, data=None):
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
                             (self.base, self.target, BASE_SHA))
            scoop.smoked()
            scoop.reconcile('inspect')
        return self.outputs['decision']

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

    def test_publish_tag_failure_blocks_queue_then_repair_and_advance(self):
        def simulate_publish(*args, **kwargs):
            number = os.environ['TARGET']
            self.assertNotIn(number, self.versions)
            self.versions[number] = published(number, os.environ['INTEGRITY'], os.environ['GITHUB_SHA'])
            self.registry['dist-tags']['latest'] = number

        self.npm.side_effect = simulate_publish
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


if __name__ == '__main__':
    unittest.main(verbosity=2)
