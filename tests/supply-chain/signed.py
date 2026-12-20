# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jaxxen

"""Checks that the package holds the code in the installer AWS signed, and nothing else.

signed.py --reads INSTALLER          whether this Python can read the installer's modules
signed.py --bytecode PACKAGE...      checks that the compiled modules are their source's
signed.py --installer INSTALLER ...  checks the package against the installer
"""

import argparse
import base64
import importlib.util
import json
import marshal
import re
import sqlite3
import struct
import subprocess
import sys
import tempfile
import types
import zipfile
import zlib
from pathlib import Path

# The AWS CLI Team's key. AWS publishes it in the CLI's installation guide:
# https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html
FINGERPRINT = "FB5DB77FD5C118B80511ADA8A6310ACC4672475C"

DIST = "aws/dist/"
# https://pyinstaller.org/en/stable/advanced-topics.html#carchive
COOKIE = struct.Struct("!8sIIII64s")
ENTRY = struct.Struct("!IIIIBc")
MODULE, PACKAGE = 0, 1
CODE_FIELDS = [
    field for field in dir(types.CodeType)
    if field.startswith("co_") and field not in ("co_filename", "co_consts", "co_lnotab", "co_lines",
                                                 "co_positions", "co_branches")
]  # fmt: skip

AROUND = {
    "bin/.aws-wrapped",
    "bin/.aws_completer-wrapped",
    "bin/aws",
    "bin/aws_bash_completer",
    "bin/aws_completer",
    "bin/aws_zsh_completer.sh",
    "share/bash-completion/completions/aws.bash",
    "share/zsh/site-functions/_aws",
}

METADATA = {"INSTALLER", "LICENSE.txt", "METADATA", "RECORD", "WHEEL"}

# AWS builds dateutil from its source archive, which writes this module anew
GENERATED = {"dateutil._version"}

problems = []


def problem(text):
    problems.append(text)
    print(f"✗ {text}", file=sys.stderr)


def verify_signature(installer, signature, source):
    """The release carries AWS' current key, which only counts if it has the pinned fingerprint."""
    script = (source / "scripts/install-v2/install.sh").read_text()
    key = re.search(r"-----BEGIN PGP PUBLIC KEY BLOCK-----.*?-----END PGP PUBLIC KEY BLOCK-----", script, re.S)
    with tempfile.TemporaryDirectory() as home:
        gpg = ["gpg", "--homedir", home, "--batch", "--quiet", "--no-autostart", "--trust-model", "always"]
        subprocess.run([*gpg, "--import"], input=key[0].encode(), check=True, capture_output=True)
        packets = subprocess.run([*gpg, "--list-packets", signature], check=True, capture_output=True, text=True)
        made = re.search(r"created (\d+)", packets.stdout)[1]
        result = subprocess.run(
            [*gpg, "--faked-system-time", f"{made}!", "--status-fd", "1", "--verify", signature, installer],
            capture_output=True, text=True,
        )  # fmt: skip
    status = [line.split()[1:] for line in result.stdout.splitlines() if line.startswith("[GNUPG:] ")]
    good = any(line[0] == "GOODSIG" for line in status)
    if not good or not any(line[0] == "VALIDSIG" and line[-1] == FINGERPRINT for line in status):
        sys.exit(f"✗ the installer doesn't carry a good signature from AWS' key {FINGERPRINT}")


def entries(data):
    """What PyInstaller put into an executable."""
    at = data.rindex(b"MEI\014\013\012\013\016")
    _, length, toc_at, toc_length, _, _ = COOKIE.unpack_from(data, at)
    start = at + COOKIE.size - length
    position, end = start + toc_at, start + toc_at + toc_length
    while position < end:
        size, offset, stored, _, compressed, kind = ENTRY.unpack_from(data, position)
        name = data[position + ENTRY.size : position + size].rstrip(b"\0").decode()
        content = data[start + offset : start + offset + stored]
        yield name, kind, zlib.decompress(content) if compressed else content
        position += size


def reads(installer):
    executable = zipfile.ZipFile(installer).read(f"{DIST}aws")
    return any(content[4:8] == importlib.util.MAGIC_NUMBER for _, kind, content in entries(executable) if kind == b"z")


def read_executable(data):
    """Its scripts and modules, as code objects."""
    scripts, modules = {}, {}
    for name, kind, content in entries(data):
        if kind == b"s":
            scripts[name] = marshal.loads(content)
        elif kind == b"z":
            (index,) = struct.unpack("!i", content[8:12])
            for module, (item, where, stored) in dict(marshal.loads(content[index:])).items():
                if item in (MODULE, PACKAGE):
                    modules[module] = marshal.loads(zlib.decompress(content[where : where + stored]))
    return scripts, modules


def shape(value):
    """Everything about a compiled constant or code object but the path it was compiled from."""
    if isinstance(value, types.CodeType):
        return [shape(constant) for constant in value.co_consts], [getattr(value, f) for f in CODE_FIELDS]
    if isinstance(value, tuple):
        return [shape(item) for item in value]
    if isinstance(value, frozenset):
        return sorted(repr(shape(item)) for item in value)
    return type(value).__name__, repr(value)


def compiled(text, optimize=0):
    return shape(compile(text, "", "exec", dont_inherit=True, optimize=optimize))


def module_name(path, root):
    parts = path.relative_to(root).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def check_bytecode(package):
    """Python runs a module's bytecode, so it has to be what its source compiles to."""
    count = 0
    for path in package.rglob("*.pyc"):
        count += 1
        source = Path(importlib.util.source_from_cache(str(path)))
        optimize = re.search(r"\.opt-(\d)\.pyc$", path.name)
        if not source.exists():
            problem(f"{path} has no source")
        elif shape(marshal.loads(path.read_bytes()[16:])) != compiled(
            source.read_bytes(), int(optimize[1]) if optimize else 0
        ):
            problem(f"{path} isn't compiled from its source")
    return count


def check_modules(root, signed, replaced):
    """Each module under root that AWS signed is the one it signed."""
    ours = {module_name(path, root): path for path in root.rglob("*.py")}
    for name in sorted(ours.keys() & signed.keys() - GENERATED):
        if shape(signed[name]) != compiled(replaced.get(name, ours[name].read_bytes())):
            problem(f"{name} isn't the module AWS signed")
    return set(ours)


def check_index(ours, signed):
    """The completion index is generated, so its rows have to match rather than its bytes."""

    def contents(path):
        database = sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)
        schema = sorted(database.execute("SELECT type, name, sql FROM sqlite_master"))
        tables = [name for kind, name, _ in schema if kind == "table"]
        return schema, {table: sorted(map(repr, database.execute(f"SELECT * FROM {table}"))) for table in tables}

    if contents(ours) != contents(signed):
        problem("the completion index isn't the one AWS signed")


def main():
    if sys.argv[1] == "--reads":
        sys.exit(not reads(sys.argv[2]))
    if sys.argv[1] == "--bytecode":
        count = sum(check_bytecode(Path(package)) for package in sys.argv[2:])
        if problems or not count:
            sys.exit(f"{len(problems)} of {count} compiled modules aren't their source's")
        print(f"✓ all {count} compiled modules are their source's")
        return
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("installer", "signature", "source", "package", "system-ca", "certificates", "pins"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--library", type=Path, action="append", default=[])
    args = parser.parse_args()

    verify_signature(args.installer, args.signature, args.source)
    archive = zipfile.ZipFile(args.installer)
    scripts, modules = {}, {}
    for executable in ("aws", "aws_completer"):
        its_scripts, its_modules = read_executable(archive.read(f"{DIST}{executable}"))
        scripts |= its_scripts
        if modules and modules.keys() != its_modules.keys():
            problem("AWS' two executables hold different modules")
        modules |= its_modules

    (root,) = args.package.glob("lib/python3.*/site-packages")
    pins = json.loads(args.pins.read_text())
    version = pins["version"]
    installed = {path.name for path in root.iterdir()}
    if installed != {"awscli", f"awscli-{version}.dist-info"}:
        problem(f"site-packages holds {sorted(installed)}")
    for path in (root / f"awscli-{version}.dist-info").rglob("*"):
        if path.is_file() and path.name not in METADATA:
            problem(f"the package's metadata holds {path.name}")

    # httpsession.py is the one module the package changes: it appends system-ca.py
    http = "awscli.botocore.httpsession"
    original = (args.source / "awscli/botocore/httpsession.py").read_bytes()
    if (root / "awscli/botocore/httpsession.py").read_bytes() != original + args.system_ca.read_bytes():
        problem(f"{http} has changes besides system-ca.py")
    ours = check_modules(root, modules, {http: original})
    signed = {name for name in modules if name.split(".")[0] == "awscli"}
    for name in sorted(ours ^ signed):
        problem(f"{name} is only in {'the package' if name in ours else 'the installer AWS signed'}")

    locked = (args.source / "requirements/download-deps/system-sandbox-lock.txt").read_text()
    for name, pin in pins["libraries"].items():
        if base64.b64decode(pin["hash"].removeprefix("sha256-")).hex() not in locked:
            problem(f"{name} {pin['version']} isn't in the release's lock file")
    libraries = set()
    for library in args.library:
        (site,) = library.glob("lib/python3.*/site-packages")
        libraries |= check_modules(site, modules, {}) & modules.keys()
        for path in site.rglob("*"):
            name = str(path.relative_to(site))
            if path.suffix == ".pth":
                problem(f"{name} would run code whenever Python starts")
            elif path.suffix == ".so" or ".dist-info" in name or not path.is_file():
                continue
            elif DIST + name in archive.NameToInfo and path.read_bytes() != archive.read(DIST + name):
                problem(f"{name} isn't the file AWS signed")

    # What isn't Python: the installer has all of it but the inputs of the completion index
    files = {str(path.relative_to(root)): path for path in (root / "awscli").rglob("*") if path.is_file()}
    data = {name for name in files if not name.endswith((".py", ".pyc"))}
    expected = {name.removeprefix(DIST) for name in archive.namelist() if name.startswith(f"{DIST}awscli/")}
    expected = {name for name in expected if not name.endswith("/")}
    for name in sorted(data ^ expected):
        if not re.fullmatch(r"awscli/botocore/data/[^/]+/[^/]+/completions-1(\.sdk-extras)?\.json", name):
            problem(f"{name} is only in {'the package' if name in data else 'the installer AWS signed'}")
    if files["awscli/botocore/cacert.pem"].read_bytes() != args.certificates.read_bytes():
        problem("the CLI trusts other certificate authorities than nixpkgs' cacert")
    ignored = {"awscli/botocore/cacert.pem", "awscli/data/ac.index", "awscli/data/metadata.json"}
    for name in sorted((data & expected) - ignored):
        if files[name].read_bytes() != archive.read(DIST + name):
            problem(f"{name} isn't the file AWS signed")
    if json.loads(files["awscli/data/metadata.json"].read_text()) != {"distribution_source": "source"}:
        problem("awscli/data/metadata.json says more than where the CLI came from")
    with tempfile.NamedTemporaryFile() as index:
        index.write(archive.read(f"{DIST}awscli/data/ac.index"))
        index.flush()
        check_index(files["awscli/data/ac.index"], index.name)

    around = {str(path.relative_to(args.package)) for path in args.package.rglob("*") if not path.is_dir()}
    around = {name for name in around if not name.startswith(f"{root.relative_to(args.package)}/")}
    if around != AROUND:
        problem(f"outside site-packages, the package differs in {sorted(around ^ AROUND)}")
    for name in ("aws_bash_completer", "aws_zsh_completer.sh"):
        if (args.package / "bin" / name).read_bytes() != (args.source / "bin" / name).read_bytes():
            problem(f"bin/{name} isn't the release's")

    # nixpkgs adds a shebang and one line to each script
    for name in ("aws", "aws_completer"):
        script = (args.source / "bin" / name).read_text()
        if shape(scripts[name]) != compiled(script):
            problem(f"bin/{name} isn't the script AWS signed")
        lines = (args.package / f"bin/.{name}-wrapped").read_text().splitlines()
        extra = [line for line in lines[1:] if line not in script.splitlines()]
        kept = [line for line in lines[1:] if line not in extra]
        if kept != script.splitlines()[1:] or len(extra) != 1 or not extra[0].startswith("import sys;import site;"):
            problem(f"bin/{name} has changes besides nixpkgs' wrapper")

    if problems:
        sys.exit(f"{len(problems)} differences from the {version} installer AWS signed")
    print(
        f"✓ the installer AWS signed for {version} has the same {len(ours)} modules of the CLI, "
        f"{len(libraries)} modules of its libraries and {len(data & expected)} other files"
    )


main()
