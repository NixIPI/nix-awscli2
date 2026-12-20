#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jaxxen

# Moves macos to the commit of main that was tested, or with `due`, says whether that needs testing

set -euo pipefail

# How $2 relates to $1: identical, ahead, behind or diverged
compare() {
  gh api "repos/$REPO/compare/$1...$2?per_page=1" --jq .status
}

position=$(compare main "$BASE")
case $position in
  identical | behind) ;;
  *)
    echo "::error::$BASE isn't on main."
    exit 1
    ;;
esac

if ! macos=$(gh api "repos/$REPO/git/ref/heads/macos" --jq .object.sha 2>/dev/null); then
  macos= # gh prints the error as if it were the answer
else
  position=$(compare "$macos" "$BASE")
  case $position in
    identical | behind)
      echo "macos already has $BASE."
      exit 0
      ;;
    *) ;;
  esac
fi

if [ "${1:-}" = due ]; then
  echo "$BASE needs testing on macOS."
  echo "due=true" >>"$GITHUB_OUTPUT"
  exit 0
fi
if [ -n "$macos" ]; then
  gh api --silent -X PATCH "repos/$REPO/git/refs/heads/macos" -f sha="$BASE" -F force=false
else
  gh api --silent "repos/$REPO/git/refs" -f ref=refs/heads/macos -f sha="$BASE"
fi
echo "macos is at $BASE."
