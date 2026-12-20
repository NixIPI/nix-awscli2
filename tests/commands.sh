#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jaxxen

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
tmp=$(cd "$tmp" && pwd -P)

unset AWS_PROFILE AWS_SESSION_TOKEN
export AWS_CONFIG_FILE=/dev/null AWS_SHARED_CREDENTIALS_FILE=/dev/null
export AWS_ACCESS_KEY_ID=AKIAIOSFODNN7EXAMPLE # not a leak: AWS' public example key, test-only
export AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY # not a leak: AWS' public example key, test-only
export AWS_DEFAULT_REGION=us-east-1

expect() {
  local name=$1 want=$2 got
  shift 2
  echo "» $name"
  got=$("$@")
  case $got in
    "$want"*) ;;
    *)
      printf '%s: expected "%s", got "%s"\n' "$name" "$want" "$got" >&2
      exit 1
      ;;
  esac
}

system=$(nix eval --impure --raw --expr builtins.currentSystem)

echo "» the release can be trusted, before it runs outside the sandbox"
trust=$(nix eval --raw ".#checks.$system" --apply \
  'checks: toString (builtins.filter (name: builtins.hasAttr name checks) [ "signed" "compiled" "review" "behavior" ])')
[ -n "$trust" ]
for name in $trust; do
  nix build ".#checks.$system.$name" --no-link
done

version=$(nix eval --raw .#awscli2.version)
out=$(nix build . --no-link --print-out-paths)

banner="aws-cli/$version "
which_aws='command -v aws && aws --version'
ours="$out/bin/aws
$banner"

expect "nix build .#awscli2" "$out" nix build .#awscli2 --no-link --print-out-paths
expect "nix run ." "$banner" nix run . -- --version
expect "nix run .#awscli2" "$banner" nix run .#awscli2 -- --version
expect "nix shell ." "$ours" nix shell . -c sh -c "$which_aws"
expect "nix shell .#awscli2" "$ours" nix shell .#awscli2 -c sh -c "$which_aws"
expect "nix develop" "$ours" nix develop . -c sh -c "$which_aws"
expect "nix fmt" "treefmt" nix fmt -- --version

nix profile add --profile "$tmp/profile" .
expect "nix profile add" "$banner" "$tmp/profile/bin/aws" --version

consumer=("path:$PWD/tests/consumer" --override-input nix-awscli2 "$PWD" --no-write-lock-file)
expect "a flake's dev shell, through the overlay" "$ours" \
  nix develop "${consumer[@]}" -c sh -c "$which_aws"
expect "a flake's package, without the overlay" "$out" \
  nix build "${consumer[@]}" --no-link --print-out-paths

mkdir "$tmp/readme"
awk '/^## Usage$/ { usage = 1 } usage && /^```nix$/ { on = 1; next } on && /^```$/ { exit } on' \
  README.md >"$tmp/readme/flake.nix"
cat >"$tmp/readme/configuration.nix" <<NIX
{
  nixpkgs.hostPlatform = "${system%%-*}-linux";
  boot.isContainer = true;
  system.stateVersion = "26.05";
}
NIX
nixpkgs=$(nix eval --impure --raw --expr \
  '(builtins.fromJSON (builtins.readFile ./flake.lock)).nodes.nixpkgs.locked.rev')
readme=("path:$tmp/readme#nixosConfigurations.host.config.system.path" --no-write-lock-file
  --override-input nix-awscli2 "$PWD" --override-input nixpkgs "github:nixos/nixpkgs/$nixpkgs")
if [ "${system#*-}" = linux ]; then
  path=$(nix build "${readme[@]}" --no-link --print-out-paths)
  expect "the README's NixOS configuration" "$out/bin/aws" readlink -f "$path/bin/aws"
else
  expect "the README's NixOS configuration, evaluated only" /nix/store/ nix eval --raw "${readme[@]}"
fi

echo "» AWS answers over TLS"
if answer=$("$out/bin/aws" sts get-caller-identity 2>&1); then
  echo "AWS accepted the example credentials" >&2
  exit 1
fi
case $answer in
  *InvalidClientTokenId*) ;;
  *)
    echo "$answer" >&2
    exit 1
    ;;
esac
