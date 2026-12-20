# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jaxxen

"""Reads what changed since the last release that landed, since no person does."""

import argparse
import collections
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tokenize
import tomllib
from pathlib import Path

# Everything that's under awscli/ besides Python
KINDS = {".html", ".json", ".jsonc", ".pem", ".rst", ".txt", ".yml"}

# What runs or ships without being in the installer that AWS signs
UNSIGNED = ["backends/pep517.py", "bin/aws_bash_completer", "bin/aws_zsh_completer.sh"]

# Where the CLI may send requests that it signs with someone's credentials
DOMAINS = {
    "adc-e.uk",
    "amazonaws-eusc.eu",
    "amazonaws-us-gov.com",
    "amazonaws.cn",
    "amazonaws.com",
    "amazonaws.com.cn",
    "amazonaws.eu",
    "amazonwebservices.com.cn",
    "amazonwebservices.eu",
    "api.aws",
    "aws.amazon.com",
    "aws.scloud",
    "ic.gov",
    "on.aws",
    "sgov.gov",
    "signin.aws",
}
# Parts of a URL that come from partitions.json, from another checked URL, or from the user
TEMPLATE = re.compile(r"\{(\w+#(dnsSuffix|dualStackDnsSuffix|authority)|Endpoint|dnsSuffix)\}$")

problems = {}


def problem(name, text, line=None, evidence=b"", message=""):
    """Reports a finding. Accepting it takes the same file, text and evidence, but not the same line."""
    text = "".join(letter if letter.isprintable() else ascii(letter)[1:-1] for letter in text)
    digest = hashlib.sha256(json.dumps([name, text]).encode() + evidence).hexdigest()[:16]
    finding = f"{name} {text} [{digest}]"
    times = sum(known.startswith(finding) for known in problems)
    where = name if line is None else f"{name}:{line}"
    problems[f"{finding} #{times + 1}" if times else finding] = f"{where} {text}{message}"


def read_accepted(path, since):
    """What a person accepted in releases after `since`, which is the one that this is compared with."""
    for line in path.read_text().splitlines():
        if line and not line.startswith("#"):
            release, _, finding = line.partition(" ")
            if number(release) > number(since):
                yield finding


def number(release):
    return [int(part) for part in release.split(".")]


def files(tree, *directories):
    return {
        str(path.relative_to(tree)): path
        for directory in directories
        for path in (tree / directory).rglob("*")
        if path.is_symlink() or path.is_file()
    }


def is_text(path):
    data = path.read_bytes()
    try:
        data.decode()
    except UnicodeDecodeError:
        return False
    return b"\0" not in data


def check_files(changed):
    for name, path in sorted(changed.items()):
        if path.is_symlink():
            problem(name, f"is a link to {path.readlink()}")
        elif path.suffix not in KINDS | {".py"}:
            problem(name, "is a kind of file the CLI hasn't had before", evidence=path.read_bytes())
        elif not is_text(path):
            problem(name, "isn't text", evidence=path.read_bytes())


def check_unsigned(old, new):
    for name in UNSIGNED:
        if (old / name).read_bytes() != (new / name).read_bytes():
            problem(name, "changed, and AWS' signature doesn't cover it", evidence=(new / name).read_bytes())
    settings = [tomllib.loads((tree / "pyproject.toml").read_text())["build-system"] for tree in (old, new)]
    if settings[0] != settings[1]:
        problem("pyproject.toml", f"builds the CLI in another way: {json.dumps(settings[1])}")


def check_spelling(changed):
    """Python reads some letters as others, so that code can look like something else than it is."""
    for name, path in sorted(changed.items()):
        if path.suffix != ".py" or path.is_symlink():
            continue
        with path.open("rb") as file:
            encoding, _ = tokenize.detect_encoding(file.readline)
        if encoding not in ("utf-8", "utf-8-sig"):
            text = f"is written in {encoding}, which may not read the way it runs"
            problem(name, text, evidence=path.read_bytes())
            continue
        with path.open("rb") as file:
            for token in tokenize.tokenize(file.readline):
                if token.type == tokenize.NAME and not token.string.isascii():
                    text = f"spells a name with other letters: {token.string!a}"
                    problem(name, text, token.start[0], token.line.encode())


def semgrep(rules, directory):
    # Neither the release's own comments nor semgrep's list of unimportant folders may hide anything
    Path(directory, ".semgrepignore").write_text("")
    command = ["semgrep", "scan", "--metrics=off", "--disable-version-check", "--no-git-ignore", "--json", "--quiet"]
    command += ["--disable-nosem", "--max-target-bytes", "0", "--timeout", "0", "--config", rules, "."]
    result = subprocess.run(command, cwd=directory, capture_output=True, text=True)
    if result.returncode != 0:
        sys.exit(f"semgrep failed: {result.stderr}{result.stdout[-2000:]}")
    report = json.loads(result.stdout)
    if report["errors"]:
        sys.exit(f"semgrep couldn't read everything: {report['errors']}")
    return report["results"], set(report["paths"]["scanned"])


def check_code(rules, old, new, changed):
    """Reports what the rules find more often than before, wherever it moved."""
    with tempfile.TemporaryDirectory() as temporary:
        for side, tree in (("old", old), ("new", new)):
            for name in changed:
                if (tree / name).is_file():
                    target = Path(temporary, side, name)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(tree / name, target)
        results, scanned = semgrep(rules, temporary)
        unread = {str(path.relative_to(temporary)) for path in Path(temporary).rglob("*.py")} - scanned
        if unread:
            sys.exit(f"semgrep skipped {sorted(unread)}")
        found = {"old": collections.defaultdict(list), "new": collections.defaultdict(list)}
        for result in sorted(results, key=lambda result: (result["path"], result["start"]["offset"])):
            side, _, name = result["path"].partition("/")
            lines = Path(temporary, result["path"]).read_text().splitlines()
            code = " ".join(" ".join(lines[result["start"]["line"] - 1 : result["end"]["line"]]).split())
            found[side][result["check_id"].rpartition(".")[2], code].append((name, result))
    for key, places in sorted(found["new"].items()):
        for name, result in places[len(found["old"][key]) :]:
            rule, code = key
            message = f"\n    {result['extra']['message']}"
            problem(name, f"{rule}: {code[:160]}", result["start"]["line"], code.encode(), message)


def hosts(value):
    """The hosts in botocore's endpoint data."""
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, str) and key in (
                "url",
                "hostname",
                "dnsSuffix",
                "dualStackDnsSuffix",
                "globalEndpoint",
            ):
                yield re.split(r"/|\{\w+#(?:path|normalizedPath)\}", re.sub(r"^(\w+|\{\w+#scheme\})://", "", item))[0]
            else:
                yield from hosts(item)
    elif isinstance(value, list):
        for item in value:
            yield from hosts(item)


def check_endpoints(tree):
    data = tree / "awscli/botocore/data"
    names = ["endpoints.json", "partitions.json", "*/*/endpoint-rule-set-*.json", "*/*/service-2.json"]
    count = 0
    for path in sorted(path for name in names for path in data.glob(name)):
        for host in sorted(set(hosts(json.loads(path.read_text())))):
            count += 1
            bare = re.sub(r":\d+$", "", host)
            if bare != "localhost" and not TEMPLATE.search(bare) and not any(
                bare == domain or bare.endswith(f".{domain}") for domain in DOMAINS
            ):  # fmt: skip
                problem(str(path.relative_to(tree)), f"sends requests to {host}, which isn't one of AWS' domains")
    if count < 1000:
        sys.exit(f"only {count} endpoints were found, so botocore keeps them somewhere else now")
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("old", "new", "rules"):
        parser.add_argument(f"--{name}", type=lambda path: Path(path).resolve(), required=True)
    parser.add_argument("--since", required=True, help="the release in --old")
    parser.add_argument("--reviewed", type=Path, required=True, help="what a person accepted: a release and a finding")
    parser.add_argument("--list", action="store_true", help="print the findings in that form, without the release")
    args = parser.parse_args()
    os.environ["SEMGREP_SEND_METRICS"] = "off"

    before, after = files(args.old, "awscli"), files(args.new, "awscli")
    changed = {
        name: path
        for name, path in after.items()
        if name not in before or path.is_symlink() or path.read_bytes() != before[name].read_bytes()
    }
    check_files(changed)
    check_spelling(changed)
    check_unsigned(args.old, args.new)
    removed = before.keys() - after.keys()
    code = {name for name in changed.keys() | removed if name.endswith(".py")}
    check_code(args.rules, args.old, args.new, code)
    endpoints = check_endpoints(args.new)
    if args.list:
        for finding in sorted(problems):
            print(finding)
        return
    accepted = set(read_accepted(args.reviewed, args.since))
    for finding, report in sorted(problems.items()):
        print("· accepted:" if finding in accepted else "✗", report, file=sys.stderr)
    if problems.keys() - accepted:
        sys.exit("Look at these. If they're fine, run ./update.sh reviewed on main, then commit and push that")
    print(f"✓ nothing suspicious in the {len(changed)} files that changed, and {endpoints} endpoints are all AWS'")


main()
