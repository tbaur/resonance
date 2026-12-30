# Releasing

Releases are fully automated with [release-please](https://github.com/googleapis/release-please). Versions, `CHANGELOG.md`, git tags, and GitHub Releases are derived from commit messages — nobody edits or creates them by hand.

Resonance runs on your own LAN and is not published to PyPI or npm. A release is the git tag + GitHub Release notes only.

## Flow

1. A branch is created and changes are committed.
2. A PR is opened with a **Conventional Commit title**. The title determines the next version when the PR is squash-merged into `main`:

   | PR title prefix | Example | Version bump |
   |---|---|---|
   | `fix:` | `fix: stabilize mute slider updates` | patch |
   | `feat:` | `feat: add multi-room group create` | minor |
   | `perf:` | `perf: skip a second discovery at startup` | patch |
   | `revert:` | `revert: restore the old volume curve` | patch |
   | `feat!:` / `fix!:` or a `BREAKING CHANGE:` footer | `feat!: require Node 22` | major |
   | `chore:`, `docs:`, `refactor:`, `test:`, `ci:`, `style:` | `docs: fix typo` | no release |

3. The **Tests**, **Pull request title**, **Dependency review**, and **CodeQL** workflows run on the PR. The title check fails when the title has none of these prefixes. It does not block the merge, so fix the title before you merge. The PR is squash-merged to `main`.
4. **release-please** opens or updates a **Release PR** titled `chore(main): release X.Y.Z`. It bumps versions in `.release-please-manifest.json`, `backend`/`frontend` package metadata, and appends to `CHANGELOG.md`. Multiple code PRs merged before a release are batched into one Release PR.
5. Merging the Release PR triggers `release.yml` again, which creates the `vX.Y.Z` git tag and publishes a GitHub Release.

To ship a release: merge the code PR(s), approve the Release PR's checks, then merge the Release PR.

To force a version that the commit types would not produce, put this footer on the squash-merged commit:

```
Release-As: X.Y.Z
```

release-please then retitles the Release PR to that version. Do not hand-edit `.release-please-manifest.json` or `CHANGELOG.md` for that bump.

## Approve the Release PR checks

The Release PR is authored by `github-actions[bot]`, because `release.yml` passes `github.token` to release-please. GitHub creates its checks but holds them until a user with write access approves.

**Approve the held runs before merging.** Either open the Release PR's Checks tab and click "Approve and run", or approve them from the CLI:

```bash
sha=$(gh pr view <PR> --repo tbaur/resonance --json headRefOid --jq .headRefOid)
gh api "repos/tbaur/resonance/actions/runs?head_sha=$sha" --jq '.workflow_runs[] | select(.conclusion=="action_required" or .status=="action_required") | .id' |
  while read -r id; do gh api -X POST "repos/tbaur/resonance/actions/runs/$id/approve"; done
```

- GitHub documents `POST /actions/runs/{run_id}/approve` for fork PRs from first-time contributors, but it also approves these Release PR runs.
- Each workflow is held separately, so there are several runs to approve, and one can appear a moment after the others.
- The approval does not stick. It is needed on every release, and again whenever release-please updates an open Release PR.
- **Merging without approving turns the runs red.** They finalise as `failure` with zero jobs and no logs. That means nobody approved them, not that anything broke.

GitHub added this approval step in its [bot-created pull requests change](https://github.blog/changelog/2026-06-11-bot-created-pull-requests-can-run-workflows-if-approved/), and it reached this account's repositories in late August 2026. It applies to same-repo branches, not just forks, and has no repository-level opt-out. The only way to remove the step is to author the Release PR as a different identity, which needs a GitHub App or a PAT. This repo uses neither, and the click is cheaper.

## Branch protection

`main` should stay compatible with this flow:

- **Require a pull request before merging** (0 required approvals is fine for a solo maintainer).
- **Enforce for administrators** so direct pushes to `main` are blocked.
- **Squash-only merges** with the PR title as the commit subject and an empty body (release-please reads that title). If one PR has several changes for the release notes, add a Conventional Commit line for each extra one to the squash commit body, with a blank line between them. Head branches are deleted after merge.
- **Linear history**, and no force-pushes or deletion of `main`.
- **Require the `Tests passed` and `Dependency review` checks** from GitHub Actions, on a branch that is up to date with `main`. When `main` has moved, run `gh pr update-branch <PR>` and wait for the checks again. `Tests passed` fails unless every backend and frontend job succeeded, so the Python matrix can change without editing protection. On the Release PR, these checks stay pending until you approve them (see above), and the merge button stays blocked until they pass.

### Actions permission (required once)

Under **Settings → Actions → General → Workflow permissions**:

1. **Read repository contents and packages permissions.** Each workflow asks for any extra permissions it needs, and `release.yml` asks for `contents: write` and `pull-requests: write`.
2. **Allow GitHub Actions to create and approve pull requests**

Without (2), release-please can update its branch but cannot open the Release PR.

## Notes

- **PR titles drive releases.** With squash merges, the PR title becomes the commit release-please reads.
- **Version source of truth** is `.release-please-manifest.json`. Do not hand-edit version fields for routine releases.
- Behavior is configured in `release-please-config.json`.
