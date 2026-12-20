#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jaxxen

# Lets an updated file through only if nothing but versions and hashes changed in it:
# guard.sh <latest | awscli2 | nixpkgs> <current file> <updated file>

set -euo pipefail

target=$1 current=$2 updated=$3

refuse() {
  echo "The guard refuses this update: $1" >&2
  exit 1
}

case $target in
  latest | awscli2)
    version='[0-9]+(\.[0-9a-z]+)*'
    hash='sha256-[A-Za-z0-9+/]{43}='
    url='https://files\.pythonhosted\.org/packages/[0-9a-f]{2}/[0-9a-f]{2}/[0-9a-f]{60}/[A-Za-z0-9._-]+'
    header=$(sed '/^{/,$d' "$current")
    updated_header=$(sed '/^{/,$d' "$updated")
    [ "$header" = "$updated_header" ] || refuse "its header changed"
    other=$(sed -n '/^{/,$p' "$updated" | grep -vxE \
      "[{}]| +\};| +[a-zA-Z][a-zA-Z0-9_-]* = \{| +version = \"$version\";| +(hash|signature) = \"$hash\";| +url = \"$url\";" \
      || true)
    [ -z "$other" ] || refuse "it has more than versions and hashes: ${other:0:300}"
    old=$(sed -nE 's/^  version = "(.*)";$/\1/p' "$current")
    new=$(sed -nE 's/^  version = "(.*)";$/\1/p' "$updated")
    [[ $new =~ ^2\.[0-9]+\.[0-9]+$ ]] || refuse "$new isn't a release of the AWS CLI v2"
    newest=$(printf '%s\n' "$old" "$new" | sort -V | tail -n 1)
    if [ "$old" = "$new" ] || [ "$newest" != "$new" ]; then
      refuse "$new isn't newer than $old"
    fi
    # The review check compares the release with this one
    old_hash=$(sed -nE 's/^  hash = "(.*)";$/\1/p' "$current")
    previous=$(sed -n '/^  previous = {$/,/^  };$/p' "$updated")
    expected=$(printf '  previous = {\n    version = "%s";\n    hash = "%s";\n  };' "$old" "$old_hash")
    [ "$previous" = "$expected" ] || refuse "it doesn't name $old as the previous release"
    if [ "$target" = awscli2 ]; then
      ./update.sh waited "$new" || refuse "AWS hasn't offered $new for long enough to go on main"
    fi
    ;;
  nixpkgs)
    rest='del(.nodes.nixpkgs.locked | .rev, .narHash, .lastModified)'
    old=$(jq -S "$rest" "$current")
    new=$(jq -S "$rest" "$updated")
    [ "$old" = "$new" ] || refuse "more than nixpkgs' revision changed"
    jq -en --slurpfile old "$current" --slurpfile new "$updated" '
      $old[0].nodes.nixpkgs.locked as $old | $new[0].nodes.nixpkgs.locked as $new
      | ($new.rev | test("^[0-9a-f]{40}$")) and ($new.narHash | test("^sha256-[A-Za-z0-9+/]{43}=$"))
        and ($new.lastModified | type == "number") and $new.lastModified > $old.lastModified
    ' >/dev/null || refuse "its nixpkgs isn't a newer revision"
    ;;
  *) refuse "there's no such target as $target" ;;
esac
echo "The guard lets this update through."
