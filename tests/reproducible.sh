#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jaxxen

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

libraries=$(nix eval --raw .#awscli2.libraries --apply 'all: toString (builtins.attrNames all)')
packages=(.#awscli2)
for library in $libraries; do
  packages+=(".#awscli2.libraries.$library")
done

system=$(nix eval --impure --raw --expr builtins.currentSystem)
names=$(nix eval --raw ".#checks.$system.signed.sources" --apply 'all: toString (builtins.attrNames all)')
sources=()
for name in $names; do
  sources+=(".#checks.$system.signed.sources.$name")
done

nix build "${sources[@]}" "${packages[@]}" --no-link
nix build "${sources[@]}" --no-link --rebuild --keep-going
echo "✓ ${#sources[@]} downloads have the same hash when they aren't in the store yet"
nix build "${packages[@]}" --no-link --rebuild --max-jobs 1 --keep-going
echo "✓ ${#packages[@]} packages came out bit for bit the same"
