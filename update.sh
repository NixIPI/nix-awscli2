#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jaxxen

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

repo=https://github.com/aws/aws-cli
installer=https://awscli.amazonaws.com/awscli-exe-linux
hours=$((60 * 60))
# How long a release waits for main, where others may find what the checks miss
wait=$((72 * hours))
# A release that AWS replaced faster than this never goes on main
replaced=$((12 * hours))

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

pinned_release() {
  sed -nE '/^  version = /{s/.*"(.*)";$/\1/p;q;}' "${1:-pins.nix}"
}

# The last 100 releases, newest first
all_releases() {
  git ls-remote --tags --refs "$repo" 'refs/tags/2.*' | sed 's#^.*refs/tags/##' \
    | grep -E '^2\.[0-9]+\.[0-9]+$' | sort -Vr | awk 'NR <= 100'
}

# Whether AWS offers its signed installers for $1. $signed_at is when the last of them came out
is_signed() {
  local arch answer date
  signed_at=0
  for arch in x86_64 aarch64; do
    answer=$(curl -sSIL -o /dev/null -w '%{http_code} %header{last-modified}' "$installer-$arch-$1.zip.sig")
    case $answer in
      200\ *)
        date=$(jq -rn --arg date "${answer#* }" '$date | strptime("%a, %d %b %Y %H:%M:%S GMT") | mktime') || exit 1
        if [ "$date" -gt "$signed_at" ]; then
          signed_at=$date
        fi
        ;;
      403\ * | 404\ *) return 1 ;;
      *)
        echo "Couldn't tell whether AWS signed $1: the download server answered $answer" >&2
        exit 1
        ;;
    esac
  done
}

# Whether the release that is_signed just found has waited long enough for main
has_waited() {
  local now
  now=$(date +%s)
  [ "$signed_at" -le $((now - wait)) ]
}

# What main gets after $1: the newest release that has waited and that AWS didn't replace right away.
# It's older than $1 only if AWS no longer offers $1, so that the update fails where someone sees it
next_for_main() {
  local releases release newer_at=
  releases=$(all_releases) || return 1
  for release in $releases; do
    is_signed "$release" || continue
    if [ "$release" = "$1" ]; then
      return
    fi
    if has_waited && { [ -z "$newer_at" ] || [ $((newer_at - signed_at)) -ge "$replaced" ]; }; then
      echo "$release"
      return
    fi
    newer_at=$signed_at
  done
}

# What latest gets when main has $1: the newest release with signed installers. If there's none a day
# after a release came out, the newest release anyway, so that this update fails visibly too
next_for_latest() {
  local releases release oldest tagged now
  releases=$(all_releases) || return 1
  releases=$(printf '%s\n' "$1" "$releases" | sort -Vru | sed "/^${1//./\\.}\$/,\$d")
  for release in $releases; do
    if is_signed "$release"; then
      echo "$release"
      return
    fi
  done
  [ -n "$releases" ] || return 0
  oldest=${releases##*$'\n'}
  git init -q "$tmp/tag" || return 1
  git -C "$tmp/tag" fetch -q --depth 1 --filter=tree:0 "$repo" "refs/tags/$oldest" || return 1
  tagged=$(git -C "$tmp/tag" log -1 --format=%ct FETCH_HEAD) || return 1
  now=$(date +%s)
  if [ "$tagged" -lt $((now - 24 * hours)) ]; then
    echo "${releases%%$'\n'*}"
  fi
}

if [ "${1:-}" = waited ]; then
  is_signed "$2" && has_waited
  exit
fi

if [ "${1:-}" = due ]; then
  pinned=$(pinned_release)
  release=$(next_for_latest "$pinned")
  if [ -n "$release" ]; then
    echo "latest $release"
  fi
  release=$(next_for_main "$pinned")
  if [ -n "$release" ]; then
    echo "awscli2 $release"
  fi
  locked=$(jq -r .nodes.nixpkgs.locked.rev flake.lock)
  locked_at=$(jq .nodes.nixpkgs.locked.lastModified flake.lock)
  now=$(date +%s)
  if [ "$locked_at" -lt $((now - 7 * 24 * hours)) ]; then
    rev=$(git ls-remote https://github.com/nixos/nixpkgs refs/heads/nixos-unstable | cut -f1)
    if [ "$rev" != "$locked" ]; then
      echo "nixpkgs ${rev:0:12}"
    fi
  fi
  exit 0
fi

if [ -z "${NIX_AWSCLI2_UPDATE_SHELL:-}" ]; then
  rm -rf "$tmp"
  NIX_AWSCLI2_UPDATE_SHELL=1 exec nix shell --inputs-from . \
    nixpkgs#bash nixpkgs#coreutils nixpkgs#curl nixpkgs#findutils nixpkgs#gawk nixpkgs#git \
    nixpkgs#gnugrep nixpkgs#gnused nixpkgs#jq nixpkgs#nix-prefetch-git \
    -c "$PWD/update.sh" "$@"
fi
shopt -s inherit_errexit

report() {
  if [ -n "${GITHUB_OUTPUT:-}" ]; then
    {
      echo "title=$1"
      echo "body<<NIX_AWSCLI2_EOF"
      echo "$2"
      echo "NIX_AWSCLI2_EOF"
    } >>"$GITHUB_OUTPUT"
  fi
  echo "$1"
  echo
  echo "$2"
}

# Writes the JSON in $1 to pins.nix, below its header
write_pins() {
  {
    sed '/^{/,$d' pins.nix
    jq -r '
      def packages: to_entries | sort_by(.key) | from_entries | map_values({version, url, hash});
      def render($indent):
        to_entries[]
        | if .value | type == "object"
          then "\($indent)\(.key) = {", (.value | render($indent + "  ")), "\($indent)};"
          else "\($indent)\(.key) = \"\(.value)\";"
          end;
      {
        version,
        hash,
        previous: (.previous | {version, hash}),
        installers: (.installers | map_values({hash, signature})),
        awscrtTree: (.awscrtTree | {version, hash}),
        libraries: (.libraries | packages),
        build: (.build | packages),
        test: (.test | packages)
      }
      | "{", render("  "), "}"' <<<"$1"
  } >"$tmp/pins.nix"
  cat "$tmp/pins.nix" >pins.nix
}

release=${2:-}
pins=$(nix eval --json --file pins.nix)
version=$(pinned_release)
accepted=tests/supply-chain/reviewed.txt

case ${1:-awscli2} in
  awscli2) next=next_for_main ;;
  latest) next=next_for_latest ;;
  reviewed)
    # In a copy that has main's pins, moved to the release that the review stopped
    copy=$tmp/repository
    mkdir "$copy"
    git ls-files -coz --exclude-standard >"$tmp/files"
    xargs -0 cp -P --parents -t "$copy" <"$tmp/files"
    if git show HEAD:./pins.nix >"$tmp/landed.nix" 2>/dev/null; then
      cp "$tmp/landed.nix" "$copy/pins.nix"
    fi
    main=$(pinned_release "$copy/pins.nix")
    (cd "$copy" && ./update.sh latest "$release" >/dev/null)
    release=$(pinned_release "$copy/pins.nix")
    if [ "$release" = "$main" ]; then
      echo "There's no release newer than main's $main to review."
      exit 0
    fi
    findings=$(nix build --no-link --print-out-paths "path:$copy#checks.x86_64-linux.review.findings")
    # What main has passed is no longer needed
    {
      sed "s/^/$release /" "$findings"
      while read -r reviewed finding; do
        newest=$(printf '%s\n' "$main" "$reviewed" | sort -V | tail -n 1)
        if [[ $reviewed == 2.* ]] && [ "$newest" != "$main" ]; then
          echo "$reviewed $finding"
        fi
      done <"$accepted"
    } | sort -Vu >"$tmp/accepted"
    header=$(sed '/^$/,$d' "$accepted")
    printf '%s\n\n' "$header" | cat - "$tmp/accepted" >"$tmp/reviewed"
    cat "$tmp/reviewed" >"$accepted"
    echo "$accepted accepts what the review found in $release:"
    echo
    cat "$findings"
    echo
    echo "Commit it only if you've looked at each one and it's fine: $repo/compare/$main...$release"
    exit 0
    ;;
  nixpkgs)
    rev() {
      jq -r .nodes.nixpkgs.locked.rev flake.lock
    }
    old=$(rev)
    nix flake update nixpkgs
    new=$(rev)
    if [ "$old" = "$new" ]; then
      echo "flake.lock is up to date at nixpkgs ${old:0:12}."
      exit 0
    fi
    report "flake: update nixpkgs" "Updates nixpkgs from ${old:0:12} to ${new:0:12} \
([changes](https://github.com/NixOS/nixpkgs/compare/$old...$new))."
    exit 0
    ;;
  *)
    echo "usage: ./update.sh [awscli2 [version] | latest | nixpkgs | reviewed [version] | due]" >&2
    exit 1
    ;;
esac

if [ -z "$release" ]; then
  release=$("$next" "$version")
fi
if [ -z "$release" ] || [ "$release" = "$version" ]; then
  echo "pins.nix is up to date at $version."
  exit 0
fi
newest=$(printf '%s\n' "$version" "$release" | sort -V | tail -n1)
if [ "$newest" != "$release" ]; then
  if [ -z "${2:-}" ]; then
    echo "AWS no longer offers $version. Find out why before going back to $release" >&2
  else
    echo "pins.nix has $version, which is newer than $release" >&2
  fi
  exit 1
fi
if ! is_signed "$release"; then
  echo "AWS hasn't published signed installers for $release" >&2
  exit 1
fi

source=$(nix flake prefetch --json "github:aws/aws-cli/$release")
tree=$(jq -r .storePath <<<"$source")

# The packages that lock file $1 has for Python 3.14, or only $2, one a line: name, version and hashes
locked() {
  awk -v minor=14 -v only="${2:-}" '
    function flush() {
      if (name != "") print name, version, hashes
      name = ""
    }
    /^[A-Za-z0-9._-]+==/ {
      flush()
      split($1, package, "==")
      if (only != "" && package[1] != only) next
      if (match($0, /;.*/)) {
        marker = substr($0, RSTART)
        if (!match(marker, /python_full_version (<|>=) .3\.[0-9]+. *\\?$/)) {
          print "update.sh can\047t tell whether this applies: " $0 >"/dev/stderr"
          exit 1
        }
        split(marker, bound, /3\.|[^0-9]+$/)
        if ((marker ~ /</) ? minor >= bound[2] + 0 : minor < bound[2] + 0) next
      }
      name = package[1]
      version = package[2]
      hashes = ""
    }
    name != "" && match($0, /sha256:[0-9a-f]+/) {
      hashes = hashes "," substr($0, RSTART + 7, RLENGTH - 7)
    }
    END { flush() }
  ' "$1"
}

# Pins for the packages in lock file $1, or only $2, as JSON: a wheel that needs no build if there is
# one, the source otherwise
packages() {
  local name version hashes file sha hash
  : >"$tmp/packages.json"
  locked "$@" >"$tmp/locked"
  while read -r name version hashes; do
    curl -fsSL -o "$tmp/pypi.json" "https://pypi.org/pypi/$name/$version/json"
    file=$(jq -r '
      .urls | map(select(.filename | endswith("-none-any.whl"))) + map(select(.packagetype == "sdist"))
      | .[0] | "\(.url) \(.digests.sha256)"' "$tmp/pypi.json")
    sha=${file#* }
    if [[ "$hashes," != *",$sha,"* ]]; then
      echo "PyPI's $name $version isn't the one aws-cli $release locks" >&2
      exit 1
    fi
    hash=$(nix hash convert --hash-algo sha256 --to sri "$sha")
    jq -n --arg name "$name" --arg version "$version" --arg url "${file% *}" --arg hash "$hash" \
      '{($name): {$version, $url, $hash}}' >>"$tmp/packages.json"
  done <"$tmp/locked"
  jq -s 'add // error("the lock file has none of the packages")' "$tmp/packages.json"
}

libraries=$(packages "$tree/requirements/download-deps/system-sandbox-lock.txt")
build=$(packages "$tree/requirements-base-lock.txt" flit-core)
test=$(packages "$tree/requirements-test-blackbox-lock.txt" localstub)

awscrt=$(jq -r .awscrt.version <<<"$libraries")
awscrt_tree=$(jq .awscrtTree <<<"$pins")
old_awscrt=$(jq -r .version <<<"$awscrt_tree")
if [ "$awscrt" != "$old_awscrt" ]; then
  # nix flake prefetch leaves out git's line ending settings, so it wouldn't get what the build does
  awscrt_tree=$(nix-prefetch-git --quiet --url https://github.com/awslabs/aws-crt-python \
    --rev "refs/tags/v$awscrt" --fetch-submodules | jq --arg version "$awscrt" '{$version, hash}')
fi

installers='{}'
for arch in x86_64 aarch64; do
  zip=$(nix store prefetch-file --json "$installer-$arch-$release.zip" | jq -r .hash)
  signature=$(nix store prefetch-file --json "$installer-$arch-$release.zip.sig" | jq -r .hash)
  installers=$(jq --arg arch "$arch" --arg hash "$zip" --arg signature "$signature" \
    '.[$arch] = {$hash, $signature}' <<<"$installers")
done

# The release on the current commit is the one the review check compares the new one with
landed=$pins
if git show HEAD:./pins.nix >"$tmp/landed.nix" 2>/dev/null; then
  landed=$(nix eval --json --file "$tmp/landed.nix")
fi

new_pins=$(jq -n --arg version "$release" --argjson source "$source" --argjson previous "$landed" \
  --argjson installers "$installers" --argjson awscrtTree "$awscrt_tree" \
  --argjson libraries "$libraries" --argjson build "$build" --argjson test "$test" \
  '{$version, hash: $source.hash, $previous, $installers, $awscrtTree, $libraries, $build, $test}')
write_pins "$new_pins"

moved=$(jq -rn --argjson old "$pins" --argjson new "$new_pins" '
  def versions: .libraries + .build + .test | map_values(.version);
  ($old | versions) as $old | ($new | versions) as $new
  | ($old + $new | keys[]) as $name | select($old[$name] != $new[$name])
  | "- \($name): \($old[$name] // "new") → \($new[$name] // "gone")"')
changelog=$(awk -v new="$release" -v old="$version" '
  $0 == old { exit }
  $0 == new { on = 1 }
  on
' "$tree/CHANGELOG.rst")
if [ "${#changelog}" -gt 50000 ]; then
  changelog="${changelog:0:50000}"$'\n\n…cut short: see the full changelog above.'
fi
body=$(
  echo "Updates the AWS CLI from $version to $release ([changelog]($repo/blob/$release/CHANGELOG.rst))."
  echo
  echo "$moved"
  echo
  echo "<details><summary>Changes since $version</summary>"
  echo
  echo '~~~~~~text'
  echo "${changelog//'~~~'/}"
  echo '~~~~~~'
  echo
  echo "</details>"
)

report "awscli2: update to $release" "$body"
