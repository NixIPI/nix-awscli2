#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jaxxen

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
tmp=$(cd "$tmp" && pwd -P)

cp -R .github .semgrep flake.nix flake.lock package.nix pins.nix system-ca.py tests update.sh "$tmp/"
expected=$PWD
cd "$tmp"
version=$(nix eval --raw --file pins.nix version)
previous=$(nix eval --raw --file pins.nix previous.version)
previous_hash=$(nix eval --raw --file pins.nix previous.hash)
export GITHUB_OUTPUT=$tmp/output

# Makes pins.nix the one of release $1, with hash $2
pretend() {
  sed -E -e "s|^  version = \".*\";|  version = \"$1\";|" -e "s|^  hash = \".*\";|  hash = \"$2\";|" \
    "$expected/pins.nix" >pins.nix
}

echo "» looking for updates"
sed -E 's/("lastModified": )[0-9]+/\10/; s/("rev": ")[0-9a-f]+/\10/' "$expected/flake.lock" >flake.lock
pretend 2.33.0 "$previous_hash"
./update.sh due | tee due
grep -Ex 'nixpkgs [0-9a-f]{12}' due
release=$(sed -nE 's/^latest (2\.[0-9]+\.[0-9]+)$/\1/p' due)
waited=$(sed -nE 's/^awscli2 (2\.[0-9]+\.[0-9]+)$/\1/p' due)
newest=$(printf '%s\n' "$version" "$waited" "$release" | sort -V | tail -n 1)
[ "$newest" = "$release" ]
./update.sh waited "$waited"
now=$(date +%s)
sed -E "s/(\"lastModified\": )[0-9]+/\1$now/" "$expected/flake.lock" >flake.lock
pretend "$release" "$previous_hash"
nothing=$(./update.sh due)
[ -z "$nothing" ]
cp "$expected/pins.nix" "$expected/flake.lock" .

echo "» nothing to update"
./update.sh awscli2 "$version" | grep -F "up to date at $version"
[ ! -e output ]

echo "» refusing a release that AWS hasn't signed"
if ./update.sh awscli2 2.999.0 2>refused; then
  exit 1
fi
grep -F "AWS hasn't published signed installers for 2.999.0" refused
if ./update.sh waited 2.999.0; then
  exit 1
fi
cmp pins.nix "$expected/pins.nix"

echo "» rebuilding pins.nix from the previous release's"
pretend "$previous" "$previous_hash"
sed -E -e '/^    six = \{$/,/^    \};$/d' -e '/^    urllib3 = \{$/,/^    \};$/s/version = ".*"/version = "0.0.0"/' \
  -e '/^  awscrtTree = \{$/,/^  \};$/s/version = ".*"/version = "0.0.0"/' pins.nix >before.nix
cp before.nix pins.nix
./update.sh awscli2 "$version" >report
./.github/guard.sh latest before.nix pins.nix
grep -Fx "title=awscli2: update to $version" output
grep -E '^- six: new → [0-9.]+$' report
grep -E '^- urllib3: 0\.0\.0 → [0-9.]+$' report
grep -Fx "$version" report
diff "$expected/pins.nix" pins.nix

echo "» finding the newest release"
./update.sh latest >newest
head -n 1 newest

system=$(nix eval --impure --raw --expr builtins.currentSystem)
if [ "$system" = x86_64-linux ]; then
  echo "» accepting what the review found in 2.41.2, which makes a file executable"
  list=tests/supply-chain/reviewed.txt
  git init -q .
  git add -A
  pretend 2.41.1 sha256-Vd6/gK5R7Szud+TsGbLBTdvgNfNa+GJP2x7YNshXnqM=
  cp pins.nix before.nix
  ./update.sh reviewed 2.41.2
  grep -E '^2\.41\.2 awscli/[^ ]+\.py [a-z-]+: .*chmod.* \[[0-9a-f]{16}\]$' "$list"
  cmp before.nix pins.nix
  ./update.sh awscli2 2.41.2 >/dev/null
  nix build "path:$tmp#checks.$system.review" --no-link
  cp "$expected/$list" "$list"
  if nix build "path:$tmp#checks.$system.review" --no-link 2>refused; then
    exit 1
  fi
  grep -F 'run ./update.sh reviewed' refused
fi

echo "» updating nixpkgs from an old revision"
nix flake lock "path:$tmp" \
  --override-input nixpkgs github:nixos/nixpkgs/0e38b80e89954d74990f056730ca713b6d95cdd6
cp flake.lock before.lock
./update.sh nixpkgs | grep -F 'from 0e38b80e8995 to '
./.github/guard.sh nixpkgs before.lock flake.lock
grep -Fx 'title=flake: update nixpkgs' output
nix flake metadata "path:$tmp" --no-update-lock-file >/dev/null
