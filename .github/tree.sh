#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jaxxen

# Lists every file in a commit with its mode and hash, but leaves out the hash of one that may differ:
# tree.sh <commit or branch> <file>

set -euo pipefail

gh api "repos/$REPO/git/trees/$1?recursive=1" | jq -er --arg file "$2" '
  if .truncated then error("GitHub cut the list short") else
    [.tree[] | select(.type != "tree") | "\(.mode) \(if .path == $file then "" else .sha end) \(.path)"]
    | if any(.[]; endswith("  \($file)")) then .[] else error("it has no \($file)") end
  end'
