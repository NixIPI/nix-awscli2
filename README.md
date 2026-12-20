<!-- SPDX-License-Identifier: MIT
  -- Copyright (C) 2026 Jaxxen
  -->

# nix-awscli2

[![check](https://github.com/jaxxen-dev/nix-awscli2/actions/workflows/check.yml/badge.svg)](https://github.com/jaxxen-dev/nix-awscli2/actions/workflows/check.yml)

**The latest AWS CLI v2 for Nix.** nixpkgs' `awscli2` often trails the AWS CLI by weeks or months,
and new commands and services only reach it when it catches up. This flake's overlay replaces
`awscli2` with a current release, built from source and checked against the installer that AWS
signs. The repository updates itself with nobody involved: `latest` gets a release as soon as it
passes the tests, and `main` gets it three days after AWS signed it. On a Mac, use `macos`, which
follows `main` once it passes there too.

---

## Usage

Add the flake and its overlay, then use `awscli2` as usual:

```nix
{
  inputs = {
    nixpkgs.url = "github:nixos/nixpkgs/nixos-unstable";
    nix-awscli2 = {
      url = "github:jaxxen-dev/nix-awscli2";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs = { nixpkgs, nix-awscli2, ... }: {
    nixosConfigurations.host = nixpkgs.lib.nixosSystem {
      modules = [
        ./configuration.nix
        (
          { pkgs, ... }:
          {
            nixpkgs.overlays = [ nix-awscli2.overlays.default ];
            environment.systemPackages = [ pkgs.awscli2 ];
          }
        )
      ];
    };
  };
}
```

The overlay works anywhere nixpkgs takes overlays: `import nixpkgs { overlays = [ … ]; }`, a NixOS
or home-manager `nixpkgs.overlays`, or a dev shell. Every package that takes `awscli2` from that
nixpkgs gets the new one too.

`inputs.nixpkgs.follows` is optional. The overlay always builds with the Python and the compilers of
the nixpkgs it's applied to; the flake's own nixpkgs is only used by its `packages`, so following
yours just saves a download.

Without the overlay, take the package directly, built with this flake's pinned nixpkgs:

```nix
nix-awscli2.packages.${system}.awscli2
```

Or run it without installing anything:

```bash
nix run github:jaxxen-dev/nix-awscli2 -- --version
```

### Which branch

| Branch | Gets a release | Tested on | URL |
| --- | --- | --- | --- |
| `main` | 72 hours after AWS signed it | Linux | `github:jaxxen-dev/nix-awscli2` |
| `latest` | as soon as it passes the checks | Linux | `github:jaxxen-dev/nix-awscli2/latest` |
| `macos` | once `main` has it and it passes on macOS | Linux and macOS | `github:jaxxen-dev/nix-awscli2/macos` |

`main` and `latest` pass the same checks. The wait is for what those can't see: most attacks on open
source packages are found by others within days[^wait]. Since AWS often releases on a Friday, 72
hours is also what it takes for every release to go through a whole working day first. Use `latest`
if you need new commands the day they come out.

The other two branches have the package for macOS as well, but nothing has tested it there yet.

---

## How it works

- `pins.nix` holds the AWS CLI release, every library it needs, and their hashes. `update.sh` writes
  it.
- `package.nix` builds the CLI from its GitHub tag with your nixpkgs' `python3`. The libraries are
  the exact files that AWS locks for the release, not nixpkgs' versions of them, so the CLI runs the
  same code here as in AWS' own installer.
- The CLI's unit tests run before it's built, in a build of their own.
- CA certificates come from `NIX_SSL_CERT_FILE`, `SSL_CERT_FILE`,
  `/etc/ssl/certs/ca-certificates.crt` or `/etc/ssl/cert.pem`, whichever exists first, and otherwise
  nixpkgs' `cacert`. Unlike with nixpkgs' `awscli2`, that includes S3 transfers through awscrt.
  `AWS_CA_BUNDLE` and `ca_bundle` still take precedence. This is the only change to the CLI's code,
  in `system-ca.py`.
- `aws help` uses groff and less from your `PATH`, or nixpkgs' when you don't have them.
- Shell completion for bash and zsh is installed.

### Updates

The [update workflow](.github/workflows/update.yml) is scheduled every 15 minutes, though GitHub can
start it hours late, and looks for something to update:

- `latest` is always `main` with the newest release that AWS has signed.
- `main` takes the newest release that AWS signed at least 72 hours ago, and skips one that AWS
  replaced within 12 hours. It also moves to a new nixos-unstable once the pinned one is a week old.

Every update goes the same way:

1. `update.sh` writes the new pins, and `github-actions[bot]` opens a pull request with them.
2. The [check workflow](.github/workflows/check.yml) tests that commit on x86_64 and aarch64 Linux.
3. If everything passes, the branch moves forward to that same commit. If anything fails, the pull
   request stays open, and the same update is tried again, at most twice a day.

When a release's turn comes on `main`, everything is looked up, downloaded and checked again. So one
that AWS has withdrawn by then, or that needs a library PyPI has removed or quarantined, never gets
there. `latest` goes back to the newest release that AWS still offers.

The [macos workflow](.github/workflows/macos.yml) tests `main` on aarch64 macOS after every update
and once a day, and moves `macos` to the same commit if everything passes. If something fails,
`macos` stays at the last commit that worked until a later test passes. Linux never waits for it.

No branch is ever rewritten, so the commit in your `flake.lock` stays available.

---

## Trust

Nobody reads an update before it lands, and this tool holds your credentials. So the checks assume
that a release could be malicious, and they're modeled on how the
[XZ backdoor](https://research.swtch.com/xz-timeline) got as far as it did:

| If… | then… |
| --- | --- |
| the source on GitHub isn't what AWS released | `signed` fails. It verifies AWS' PGP signature on its installer, then compares every Python module, data file and completion in this package with the ones inside it. |
| a library on PyPI was tampered with | `signed` fails too. Each library has to be the file whose hash AWS locked, with the modules that AWS signed. |
| awscrt's release archive has something that git doesn't, as XZ's did | `compiled` fails. It compares every file in the archive with the git tag. |
| compiled code does more than it should | `compiled` fails. awscrt has to use and offer the same functions as AWS' signed build, with none of the load-time hooks that XZ used. |
| a payload hides in test files or the build script | it has nothing to work with. Test files are deleted before any of the CLI's code runs, its tests run where they can't reach the package, and what's installed has to match the source. Every Linux build also has to come out bit for bit the same twice. |
| somebody at AWS adds something malicious, and it gets signed | `review` and `behavior` may catch it, and `main` waits 72 hours for others to. `review` goes over what changed since the last release with semgrep, looking for the ways that code hides, like running what it unpacks or turning off TLS checks, and for requests to anywhere but AWS. `behavior` runs the CLI in a home full of planted secrets, now and 400 days from now, and accounts for every file, connection and program. |
| the updater is compromised | it can only propose versions and hashes. The job that reads what others publish can't write to the repository or choose which scripts the others run, and a guard turns down everything else. For `main`, the guard asks AWS itself how old the release is. |
| one of these checks quietly stops working | `attacks` fails. It tampers with the release in dozens of ways, and expects every one to be noticed. |

What's left is a change that AWS signs, that looks like ordinary code, and that does nothing unusual
in the tests. Three others are trusted as well: nixpkgs, for Python, the compilers and everything
below them, and GitHub and the Nix installer, for running the updates. On macOS, `compiled` and
`behavior` don't run, and nothing checks that builds are reproducible. Your `flake.lock` decides
when you take an update.

`review` stops a release that only looks suspicious too. It would have stopped 6 of the 149 releases
from May to December 2026, so about one a month waits for somebody to look at it. To let it through:

1. On `main`, run `./update.sh reviewed`. It prints what the review found, and accepts exactly that
   in `tests/supply-chain/reviewed.txt`.
2. Look at each finding in the AWS CLI's code.
3. If they're all fine, run `./ci.sh`, commit, and push to `main`. `latest` then gets the release
   within hours, and `main` still waits for its turn.

To check all of this on your own machine:

```bash
nix flake check github:jaxxen-dev/nix-awscli2 -L --max-jobs 1
```

### Other tests

- The CLI's own unit, functional and blackbox tests, against the installed package
- S3 uploads, downloads and syncs over TLS against a local S3 server, with both of the CLI's
  transfer clients, which must trust the server's certificate only when told to
- Help, configuration, request signing, and completion in bash and zsh
- The overlay, `override` with another Python, `nix build`, `nix run`, `nix shell`, `nix develop`,
  `nix fmt` and `nix profile add`, and this page's NixOS configuration
- An answer from AWS itself, to a request signed with AWS' example credentials
- `update.sh`, which must reproduce `pins.nix`, and the workflow's scripts, against a stand-in for
  GitHub and AWS

---

## Caveats

- There's no binary cache: the first build compiles awscrt's C libraries and runs the CLI's unit
  tests, which takes several minutes.
- It's only tested with nixos-unstable. Your nixpkgs only provides Python, the compilers and system
  libraries, so others are likely to work, as long as their Python is one that the CLI supports.
- The libraries get their security fixes when AWS updates them, not when nixpkgs does.
- It only follows v2[^v2], so updating never moves you to a new major version[^v3].
- Only bash and zsh get completion, as in nixpkgs.

---

## Development

`nix develop` opens a shell with the CLI and every linter the checks use. `nix fmt` formats the Nix
files.

Changes go on `main`. The updater makes `latest` from it, so a change there would be undone.

`./ci.sh` runs every step of the check workflow on your machine, for its own system only, and ends
with a summary to paste into a pull request. Stage new files first: Nix doesn't see untracked ones.

| Command | What it does |
| --- | --- |
| `./update.sh` | Moves the pins to the release that `main` is due |
| `./update.sh latest` | Moves them to the newest release that AWS has signed |
| `./update.sh awscli2 2.44.6` | Moves them to a particular newer release |
| `./update.sh nixpkgs` | Updates nixpkgs |
| `./update.sh reviewed` | Accepts what `review` finds in the newest release |
| `./update.sh due` | Only says what there is to update |

[^wait]: See this
    [survey of ten of them](https://blog.yossarian.net/2025/11/21/We-should-all-be-using-dependency-cooldowns).
[^v2]: When AWS releases v3, this repository keeps updating `awscli2`. It will only be archived once
    AWS drops support for v2.
[^v3]: `awscli3` will get a new, very similar repository of its own.
