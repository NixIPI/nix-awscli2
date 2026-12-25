<!-- SPDX-License-Identifier: MIT
  -- Copyright (C) 2026 Jaxxen
  -->

# AGENTS.md

Rules for any agent working in this repository, assuming no prior context. Read
this file and `README.md` completely before taking any action.

## What this repository is

A Nix flake whose overlay replaces nixpkgs' `awscli2` with a current AWS CLI v2
release, built from source, checked against the installer that AWS signs, and
kept current without a person. `latest` gets a release at once, and `main` 72
hours after AWS signed it. It handles people's AWS credentials, so treat every
change to it as a change to something critical.

- `package.nix`: the derivation. The overlay `callPackage`s it with the
  consumer's nixpkgs.
- `pins.nix`: the release, the one before it, the installers AWS signed, and
  every library, all with hashes. Only `update.sh` writes it.
- `system-ca.py`: the only code this package adds to the CLI. It goes at the end
  of `awscli/botocore/httpsession.py`.
- `update.sh`: finds the `2.x.y` tag of `aws/aws-cli` that `main` or `latest` is
  due and rewrites `pins.nix`, or with `nixpkgs`, updates `flake.lock`. It
  prints a pull request title and body, which it also writes to
  `$GITHUB_OUTPUT`. `due` lists what there is to update, and `waited` tells
  `guard.sh` whether a release may go on `main`; neither needs Nix. How long
  that takes is `wait`, at the top.
- `flake.nix`: the overlay; `packages`, built through the overlay with the
  pinned nixpkgs; the dev shell; and the formatter.
- `tests/`: `default.nix` holds the flake's checks. `supply-chain/` has the ones
  that treat a release as hostile. `commands.sh`, `update.sh` and
  `reproducible.sh` need Nix itself, so `check.yml` runs them outside the
  sandbox. `consumer/` is a flake that uses this one, for `commands.sh`.
  `supply-chain/reviewed.txt` is what a person accepted, and only
  `update.sh reviewed` writes it.
- `.semgrep/`: `upstream.yml` has the rules for new AWS CLI releases. The others
  hold this repository's own invariants. Each has a file of test cases, and
  `run.sh` runs them all.
- `.github/`: `check.yml` is every check, on x86_64 and aarch64 Linux, or on
  aarch64 macOS when `macos.yml` calls it. `update.yml` updates the repository
  and `macos.yml` moves the `macos` branch, through the scripts next to
  `workflows/`.
- `ci.sh`: runs the steps of every job in `.github/workflows/check.yml` on this
  machine and ends with a summary for pull requests.

`README.md` is the user documentation. A change in behavior updates it in the
same commit.

## Self-updating

The repository updates itself, and a person steps in only for a breaking change
the updater can't follow, or for a release that `review` stopped. There are
three branches:

- `main` is where people work. It takes a release once AWS signed it 72 hours
  ago, unless AWS replaced it within 12.
- `latest` belongs to the updater, and is always `main` with the newest release
  in `pins.nix`. Never work on it: its next update puts everything else back to
  what's on `main`. Each of its commits merges `main` into it, so it only ever
  moves forward, and a `flake.lock` that names an old commit keeps working.
- `macos` is the newest commit of `main` that passed on macOS. It has no commits
  of its own, so never work on it either. A Mac takes much longer than Linux and
  only adds tests of the package there, not protection, so `main` and `latest`
  never wait for it.

`update.yml` runs every 15 minutes, and every job runs the scripts of the commit
on `main` that started it:

1. `look` asks `update.sh due` which release each branch should have, and
   whether there's a newer nixos-unstable than one pinned a week ago. `latest`
   is also due when anything else on `main` changed, or when AWS withdrew the
   release it has. It stops if an earlier run is still working, or if this
   update already failed twice in the last day on the same `main`; a new commit
   on `main` or a newer release clears that. It finds earlier tries by the
   `update` job's name, so keep the two in step. Running the workflow by hand
   with a target skips the limit.
2. `update` runs `update.sh` on `main` and hands over the updated file. It reads
   what others publish, so it can't write anything, and nothing it says decides
   what the jobs after it run.
3. `propose` runs `guard.sh`, which lets only versions and hashes through, and
   for `main` asks AWS itself whether the release has waited. Then it puts the
   file in a commit and opens a pull request. It leaves the commit without an
   author, which makes it `github-actions[bot]`'s and has GitHub sign it. With
   nothing to update, it closes a pull request that's no longer needed, and
   gives `latest` the same files as `main` without testing them again.
4. `check` calls `check.yml` on that commit. A pull request to `main` that
   was opened with `GITHUB_TOKEN` also queues a run of its own, which waits for
   approval. Nothing needs it, so ignore GitHub's banner about it.
5. `land` checks the commit and its age once more and fast-forwards the branch
   to it. Never replace that with a merge or a squash: they'd make a commit
   nothing tested, with other authorship. If `main` moved during the checks, the
   next run starts over. After moving `main`, it starts `macos.yml`.

`macos.yml` runs when `land` starts it, and once a day for what a person pushed
and for a commit that failed. `gh workflow run macos.yml` doesn't wait for that.
Never start it on a push: GitHub lists what a push started with the checks of
that commit, where a failure on macOS looks like one of `main`. What a schedule,
`land` or a person started isn't listed. It's a workflow of its own because
`update.yml` does nothing while an earlier run of it is still working.

A failed check leaves the pull request open and the run red. The second try is
enough when the failure was the network's.

The repository needs one setting for this, "Allow GitHub Actions to create and
approve pull requests", which its organization has to allow too. Both are
managed outside this repository, with the rest of its settings, and a change on
github.com gets undone: ask the user for one.

A change that makes updates need a person more often is a regression: prefer
following upstream in `update.sh` over a pin or a list kept by hand.

When an update does need a person, the fix goes straight to `main` after
`./ci.sh` passes. `latest` fails first, so there are about three days before
`main` is due the same release. To keep a release that AWS still offers off
`main`, turn the workflow off until `main` is due a newer one.

If AWS withdraws the release that `main` has, the update to what it still offers
fails on purpose: somebody has to find out why, and whether anyone is affected,
before `main` goes back.

This repository stays on v2, so that updating a `flake.lock` never moves anyone
to a new major version. Never widen `update.sh` to 3.x: v3 gets a new repository
of its own, `nix-awscli3`. This one keeps updating v2, and is only archived once
AWS drops support for v2.

## Supply chain

**The checks are the only review an update gets.** Weakening one lets a
malicious release reach everyone who follows `main`, so do it only with the
user's OK, and say what it gives up. `README.md` lists what each one stops.

- The root of trust is the fingerprint of AWS' PGP key in
  `tests/supply-chain/signed.py`. It matched AWS' installation guide and
  keyserver.ubuntu.com on 2026-12-19. If AWS moves to another key, `signed`
  fails. Confirm the new fingerprint with the user, from more than one source,
  before changing it.
- Everything that ships is accounted for. Anything new in the package that
  `signed` can't match with AWS' installer needs a reason, in the code, for
  being an exception. There's one: `dateutil._version`.
- `review` compares a release with `previous` in `pins.nix`, the one on `main`.
  What it finds needs a person: run `./update.sh reviewed`, show the user each
  finding with the code around it, and leave `reviewed.txt` changed only once
  they've said it's fine. That accepts the same code in the same file until
  `main` has the release, and nothing else. The release still waits for `main`.
- The wait only helps because `main` looks everything up and checks it again
  when a release's turn comes. Never land what `latest` tested three days
  earlier without doing that.
- A rule in `.semgrep/upstream.yml` that cries wolf would stall every update, so
  try it on upstream's history first. The current ones stopped 6 of the 149
  releases from 2.34.51 to 2.44.5.
- Every check has attacks in `tests/supply-chain/attacks.py` or
  `tests/workflow.py` that it has to notice. A new check, or a new branch in
  one, comes with an attack.
- In the workflows, jobs that can write run only `propose.sh` or `land.sh`, and
  never Nix or somebody else's action. They check out the commit that started
  the run, never one that another job names, since that decides which scripts
  run with their token. There are no secrets and no caches, so nothing from an
  earlier run can affect a later one.

## Code

- The overlay builds with whatever nixpkgs it's applied to. `package.nix` takes
  everything from its `callPackage` arguments and never from this flake's
  inputs.
- `package.nix` stays release-agnostic, so `update.sh` alone can move it to a
  new release. A fix that only one release needs links its upstream issue in a
  comment and goes away with it.
- Every Python library is the file that the release's `system-sandbox-lock.txt`
  locks, and none comes from nixpkgs. That's what lets `signed` compare them,
  and it keeps a nixpkgs update from breaking the CLI.
- Upstream's tests never run in the package's own build, and its test files are
  deleted there before any of its code runs.
- `system-ca.py` changes `DEFAULT_CA_BUNDLE` itself, not only `where()`: S3
  transfers through awscrt read it directly.
- Don't turn off tests to get an update through. When one fails only because of
  the sandbox, give it what it needs, as `testTools.environment` does with CA
  certificates. `staleTest` in `tests/default.nix` is the one exception, since
  upstream's test no longer matches what the CLI does.
- Comments are minimal: `README.md` is the documentation.
- Nix files are formatted with nixfmt, and Python with ruff. The linters in
  `checks.x86_64-linux.lint` pass.
- `.shellcheckrc` turns on shellcheck's check for swallowed failures (SC2312): a
  command inside `"$(…)"` or `<(…)` that fails goes unnoticed, so assign its
  output to a variable first.

## Nix

Unstaged files are invisible to a git flake: stage first, or use `path:.`
references, as in `nix flake check path:. -L`. Run `nix run nixpkgs#…` and
`nix shell nixpkgs#…` with `--inputs-from .` to use the nixpkgs in
`flake.lock`.

## Tests

`./ci.sh` runs what `check.yml` runs, for this machine's system only; GitHub
covers the other two. Run it before proposing a commit, once the changes are
staged. Until then, `nix flake check path:. -L --max-jobs 1` covers the
sandboxed checks.

- `awscli2`: the package. It depends on the CLI's unit tests, and runs
  `versionCheckHook`.
- `installed`, `blackbox`: the CLI's own tests, against the installed package.
- `override`: `awscli2.override` with another Python.
- `cli`, `completion`, `s3`: the scripts in `tests/`, offline. `s3` runs both
  transfer clients against `versitygw` over TLS. Its certificate has to meet
  [Apple's requirements](https://support.apple.com/en-us/103769), since awscrt
  uses Apple's TLS on macOS.
- `signed`, `compiled`, `review`, `behavior`: the supply chain.
- `attacks`, `workflow`: whether the supply chain's checks, and the scripts that
  land updates, notice an attack.
- `lint`: the linters. `check.yml` also runs gitleaks over the git history,
  which the sandbox can't see.
- `tests/reproducible.sh`: builds the package and its libraries again, which has
  to give the same bits. It also repeats every download, since Nix skips one
  when the store already has a file with that hash. A pin that only worked on
  the machine that made it fails there. A new source goes in `sources` in
  `tests/default.nix`.
- `tests/commands.sh`: the `nix` commands, a flake that uses this one, the
  README's NixOS configuration, and a request to AWS. It's the only test that
  runs the CLI outside the sandbox, so it waits for the supply chain's checks to
  pass, even when `ci.sh` goes on after they failed. It reads the first `nix`
  block under `## Usage` in `README.md`: keep that heading and block, since a
  change to them is a change to the test. It ignores the operator's AWS
  configuration and signs with AWS' example credentials.
- `tests/update.sh`: `update.sh`, on a copy, against the real repositories.

Checks that don't depend on the platform only run on x86_64 Linux, and the ones
that need Linux's tools don't run on macOS. `--max-jobs 1` keeps two test suites
from running at once, since some tests depend on timing.

When `.github/`, `flake.lock`, `update.sh` or `tests/` differ from
`origin/main`, `./ci.sh` shows the diff and asks before running anything, and
without a terminal it refuses; run the steps by hand then. It runs as the
operator, so on someone else's pull request, read its changes to `ci.sh` first:
a changed `ci.sh` can skip that check.

## Commits

**Never commit, push, tag, or open a pull request without an explicit OK from
the user. Never infer permission from context, from a plan, or from a prior
OK.**

**Never run `git commit` at all; the user runs it.** Commits are signed with the
user's own keys, so anything you create is unsigned. The same holds for anything
that creates or rewrites a signed object: `git commit --amend`, `git tag -s`,
`git rebase`, `git cherry-pick`, `git merge`.

Propose a commit in a `txt` block the user can paste:

```txt
scope[(sub[, sub]...)][, scope...][!]: imperative lowercase summary

<description>

Co-authored-by: Claude <noreply@anthropic.com>
```

Scopes: `awscli2` for `package.nix`, `pins.nix`, `system-ca.py` and `update.sh`;
`flake` for `flake.nix` and `flake.lock`; `tests` for `tests/` and the linters'
settings; `semgrep` for `.semgrep/`; `ci` for `.github/` and `ci.sh`; `reuse`
for `REUSE.toml`, `LICENSE` and `LICENSES/`; `readme` and `agents` for the root
documents; `all` for a commit that touches the whole repository. A scope appears
at most once in each form, and `!` before the colon marks a breaking change.
Before proposing, check that every staged file starts with its SPDX block or is
annotated in `REUSE.toml`.

AI-assisted commits end with exactly one trailer, and no session links. The
updater's commits have no trailer: `github-actions[bot]` is their only author.

## Licensing

MIT, `Copyright (C) 2026 Jaxxen`. Every file starts with an SPDX block in its
language's comment syntax, followed by one blank line; a shebang stays on line 1
with the block after it. In `.nix` files the block takes nixfmt's layout, since
nixfmt rewrites any other:

```nix
/*
  SPDX-License-Identifier: MIT
  Copyright (C) 2026 Jaxxen
*/
```

`update.sh` keeps the block in `pins.nix` when it rewrites the pins, and the one
in `system-ca.py` marks this package's addition to an Apache-2.0 file. `LICENSE`
and `flake.lock` can't carry a block, so `REUSE.toml` annotates them. `LICENSE`
holds the license text, and `LICENSES/MIT.txt`, where REUSE looks for it, is a
symlink to it. Keep that direction: GitHub reads a symlinked `LICENSE` as its
target path and stops detecting the license. Confirm with the user before adding
or changing any SPDX block or annotation.

## Hosting

`github.com/nixipi/nix-awscli2` is canonical. Every hosting step, from
pushing to pull requests, their comments and the repository's secrets, is
outward-facing and is confirmed with the user first. The updates `update.yml`
lands on its own are the exception.
