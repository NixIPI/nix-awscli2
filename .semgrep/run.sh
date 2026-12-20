#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jaxxen

# Tests semgrep's rules on their own cases, then scans the repository with them

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

check() {
  local rules=$1 cases=$2
  shift 2
  echo "» $rules"
  semgrep --test --metrics=off --config ".semgrep/$rules.yml" ".semgrep/$rules.$cases"
  if [ $# -gt 0 ]; then
    semgrep scan --metrics=off --disable-version-check --no-git-ignore --error --quiet \
      --config ".semgrep/$rules.yml" "$@"
  fi
}

check upstream py
check workflows test.yml .github/workflows/*.yml
check nix test.nix flake.nix package.nix pins.nix tests/default.nix tests/consumer/flake.nix
check shell test.sh .github/*.sh .semgrep/run.sh ci.sh update.sh tests/*.sh
