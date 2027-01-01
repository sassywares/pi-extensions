# Scoop release runbook

One caller: `sassywares/pi-scoop`, package `@sassywares/pi-scoop`. No workspace
checkout, sibling, shared version, maintainer session, publish token or secondary
tag-triggered workflow is part of verification.

**Status: offline proof only.** Public host delivery, a reviewed public SHA,
activation of both pinned Scoop checks, required-check configuration and hosted
run evidence are pending. The reusable workflow contains only read permissions.
It cannot publish, tag, request OIDC or accept a production switch.

## Local proof (no credentials or network)

From this host tree, point at a clean Scoop checkout or export:

```sh
SCOOP_CHECKOUT=/absolute/path/to/pi-scoop python3 -B release/test_scoop.py
```

Requires Python 3.11+ and npm. The fixtures copy the four shipped files into
temporary directories, change the README and patch version twice and run the
real offline pack step. The tests simulate Git history, push/PR metadata, HTTP,
registry, npm publish and tag writes. Author-merged PRs exercise a qualifying
`publish` decision with SHA-512 integrity for both merge and squash commits,
and an `internal-only` skip, without a reviews API fixture. Invalid push contexts, PR associations,
trees, bumps, archives, digests and responses fail. A simulated failed tag
blocks the next publish until repaired. Historical repair leaves latest unchanged.
These tests do not run GitHub Actions, Pi, npm publish or GitHub writes.

## Public delivery and read-only activation (pending)

1. Only after authorization, start a **fresh branch from public origin/main**
   in the verified `sassywares/pi-extensions` repo. Do not push a local
   coordination branch, its ancestry, a workspace snapshot or private ledgers.
   Copy only the reviewed `.github/workflows/release.yml`, `release/scoop.py`,
   `release/test_scoop.py` and `release/README.md`. Inspect every outgoing
   commit, path and resulting public tree. After review and merge, verify the
   exact host commit is reachable on public main and record its full 40-hex SHA.
2. In Scoop, ensure main already has the reviewed baseline manifest. Include
   `test/verify.sh`, `test/smoke.mjs`, `.github/RELEASE.md` and the two
   `.github/*.yml.in` templates. In a reviewed activation PR render
   `.github/verify.yml.in` over `.github/workflows/verify.yml` and
   `.github/release.yml.in` as `.github/workflows/release.yml`, replacing
   `PUBLIC_REVIEWED_HOST_COMMIT` in both outputs with **the same verified SHA**.
   Review the resulting diff and check the pins together on every update.
   Do not install a template verbatim. No floating refs or inherited secrets.
3. Protect Scoop main with an active default-branch ruleset with **no bypass
   actors**, including administrators. Require a PR, an up-to-date branch and
   the **verify** check from GitHub Actions (**Verify Scoop / verify**). The read-only job
   checks the PR merge tree against the event base with the pinned policy
   **before** product tests. Inspect CI changes carefully. An authorized
   maintainer may merge their own PR after the required check passes; no
   second reviewer is required. Never bypass protection, push directly or
   force-push. The post-merge caller grants only contents and pull-requests read.
4. Collect hosted evidence before considering production: public host SHA and
   caller pins, the activation merge's internal skip, a qualifying protected
   push with matching pre-smoke, post-smoke and inspected SRI, and a forced
   bad-bump PR failing the required check without merging. Record run URLs,
   attempts, merge SHAs, artifact ID, output decisions and actual permissions.
   Confirm the active default-branch ruleset has no bypass actors. Verify the
   required check's source and enforcement, protected merge, hosted job/host
   context fields, artifact download and queue behavior.
   No locally simulated result substitutes for these checks. Stop on any mismatch.

## Workspace agent: one product PR, then observe

- Compare against current Scoop main. Changes only to `.github/`, `test/`,
  `docs/`, `.gitignore`, `AGENTS.md`, `CONTRIBUTING.md` or manifest formatting
  are internal. No bump, including no standalone version-only PR. Shipped docs
  count. Other paths or non-version manifest changes require **exactly one**
  stable patch, minor or major increment in that same PR. No prereleases,
  lockstep releases or automatic post-merge version edits. Keep the four-file
  package contract or update/review the shared policy first.
- Run `bash test/verify.sh` in a clean product checkout (public npm reads for
  the pinned Pi install). Inspect the package and PR diff. Recheck the bump
  against latest main and wait for required CI on the up-to-date branch.
  Squash or merge one PR per push through the protected merge path.
- Follow **Release Scoop** for the exact merge SHA. The guard checks the caller
  and protected main push, binds the merge to exactly one merged PR and the
  previous main tip as first parent, and requires the exact PR head tree.
  It relies on GitHub to enforce required CI and merge permissions; the
  protected-ref flag alone cannot prove no bypass occurred. The guard reuses
  the bump validator. Internal changes stop here. For releases it finds the
  first-parent commit introducing the prior version, not an internal merge.
- Build packs once without scripts before product tests. It records SHA-512,
  passes the fixed runner-temp `bundle/scoop.tgz` to the Pi smoke test, checks
  the digest again and uploads only that path. A fresh inspector downloads
  that artifact ID, compares all digests and four Git blobs and reads npm and
  GitHub refs. Record the decision; `publish` is not proof of a write. Only
  explicit matching 404s mean absence. A missing package allows a simulated
  first-publish decision, never an automated first write.

## Production gate (separate authorization; not implemented by this workflow)

First publication needs authorized bootstrap with the exact verified archive,
registry integrity confirmation and a matching lightweight tag on the release
commit. Configure package-specific npm trusted publishing for the reviewed
Scoop caller filename and protected-main environment on GitHub-hosted runners.
Confirm package/repo ownership, tag protections, workflow review protections
and absence of standing credentials.

A future production caller must serialize the **whole** transaction and add
separate least-privilege publish and tag jobs or reusable workflows downstream
of successful eligible verification. Do not elevate this verifier. Bind
`identity` to the caller's exact `repository:run_id:run_attempt:sha`, require
the approved verifier pin, and consume only its `artifact_id`, `integrity`,
`base`, `base_sha`, `target` and `decision` outputs. Never look up a latest run,
accept caller-supplied replacement metadata or reuse a different attempt.
Only publication may request OIDC; only tagging may write contents. No product
checkout, install, hooks or scripts there. The offline-tested helpers recheck
archive SRI for publish and re-read registry and tags before writes. Reconcile
the PR, commit, workflow URL, version, SRI, npm latest, exact version integrity,
lightweight tag target and fresh registry installation afterward.

## Stop and reconcile

- Fix a bad version on the same open PR, update from main and rerun required
  CI before merging. If a mistake reached main, stop queued release work.
  Establish the last confirmed package/tag pair and whether the bad version
  exists. Never overwrite a published version. For an unpublished mismatch,
  obtain a separately reviewed recovery restoring the known-good baseline
  before reapplying the qualifying change with its correct bump. If ordinary
  policy blocks that restoration, stop for explicit recovery review; do not
  bypass CI or push a version-only patch. For an already released version,
  reconcile it first and prepare the next reviewed qualifying fix.
- Preserve logs, merge SHA, attempt, artifact and SRI. Do not auto-retry an
  uncertain request, move/delete tags or advance another package. Timeouts,
  malformed responses, identity, integrity or commit conflicts, skew and a
  tag without a package block progress. Wait for authoritative confirmation.
- A new write needs the exact base version as npm latest with valid package
  metadata and integrity, plus its lightweight tag pointing to the version's
  original release commit. A failed tag therefore blocks queued advancement.
  Reconcile in merge order; monitor cancellations and queue overflow.
- For an already published target, verify its exact version, SRI and original
  merge commit (also check npm gitHead if present). Re-run **all jobs on
  the original run** only after authorization, retaining the original SHA and
  comparing the newly verified archive to the original evidence. A matching
  tag is a no-op. A missing tag can be created even when latest is newer;
  never republish or move latest to repair history. Only failed jobs alone
  cannot recreate the attempt-scoped archive. If publication is definitively
  absent, verify the predecessor and absent target tag again before retrying.

References: [GitHub workflow contexts](https://docs.github.com/en/actions/reference/workflows-and-actions/contexts),
[reusable workflow configuration](https://docs.github.com/en/actions/reference/workflows-and-actions/reusing-workflow-configurations),
[queue semantics](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency),
[Node 24.14.0 / npm 11.9.0](https://nodejs.org/en/blog/release/v24.14.0),
[npm trusted publishing](https://docs.npmjs.com/trusted-publishers/).
