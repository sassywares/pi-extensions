# Scoop release runbook

One caller: `sassywares/pi-scoop`, package `@sassywares/pi-scoop`. No workspace
checkout, sibling, shared version, maintainer session, publish token or secondary
tag-triggered workflow is part of verification.

**Status: unattended publication verified for Scoop `0.1.3`.** After
[Scoop PR #7](https://github.com/sassywares/pi-scoop/pull/7) merged,
[run 53178668582](https://github.com/sassywares/pi-scoop/actions/runs/53178668582)
published once on attempt 1 via `npm-publish` with GitHub Actions provenance.
The public npm tarball matched the verified artifact (`18416763182`) by
SHA-512. The separate tag job created
[`v0.1.3`](https://github.com/sassywares/pi-scoop/tree/v0.1.3) at the merge
commit `4bcaf6c2b2f36e9f19d45bc8d71ed1d832c5d865`. npm `latest` was
`0.1.3` and a fresh isolated Pi install from npm registered both tools once.

The [bootstrap run](https://github.com/sassywares/pi-scoop/actions/runs/53146841282) supplied
Scoop’s first published archive, `0.1.1`. Its npm tarball matches the tested
archive, and [`v0.1.1`](https://github.com/sassywares/pi-scoop/tree/v0.1.1)
points to the qualifying merge. The reusable verifier still cannot publish,
tag, or request OIDC. The first unattended attempt stopped in read-only
inspection; see the approved recovery below.

## Local proof (no credentials or network)

From this host tree, point at a clean Scoop checkout or export:

```sh
SCOOP_CHECKOUT=/absolute/path/to/pi-scoop python3 -B release/test_scoop.py
```

Requires Python 3.11+ and npm. The fixtures copy the four shipped files into
temporary directories, exercise fixed recovery and ordinary patch versions
with README changes and run the real offline pack step. The tests simulate Git history, push/PR metadata, HTTP,
registry, npm publish and tag writes. Author-merged PRs exercise a qualifying
`publish` decision with SHA-512 integrity for both merge and squash commits,
and an `internal-only` skip, without a reviews API fixture. Invalid push contexts, PR associations,
trees, bumps, archives, digests and responses fail. A simulated failed tag
blocks the next publish until repaired. Historical repair leaves latest unchanged.
These tests do not run GitHub Actions, Pi, npm publish or GitHub writes.

## Read-only baseline

Scoop’s [activation PR](https://github.com/sassywares/pi-scoop/pull/2) pinned
the read-only host at `6ad401809932ac5d11a3bf4990080cfbc5f35621`. A
[bad bump](https://github.com/sassywares/pi-scoop/actions/runs/53068663014/job/164330758276)
failed before merge, an [internal merge](https://github.com/sassywares/pi-scoop/actions/runs/53071142052)
skipped build and inspection, and the bootstrap run above reached the dry-run
publish decision. Keep the host’s `.github/workflows/release.yml` read-only.
The product’s read-only release caller grants only contents and pull-requests
read. Do not use it or its templates to activate production.

Keep Scoop main under an active default-branch ruleset with **no bypass
actors**, including administrators. Require a PR, an up-to-date branch and
the **verify** check from GitHub Actions (**Verify Scoop / verify**). It checks
the PR merge tree against the event base before product tests. Inspect CI and
pin changes carefully. A solo maintainer can merge their own PR after required
CI passes; no second reviewer, direct push, force push or bypass is needed.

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

## Production activation (completed with separate authorization)

The [internal activation run](https://github.com/sassywares/pi-scoop/actions/runs/53163144430)
skipped both writers and produced no artifact or deployment. The activation
steps below document the original setup and checks.

1. Deliver only the reviewed public host changes, including
   `.github/workflows/publish-scoop.yml` and the matching `release/scoop.py`,
   tests and runbook, from a **fresh branch off public origin/main** in
   `sassywares/pi-extensions`. Inspect every commit, path and resulting tree.
   Never push workspace ancestry, snapshots or private ledgers. After review
   and merge record the exact 40-hex host commit reachable from public main.
   Verify the existing read-only workflow is present at that commit.
2. In **Scoop**, restrict the `npm-publish` environment to **only the main
   branch**, no tags or other branches. Keep main protected as above. No
   required environment reviewer or waiting for manual approval; no environment
   secrets. Enforce an active `v*` tag ruleset prohibiting **updates and
   deletions**, including by administrators and Actions, with **no bypass**.
   Allow creation by the release job; do not grant it a bypass. Never move,
   replace or delete a release tag.
3. Verify ownership and the bootstrap pair. On npm configure the GitHub
   trusted publisher for **@sassywares/pi-scoop**: owner/repo
   `sassywares/pi-scoop`, workflow filename **`release.yml`** (the calling
   workflow, not the host), environment **`npm-publish`**. Allow direct
   **`npm publish`**, not **`npm dist-tag`**. No npm token, inherited secrets
   or standing credentials. Saving these settings is not evidence of OIDC success.
4. Only after authorization, merge an **internal-only** Scoop activation PR:
   no shipped changes or version bump. Keep `.github/workflows/release.yml`
   as the sole post-merge caller, on pushes to protected `main` only. Set
   top-level `permissions: {}`. Its single call job uses
   `sassywares/pi-extensions/.github/workflows/publish-scoop.yml@<reviewed-40-hex-SHA>`
   with **contents: write, pull-requests: read, id-token: write** and nothing
   else. No inputs, secrets or caller concurrency. Pin the PR verifier and
   release caller to the **same reviewed, merged host SHA**. Keep PR checks
   read-only. Do not substitute a branch, tag, template placeholder or mutable
   action ref.
5. Prove the activation on GitHub.com before merging a release. Record the
   protected merge SHA, run URL and attempt, caller/host pins, actual job
   permissions, guard and gate success and `eligible=false`. Build, inspect,
   publish and tag must all skip, with **no artifact or deployment**. Confirm
   the whole-run queue and context bindings below. Stop on any mismatch;
   never weaken the guard to make a hosted run pass.
6. Only after both trusted publishing setup and that hosted internal proof,
   merge **one** reviewed qualifying Scoop change with its patch bump in the
   same PR. Observe the unattended workflow, not a manual publish. Record
   PR, merge SHA, run URL/attempt, decision, artifact ID, SRI, permissions,
   environment and exactly one publication. Confirm the installed version,
   npm latest, registry integrity, matching public tarball and lightweight
   `v<version>` tag at that merge. A clean Pi install from the exact registry
   version must expose both tools once. No other package participates.

### Completed one-time recovery: 0.1.2 remains unpublished and untagged

[Attempt 1](https://github.com/sassywares/pi-scoop/actions/runs/53163629510/attempts/1)
for `72ff0eb2fdee30e2b1e1c7f6be04a3c57ae0c065` stopped on npm’s
[reserved `0.0.0-stage` placeholder](https://docs.npmjs.com/staged-publishing/)
in inspection. Both writers skipped; no deployment occurred. Only the exact
Scoop stub with `stub: true` and valid SHA-512 integrity is excluded from
stable version ordering. It cannot be `latest` or replace the bootstrap.

**Do not retry that run, publish `0.1.2` or create `v0.1.2`.** The original
internal activation proof remained valid because the wrapper was unchanged.
After the [host fix](https://github.com/sassywares/pi-extensions/pull/4)
merged, Scoop PR #7 updated both pins to
`f215cddf7169e2642025efcab99650c4af1b779b` alongside the shipped change
and `0.1.3` patch bump. The unattended run above completed step 6.

The PR guard accepts only `0.1.3` for a qualifying change from `0.1.2`.
At and after merge, recovery must use that exact `0.1.2` release commit and
requires `0.1.2` absent from npm versions and dist-tag values and an explicit
404 for `v0.1.2`. The pinned `0.1.1` package integrity and original merge tag
must still match, including during tag repair. Only a new publication requires
`latest` to remain `0.1.1`. With `v0.1.3` confirmed, subsequent releases
follow normal predecessor policy.

### Trust boundaries and hosted checks

The caller grants a **ceiling**, not permissions to every runner. The production
workflow queues the entire transaction separately from the verifier. Its
relative `./.github/workflows/release.yml` call resolves at the **same host
commit** without a second pin. Verification receives only contents and
pull-requests read, never OIDC or write. The gate has no permissions.
Only `publish` uses `npm-publish` and **contents: read, id-token: write**;
only `tag` gets **contents: write**, with no OIDC. Both use fresh GitHub-hosted
Ubuntu runners and only the pinned host helper, no product checkout, install,
hooks or product scripts.

Expect the original caller context throughout:
`github.workflow_ref` = `sassywares/pi-scoop/.github/workflows/release.yml@refs/heads/main`
and `github.workflow_sha` = the push SHA. In host jobs,
`job.workflow_repository` = `sassywares/pi-extensions` and
`job.workflow_sha` = the reviewed host SHA. Expect `job.workflow_ref` =
`sassywares/pi-extensions/.github/workflows/publish-scoop.yml@<host-SHA>`
in gate and writers, but
`sassywares/pi-extensions/.github/workflows/release.yml@<host-SHA>`
in the nested verifier. The hosted guard and gate check the two ref forms;
local YAML checks cannot prove nested resolution, environment enforcement,
artifact transfer or npm trust. Review the verifier’s existing artifact pins
and runner runtime notices before rollout. The publisher uses the Node 24
[download action](https://github.com/actions/download-artifact/releases/tag/v8.0.2)
with a single ID and no cross-run token.

Each writer rechecks the verifier’s exact `repository:run_id:run_attempt:sha`
and single numeric artifact ID. Only `publish` downloads that same-run
archive and rechecks its SRI. The 25-minute job includes up to 15 minutes
of read-only polling after a successful publish. Tagging requires publish
success, or an explicit `tag` / `done` recovery decision with publication
skipped; never proceed after failure or cancellation. The tag helper checks
registry state, public bytes and refs again before creating or confirming a tag.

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
  uncertain publish, move/delete tags or advance another package. npm can
  accept a publish while the exact tarball still returns 404 during
  [publish-time scanning](https://github.blog/changelog/2026-07-28-npm-publish-time-malware-scanning-and-dual-use-metadata/).
  Scoop’s bootstrap took several minutes to become installable even after
  the matching version appeared as `latest`. Confirm the public tarball’s
  integrity before tagging. The privileged helper polls read-only after a
  successful publish for up to 15 minutes; conflicts and malformed responses
  stop immediately. On timeout, reconcile without issuing another publish.
- Outside the one-time recovery, a new write needs the exact base version
  as npm latest with valid package metadata and integrity, plus its lightweight
  tag pointing to the version's original release commit. A failed tag therefore blocks queued advancement.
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
[same-commit calls](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows),
[reusable workflow configuration](https://docs.github.com/en/actions/reference/workflows-and-actions/reusing-workflow-configurations),
[queue semantics](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency),
[Node 24.14.0 / npm 11.9.0](https://nodejs.org/en/blog/release/v24.14.0),
[npm trusted publishing](https://docs.npmjs.com/trusted-publishers/).
