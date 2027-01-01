"""Policy and reconciliation for the single supported caller. Python stdlib only."""

import base64
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

REPO = 'sassywares/pi-scoop'
HOST = 'sassywares/pi-extensions'
PACKAGE = '@sassywares/pi-scoop'
REGISTRY = 'https://registry.npmjs.org/'
API = f'https://api.github.com/repos/{REPO}/'
FILES = ('package.json', 'README.md', 'LICENSE', 'extensions/web-search.ts')
SHA = r'[0-9a-f]{40}'
LIMIT = 2 * 1024 * 1024
METADATA_LIMIT = 16 * 1024 * 1024  # Allow room for the full npm version history.
REQUEST_TIMEOUT = 20
PACKUMENT = REGISTRY + '@sassywares%2fpi-scoop'
TAG_URL = API + 'git/ref/tags/v'
MISSING = object()
STAGE = '0.0.0-stage'
SKIPPED = '0.1.2'
RECOVERY = (SKIPPED, '72ff0eb2fdee30e2b1e1c7f6be04a3c57ae0c065', '0.1.3')
BOOTSTRAP_SHA = '56399436a48dd1cbf5312ab1cb5f444d655db98e'
BOOTSTRAP_SRI = 'sha512-RKyWv3BWRFZwGSTyjhnjADeNU530IBCuzzk+zSRIXAE3xo2im2ucO5d+Ml3va0m0qgrJJkroJNp65NmKF7eLlA=='


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def output(**values):
    with open(os.environ['GITHUB_OUTPUT'], 'a') as stream:
        for key, value in values.items():
            print(f'{key}={value}', file=stream)
            print(f'{key}={value}')


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def open_response(request, budget):
    opener = build_opener(NoRedirect)
    timeout = min(REQUEST_TIMEOUT, budget()) if budget else REQUEST_TIMEOUT
    return opener.open(request, timeout=timeout)


def read_bounded(response, limit, reason, budget):
    if budget:
        budget()
    body = response.read(limit + 1)
    if budget:
        budget()
    require(len(body) <= limit, reason)
    return body


def read_json(response, budget):
    body = read_bounded(response, METADATA_LIMIT, 'oversized API response', budget)
    # Unlike an unbounded read, read(n) can return short on premature EOF.
    length = response.headers.get('Content-Length')
    require(length is None or int(length) == len(body), 'incomplete API response')
    return json.loads(body, object_pairs_hook=unique)


def request(url, data=None, *, budget=None):
    github = url.startswith(API)
    headers = {'Authorization': 'Bearer ' + os.environ['GH_TOKEN']} if github else {}
    body = json.dumps(data).encode() if data else None
    if data:
        headers['Content-Type'] = 'application/json'
    try:
        with open_response(Request(url, body, headers), budget) as response:
            require(not response.headers.get('Link'), 'ambiguous paginated API result')
            require(response.status == (201 if data else 200), 'unexpected API status')
            result = read_json(response, budget)
            require(isinstance(result, (dict, list)), 'malformed API response')
            return result
    except HTTPError as error:
        # Only a definitive missing ref / package counts as absence.
        if error.code == 404 and not data and error.url == url:
            with error:
                message = read_json(error, budget)
            if isinstance(message, dict):
                if url.startswith(TAG_URL) and message.get('message') == 'Not Found':
                    return MISSING
                if url == PACKUMENT and message == {'error': 'Not found'}:
                    return MISSING
        raise


def git(*args):
    return subprocess.check_output(['git', '-C', 'source', *args])


def context(env, event):
    sha, before, host = env['GITHUB_SHA'], event['before'], env['HOST_SHA']
    require(all(re.fullmatch(SHA, s) and s != '0' * 40 for s in (sha, before, host)),
            'invalid push or host SHA')
    require(env['GITHUB_EVENT_NAME'] == 'push' and env['GITHUB_REPOSITORY'] == REPO
            and env['GITHUB_REF'] == event['ref'] == 'refs/heads/main'
            and env['PROTECTED'] == 'true' and event['forced'] is False
            and event['after'] == sha and event['repository']['full_name'] == REPO,
            'expected protected Scoop main push')
    require(env['GITHUB_WORKFLOW_REF'] == f'{REPO}/.github/workflows/release.yml@refs/heads/main'
            and env['GITHUB_WORKFLOW_SHA'] == sha
            and env['HOST_REF'] == f'{HOST}/.github/workflows/release.yml@{host}',
            'wrong caller or unpinned host')
    return before, sha


def check_merged_pr(before, sha):
    # Protected main enforces required CI; bind this push to the exact PR tree.
    head, *parents = git('rev-list', '--parents', '-1', 'HEAD').decode().split()
    require(head == sha and len(parents) in (1, 2) and parents[0] == before,
            'push must contain one squash or merge commit from the expected base')
    pulls = request(API + f'commits/{sha}/pulls')
    require(len(pulls) == 1, 'expected exactly one associated PR')
    pr = pulls[0]
    tip = pr['head']['sha']
    require(pr['merged_at'] and pr['merge_commit_sha'] == sha and pr['base']['ref'] == 'main'
            and pr['base']['repo']['full_name'] == REPO and re.fullmatch(SHA, tip)
            and (len(parents) == 1 or parents[1] == tip), 'wrong merged PR')
    tree = request(API + f'git/commits/{tip}')['tree']['sha']
    require(tree == git('rev-parse', 'HEAD^{tree}').decode().strip(), 'PR tree skew; update before merge')


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), 'duplicate JSON key')
    return result


def manifest(raw):
    pkg = json.loads(raw.decode(), object_pairs_hook=unique)
    require(pkg['name'] == PACKAGE and pkg['repository'] == {
        'type': 'git', 'url': f'git+https://github.com/{REPO}.git'
    } and not pkg.get('private') and 'publishConfig' not in pkg
        and pkg['pi']['extensions'] == ['./extensions/web-search.ts'], 'wrong package identity or configuration')
    v = pkg.pop('version', '')
    version(v)
    return pkg, v


def version(value):
    require(re.fullmatch(r'(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})', value),
            'expected stable numeric version')
    return tuple(map(int, value.split('.')))


def classify(paths, old, new):
    previous, base = manifest(old)
    current, target = manifest(new)
    internal = {'.gitignore', 'AGENTS.md', 'CONTRIBUTING.md', 'package.json'}
    eligible = previous != current or any(
        p not in internal and not p.startswith(('.github/', 'docs/', 'test/')) for p in paths)
    if not eligible:
        require(base == target, 'internal-only bump')
        return None
    a, b, c = version(base)
    require(version(target) in {(a + 1, 0, 0), (a, b + 1, 0), (a, b, c + 1)},
            'missing or mismatched major/minor/patch bump')
    require(target != SKIPPED, f'{SKIPPED} must remain unpublished')
    require(base != SKIPPED or target == RECOVERY[2], f'{SKIPPED} may only advance to {RECOVERY[2]}')
    return base, target


def release_commit(before, base):
    # Ignore intervening internal PRs (including manifest formatting).
    history = git('log', '--first-parent', '--format=%H', before, '--', 'package.json')
    commit = None
    for rev in history.decode().splitlines():
        package = json.loads(git('show', f'{rev}:package.json'), object_pairs_hook=unique)
        if package['version'] != base:
            break
        commit = rev
    require(commit and re.fullmatch(SHA, commit), 'missing predecessor commit')
    return commit


def guard(pr=False):
    event = json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_bytes())
    if pr:
        pull = event['pull_request']
        before, sha = pull['base']['sha'], os.environ['GITHUB_SHA']
        require(os.environ['GITHUB_EVENT_NAME'] == 'pull_request'
                and pull['base']['repo']['full_name'] == REPO and pull['base']['ref'] == 'main'
                and git('rev-list', '--parents', '-1', 'HEAD').decode().split()
                == [sha, before, pull['head']['sha']], 'unexpected Scoop PR merge tree')
    else:
        before, sha = context(os.environ, event)
        check_merged_pr(before, sha)
    paths = git('diff', '--no-renames', '--name-only', '-z', before, sha).decode().split('\0')[:-1]
    change = classify(paths, git('show', f'{before}:package.json'), git('show', f'{sha}:package.json'))
    if not change:
        output(eligible='false', decision='internal-only')
        return
    base, target = change
    output(eligible='true', base=base, target=target,
           base_sha=release_commit(before, base) if not pr else '')


def digest(archive):
    return 'sha512-' + base64.b64encode(hashlib.sha512(archive).digest()).decode()


def read_archive(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= LIMIT, 'invalid artifact')
    return path.read_bytes()


def pack():
    target = os.environ['TARGET']
    version(target)
    bundle = Path(os.environ['RUNNER_TEMP']) / 'bundle'
    bundle.mkdir()
    subprocess.run(['npm', 'pack', '--offline', '--ignore-scripts', '--pack-destination', str(bundle)],
                   cwd='source', check=True)
    archive = bundle / 'scoop.tgz'
    (bundle / f'sassywares-pi-scoop-{target}.tgz').rename(archive)
    output(integrity=digest(read_archive(archive)))


def smoked():
    actual = digest(read_archive(Path(os.environ['RUNNER_TEMP']) / 'bundle' / 'scoop.tgz'))
    require(actual == os.environ['INTEGRITY'], 'archive changed during tests')
    output(integrity=actual)


def verify(archive, source, target):
    require(len(archive) <= LIMIT, 'archive too large')
    with gzip.GzipFile(fileobj=io.BytesIO(archive)) as stream:
        raw = stream.read(LIMIT + 1)
    require(len(raw) <= LIMIT, 'uncompressed archive too large')
    expected = {'package/' + path: source(path) for path in FILES}
    require(manifest(expected['package/package.json'])[1] == target, 'source version skew')
    with tarfile.open(fileobj=io.BytesIO(raw), mode='r:') as tar:
        for item in tar:
            require(item.name in expected and item.type == tarfile.REGTYPE
                    and item.offset_data == item.offset + 512 and item.mode == 0o644,
                    'unexpected, duplicate or unsafe archive entry')
            require(tar.extractfile(item).read() == expected.pop(item.name), 'archive differs from merged tree')
        require(not expected and len(raw) >= tar.offset + 1024 and not any(raw[tar.offset:]),
                'incomplete or trailing archive content')
    return digest(archive)


def check_tag(tag, number, sha):
    require(isinstance(tag, dict) and tag.get('ref') == f'refs/tags/v{number}'
            and isinstance(tag.get('object'), dict) and tag['object'].get('type') == 'commit'
            and tag['object'].get('sha') == sha, f'tag conflict or missing v{number} -> {sha}')


def check_integrity(value):
    require(isinstance(value, str) and re.fullmatch(r'sha512-[A-Za-z0-9+/]{85}[AQgw]==', value),
            'malformed SHA-512 integrity')


def published(versions, number, commit=None, *, stub=False):
    item = versions.get(number)
    require(isinstance(item, dict) and item.get('name') == PACKAGE and item.get('version') == number
            and isinstance(item.get('dist'), dict), 'wrong registry version or identity')
    require(item.get('stub', False) is stub, 'unexpected registry stub')
    # npm may omit gitHead for tarball publishes from a clean directory. Never
    # substitute it for the original protected merge + artifact binding.
    if commit and 'gitHead' in item:
        require(item['gitHead'] == commit, 'registry commit conflict')
    integrity = item['dist'].get('integrity')
    check_integrity(integrity)
    return integrity


def decide(registry, tag, sha, base, base_sha, target, integrity, dry, *, budget=None):
    if tag is not MISSING:
        check_tag(tag, target, sha)
    require(target != SKIPPED, '0.1.2 must remain unpublished')
    recovery = base == SKIPPED or target == RECOVERY[2]
    if recovery:
        require((base, base_sha, target) == RECOVERY, 'unexpected recovery history or target')
    if registry is MISSING:
        require(dry and not recovery and tag is MISSING, 'missing npm package; bootstrap or reconcile manually')
        return 'publish'
    require(isinstance(registry, dict) and registry.get('name') == PACKAGE
            and isinstance(registry.get('versions'), dict) and isinstance(registry.get('dist-tags'), dict),
            'wrong registry package or shape')
    versions = registry['versions']
    dist_tags = registry['dist-tags']
    latest = dist_tags.get('latest')
    require(isinstance(latest, str) and latest in versions, 'registry latest skew')
    newest = version(latest)
    if STAGE in versions:
        published(versions, STAGE, stub=True)  # Validate the placeholder before excluding it.
    require(all(version(v) <= newest for v in versions if v != STAGE), 'registry latest skew')

    # This gap is tied to one first-parent merge. Recheck it even on tag repair.
    if recovery:
        require(SKIPPED not in versions and all(isinstance(v, str) and v != SKIPPED for v in dist_tags.values())
                and request(TAG_URL + SKIPPED, budget=budget) is MISSING, '0.1.2 is not absent')
    new_release = target not in versions
    if recovery or new_release:
        prior, commit = ('0.1.1', BOOTSTRAP_SHA) if recovery else (base, base_sha)
        if new_release:
            require(tag is MISSING and latest == prior, 'registry/tag version skew')
        prior_sri = published(versions, prior, commit)
        if recovery:
            require(prior_sri == BOOTSTRAP_SRI, 'bootstrap integrity conflict')
        check_tag(request(TAG_URL + prior, budget=budget), prior, commit)
    if new_release:
        return 'publish'
    require(published(versions, target, sha) == integrity, 'duplicate version: integrity conflict')
    if latest != target:
        published(versions, latest)
    return 'tag' if tag is MISSING else 'done'


def installable(number, integrity, *, budget=None):
    # Never follow a registry-supplied dist.tarball URL or send GitHub credentials.
    version(number)
    url = f'{REGISTRY}{PACKAGE}/-/pi-scoop-{number}.tgz'

    def bounded(response):
        return read_bounded(response, LIMIT, 'oversized registry response', budget)

    try:
        with open_response(Request(url), budget) as response:
            require(response.status == 200, 'unexpected tarball status')
            archive = bounded(response)
    except HTTPError as error:
        if error.code == 404 and error.url == url:
            with error:
                if json.loads(bounded(error), object_pairs_hook=unique) == {'error': 'Not found'}:
                    return False
        raise
    require(digest(archive) == integrity, 'public tarball integrity conflict')
    return True


def wait_for_publication(state, target, integrity):
    """Start reads and accept success only before a 15-minute monotonic deadline.

    Each request uses the smaller of 20 seconds and the remaining budget as
    its socket timeout, not a wall-clock cap on in-flight work.
    """
    # Only after npm succeeded: a valid predecessor-only state or a scoped
    # tarball 404 can be transient while npm scans. Never retry a write.
    deadline = time.monotonic() + 15 * 60

    def remaining():
        seconds = deadline - time.monotonic()
        if seconds <= 0:
            raise TimeoutError(f'{PACKAGE}@{target} not installable; reconcile manually')
        return seconds

    delay = 5
    while True:
        remaining()
        ready = state(remaining) != 'publish' and installable(target, integrity, budget=remaining)
        seconds = remaining()
        if ready:
            return
        time.sleep(min(delay, seconds))
        delay = min(2 * delay, 60)


def reconcile(action):
    env = os.environ
    sha, base, target = env['GITHUB_SHA'], env['BASE'], env['TARGET']
    base_sha = env['BASE_SHA']
    require(re.fullmatch(SHA, sha) and re.fullmatch(SHA, base_sha) and version(base) < version(target),
            'invalid release metadata')
    dry = env['PUBLISH'] == 'false'
    require(env['PUBLISH'] == 'true' or (dry and action == 'inspect'), 'publication disabled')
    if action != 'tag':
        path = Path(env['RUNNER_TEMP']) / 'bundle' / 'scoop.tgz'
        archive = read_archive(path)
        require(digest(archive) == env['INTEGRITY'], 'download digest changed')
    if action == 'inspect':
        require(env['SMOKED'] == env['INTEGRITY'], 'smoke digest mismatch')
        require(git('rev-parse', 'HEAD').decode().strip() == sha, 'unexpected source checkout')
        integrity = verify(archive, lambda name: git('show', f'{sha}:{name}'), target)
    else:
        integrity = env['INTEGRITY']
        check_integrity(integrity)

    def state(budget=None):
        registry = request(PACKUMENT, budget=budget)
        tag = request(TAG_URL + target, budget=budget)
        return decide(registry, tag, sha, base, base_sha, target, integrity, dry, budget=budget)

    decision = state()
    if action == 'inspect':
        output(decision=decision, integrity=integrity)
    elif action == 'publish':
        if decision != 'publish':
            return
        require(env['DECISION'] == 'publish', 'registry changed after verification')
        # No product checkout, npmrc, package install, or shell. Never retry a failed PUT.
        with tempfile.TemporaryDirectory() as clean:
            subprocess.run(['npm', 'publish', str(path), '--ignore-scripts', '--provenance',
                            '--registry=' + REGISTRY, '--access=public', '--fetch-retries=0'],
                           cwd=clean, check=True)
        wait_for_publication(state, target, integrity)
    elif action == 'tag':
        require(decision != 'publish' and installable(target, integrity), 'cannot tag unconfirmed release')
        if decision == 'tag':
            created = request(API + 'git/refs', {'ref': f'refs/tags/v{target}', 'sha': sha})
            check_tag(created, target, sha)
            require(state() == 'done', 'unconfirmed tag')
        print(f'Confirmed {PACKAGE}@{target} {integrity} v{target} -> {sha}')


if __name__ == '__main__':
    command, = sys.argv[1:]
    if command in ('guard', 'pr'):
        guard(pr=command == 'pr')
    elif command == 'pack':
        pack()
    elif command == 'smoked':
        smoked()
    else:
        require(command in ('inspect', 'publish', 'tag'), 'unknown action')
        reconcile(command)
