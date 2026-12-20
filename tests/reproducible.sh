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

nix build "${packages[@]}" --no-link
nix build "${packages[@]}" --no-link --rebuild --max-jobs 1 --keep-going
echo "✓ ${#packages[@]} packages came out bit for bit the same"
