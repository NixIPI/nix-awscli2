#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jaxxen

# ok: only-known-hosts
repo=https://github.com/aws/aws-cli
# ruleid: only-known-hosts
repo=https://github.com/someone/aws-cli
# ok: verified-downloads
curl -fsSL -o file "$repo"
# ruleid: verified-downloads
curl -sSL -o file "$repo"
# ruleid: verified-downloads
curl -fsSL --insecure "$repo"
# ruleid: verified-downloads
wget "$repo"
# ruleid: runs-nothing-it-downloads
curl -fsSL "$repo" | bash
# ruleid: runs-nothing-it-downloads
eval "$something"
# ok: runs-nothing-it-downloads
eval "$steps"
# ruleid: nix-keeps-its-guard-up
nix build --option sandbox false
# ruleid: nix-keeps-its-guard-up
nix build --impure .#something
# ok: nix-keeps-its-guard-up
nix eval --impure --raw --expr builtins.currentSystem
# ruleid: only-the-workflow-writes-to-git
git push origin main
# ok: only-the-workflow-writes-to-git
git ls-remote "$repo"
