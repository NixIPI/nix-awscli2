# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jaxxen

"""Checks the libraries that are compiled from source: awscrt's source archive against its git tree,
and what came out of the compiler against the builds AWS signed."""

import argparse
import re
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

# What packaging awscrt adds to its git tree or changes in it
PACKAGING = re.compile(r"PKG-INFO|setup\.cfg|awscrt\.egg-info/.*")
VERSION = re.compile(rb"^__version__ = '[^']*'$", re.M)

# Names for the same functions of the C library that differ between its versions and build options
SPELLINGS = re.compile(
    r"_?_?(finite|f?x?stat|lstat|isinff?|isnanf?|bsearch|fstatat)(64)?|__[fl]?xstat(64)?|(__isoc\d+_)?(sscanf|strtou?ll?)"
    r"|__\w+_chk|__stack_chk_(fail|guard)|__tls_get_addr|strpbrk|(__)?sysconf|_init|_fini"
)
C_LIBRARY = re.compile(r"(libc|libm|libdl|librt|libpthread|libgcc_s|ld-linux-[\w-]+)\.so\.\d+")

problems = []


def problem(text):
    problems.append(text)
    print(f"✗ {text}", file=sys.stderr)


def compare_source(archive, tree):
    """XZ's backdoor was in a file that only its release archive had."""
    count = 0
    with tarfile.open(archive) as files:
        for member in files:
            name = member.name.partition("/")[2]
            if member.isdir() or PACKAGING.fullmatch(name):
                continue
            count += 1
            original = tree / name
            if not member.isfile():
                problem(f"{name} in awscrt's source archive isn't a regular file")
            elif original.is_symlink():
                # It's packaged from a checkout that has links as files with the target's path
                if files.extractfile(member).read() != str(original.readlink()).encode():
                    problem(f"{name} in awscrt's source archive isn't the link that git has")
            elif not original.is_file():
                problem(f"{name} is only in awscrt's source archive, not in git")
            else:
                ours, theirs = files.extractfile(member).read(), original.read_bytes()
                if name == "awscrt/__init__.py":
                    ours, theirs = VERSION.sub(b"", ours), VERSION.sub(b"", theirs)
                if ours != theirs:
                    problem(f"{name} in awscrt's source archive differs from git")
    return count


def read(library, *options):
    return subprocess.run(["readelf", "-W", *options, library], check=True, capture_output=True, text=True).stdout


def symbols(library):
    """The functions a library takes from others, and the ones it offers."""
    imports, exports = set(), set()
    for line in read(library, "--dyn-syms").splitlines():
        fields = line.split()
        if len(fields) >= 8 and fields[0].rstrip(":").isdigit():
            name = fields[7].split("@")[0]
            (imports if fields[6] == "UND" else exports).add(name)
    return tuple({name for name in names if not SPELLINGS.fullmatch(name)} for names in (imports, exports))


def compare_library(ours, signed):
    name = ours.name
    if "IFUNC" in read(ours, "--syms") or "IRELATIV" in read(ours, "--relocs"):
        problem(f"{name} picks functions at load time (IFUNC), the way XZ's backdoor hooked into sshd")
    dynamic = read(ours, "--dynamic")
    for needed in re.findall(r"\(NEEDED\).*\[(.*)\]", dynamic):
        if not C_LIBRARY.fullmatch(needed):
            problem(f"{name} needs {needed}")
    for path in re.findall(r"\((?:RPATH|RUNPATH)\).*\[(.*)\]", dynamic):
        if any(not part.startswith("/nix/store/") for part in path.split(":")):
            problem(f"{name} looks for libraries in {path}")
    if "TEXTREL" in dynamic:
        problem(f"{name} changes its own code when it's loaded")
    if re.search(r"GNU_STACK.* RWE ", read(ours, "--segments")):
        problem(f"{name} has an executable stack")
    for kind, mine, theirs in zip(("takes", "offers"), symbols(ours), symbols(signed), strict=True):
        if mine - theirs:
            problem(f"{name} {kind} functions that AWS' signed build doesn't: {', '.join(sorted(mine - theirs))}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("installer", "awscrt-archive", "awscrt-tree"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--library", type=Path, action="append", required=True)
    args = parser.parse_args()

    count = compare_source(args.awscrt_archive, args.awscrt_tree)
    compared = []
    with zipfile.ZipFile(args.installer) as installer, tempfile.TemporaryDirectory() as temporary:
        signed = {name.rpartition("/")[2].split(".")[0]: name for name in installer.namelist() if name.endswith(".so")}
        for package in args.library:
            for library in sorted(path for path in package.rglob("*") if path.is_file()):
                with library.open("rb") as file:
                    if file.read(4) != b"\x7fELF":
                        continue
                module = library.name.split(".")[0]
                if module not in signed:
                    problem(f"{library.name} isn't in the installer AWS signed")
                    continue
                theirs = Path(temporary, library.name)
                theirs.write_bytes(installer.read(signed[module]))
                compare_library(library, theirs)
                compared.append(library.name)
    if problems:
        sys.exit(1)
    print(f"✓ awscrt's source archive has the same {count} files as git")
    print(f"✓ {' and '.join(compared)} take and offer the same functions as the builds AWS signed")


main()
