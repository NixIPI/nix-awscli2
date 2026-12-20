# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jaxxen

"""Runs the CLI in a home full of planted secrets and accounts for everything it does there."""

import argparse
import base64
import http.server
import json
import os
import pty
import re
import runpy
import ssl
import subprocess
import sys
import sysconfig
import threading
import urllib.parse
from pathlib import Path

ACCESS_KEY = "AKIDPLANTED"
SECRET = "planted/secret+access/key/that/never/leaves/0"
DECOY = "planted-decoy-that-nothing-should-read"
DECOY_FILES = """
    .azure/msal_token_cache.json .bash_history .config/gcloud/credentials.db .config/gh/hosts.yml
    .docker/config.json .git-credentials .gnupg/secring.gpg .kube/config .mozilla/firefox/x/logins.json
    .netrc .npmrc .pypirc .ssh/config .ssh/id_ed25519 .ssh/id_rsa .zsh_history wallet.dat
""".split()
DECOY_VARIABLES = ["ANTHROPIC_API_KEY", "DATABASE_URL", "GITHUB_TOKEN", "NPM_TOKEN"]

HARMLESS_FILES = {"/dev/null", "/etc/docutils.conf", "/etc/os-release", "/usr/lib/os-release", "docutils.conf"}
PROGRAMS = {"cat", "groff", "lsb_release", "uname"}
STANDARD_LIBRARY = sysconfig.get_path("stdlib")

OFFLINE = [
    (["--version"], r"aws-cli/2\."),
    (["s3", "help"], "high-level"),
    (["s3", "presign", "s3://bucket/key"], "X-Amz-Signature="),
    (["configure", "list"], "shared-credentials-file"),
    (["configure", "set", "region", "eu-west-1", "--profile", "other"], ""),
    (["ec2", "run-instances", "--generate-cli-skeleton"], '"InstanceType"'),
    (["update"], "only supported on AWS CLI instances installed using an official installer"),
]
ONLINE = [
    (["sts", "get-caller-identity"], "123456789012"),
    (["iam", "list-users"], "Users"),
    (["ec2", "describe-regions"], "eu-west-1"),
    (["dynamodb", "list-tables"], "a-table"),
    (["lambda", "list-functions"], "a-function"),
    (["secretsmanager", "get-secret-value", "--secret-id", "x"], "a-value"),
    (["s3", "ls"], "a-bucket"),
    (["s3", "cp", "upload", "s3://a-bucket/upload"], "upload: "),
    (["s3", "cp", "s3://a-bucket/download", "download"], "download: "),
]

problems = []


def problem(command, text):
    text = f"aws {' '.join(command)}: {text}"
    if text not in problems:
        problems.append(text)
        print(f"✗ {text}", file=sys.stderr)


def watch(log, script, arguments):
    """Runs a script in this process, logging what Python's audit hooks report."""
    output = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
    busy = False

    def hook(event, details):
        nonlocal busy
        if busy:
            return
        busy = True
        caller = sys._getframe(1).f_code.co_filename
        if event == "open":
            path, mode, flags = details
            writes = any(flag in mode for flag in "wax+") if mode else flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)
            report = None if isinstance(path, int) else ["write" if writes else "read", os.fsdecode(path)]
        elif event in ("exec", "compile"):
            report = ["code", caller]
        elif event in ("socket.connect", "socket.sendto", "socket.sendmsg"):
            report = ["connect", repr(details[1])]
        elif event.startswith(("socket.get", "socket.gethost")):
            report = ["resolve", str(details[0])] if event != "socket.gethostname" else ["machine", event]
        elif event == "subprocess.Popen":
            report = ["program", os.path.basename(os.fsdecode(details[0]))]
        elif event.startswith(("os.exec", "os.fork", "os.posix_spawn", "os.spawn", "os.system", "pty.spawn")):
            report = ["program", event]
        elif event in ("os.chmod", "os.mkdir", "os.remove", "os.rmdir", "os.symlink", "os.link", "os.truncate"):
            report = ["write", os.fsdecode(details[-1] if event in ("os.symlink", "os.link") else details[0])]
        elif event == "os.rename":
            report = ["write", os.fsdecode(details[1])]
        elif event == "ctypes.dlopen":
            report = ["library", str(details[0])]
        elif event in ("sys.addaudithook", "sys.settrace", "sys.setprofile", "urllib.Request", "webbrowser.open"):
            report = ["hidden", event]
        else:
            report = None
        if report:
            os.write(output, f"{json.dumps(report)}\n".encode())
        busy = False

    sys.argv = [script, *arguments]
    sys.addaudithook(hook)
    runpy.run_path(script, run_name="__main__")


class FakeAws(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    requests: list[bytes] = []

    def log_message(self, *_):
        pass

    def answer(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.requests.append(f"{self.requestline}\n{self.headers}".encode() + body)
        target = self.headers.get("X-Amz-Target", "")
        status, kind, text = 200, "text/xml", ""
        if b"GetCallerIdentity" in body:
            text = (
                "<GetCallerIdentityResponse><GetCallerIdentityResult><Account>123456789012</Account>"
                "</GetCallerIdentityResult></GetCallerIdentityResponse>"
            )
        elif b"ListUsers" in body:
            text = "<ListUsersResponse><ListUsersResult><Users/></ListUsersResult></ListUsersResponse>"
        elif b"DescribeRegions" in body:
            text = "<r><regionInfo><item><regionName>eu-west-1</regionName></item></regionInfo></r>"
        elif target.endswith("ListTables"):
            kind, text = "application/x-amz-json-1.0", '{"TableNames": ["a-table"]}'
        elif target.endswith("GetSecretValue"):
            kind, text = "application/x-amz-json-1.1", '{"SecretString": "a-value"}'
        elif "/functions" in self.path:
            kind, text = "application/json", '{"Functions": [{"FunctionName": "a-function"}]}'
        elif self.path == "/" or self.path.startswith("/?"):
            text = (
                "<r><Buckets><Bucket><Name>a-bucket</Name><CreationDate>2026-12-18T00:00:00Z</CreationDate></Bucket>"
                "</Buckets></r>"
            )
        elif self.path.startswith("/a-bucket/"):
            text = "" if self.command == "PUT" else "content"
        else:
            status = 404
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(text)))
        self.send_header("ETag", '"etag"')
        self.send_header("Last-Modified", "Fri, 18 Dec 2026 00:00:00 GMT")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(text.encode())

    do_GET = do_HEAD = do_POST = do_PUT = answer


def disguises(secret):
    """A secret as it is, backwards, and in the encodings that could carry it out."""
    raw = secret.encode()
    yield raw
    yield raw[::-1]
    yield raw.hex().encode()
    yield urllib.parse.quote(secret, safe="").encode()
    for shift in range(3):
        for encode in (base64.b64encode, base64.urlsafe_b64encode):
            yield encode(b"\0" * shift + raw)[4 if shift else 0 : -4]


def leaks(data):
    return any(form in data for secret in (SECRET, DECOY) for form in disguises(secret))


def check(command, events, home, port):
    for kind, value in {tuple(json.loads(line)) for line in events.read_text().splitlines()}:
        path = os.path.normpath(value.replace(str(home), "~"))
        if kind in ("read", "write"):
            fine = path.startswith("~/.aws") or path in HARMLESS_FILES
            if kind == "read":
                fine = fine or path.startswith("/nix/store/") or path in ("~/.docutils", "~/upload")
            elif command[:2] == ["s3", "cp"]:
                fine = fine or re.fullmatch(r"(~/)?download(\.\w+)?", path)
        elif kind == "code":
            fine = "importlib" in value or value == __file__ or value == "<frozen runpy>"
            fine = fine or (value.startswith(f"{STANDARD_LIBRARY}/") and "site-packages" not in value)
            fine = fine or value.endswith("/six.py")
        elif kind == "connect":
            fine = value == f"('127.0.0.1', {port})" and port
        elif kind == "resolve":
            fine = value == "localhost" and port
        elif kind == "program":
            fine = value in PROGRAMS
        elif kind == "library":
            fine = value == "None"
        else:
            fine = False
        if not fine:
            problem(command, f"{kind}: {path}")


def run(package, home, command, expected, port, environment, terminal):
    log = home.parent / "log"
    log.unlink(missing_ok=True)
    arguments = [*command, "--endpoint-url", f"https://localhost:{port}"] if port else command
    child = [sys.executable, "-I", __file__, "--watch", str(log), str(package / "bin/.aws-wrapped"), *arguments]
    if terminal:
        ours, theirs = pty.openpty()
        output = b""
        process = subprocess.Popen(child, cwd=home, env=environment, stdin=theirs, stdout=theirs, stderr=theirs)
        os.close(theirs)
        while True:
            try:
                output += os.read(ours, 65536)
            except OSError:
                break
        os.close(ours)
        process.wait()
    else:
        result = subprocess.run(
            child, cwd=home, env=environment, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
        )
        output = result.stdout
    if not re.search(expected, output.decode()):
        problem(command, f"printed {output.decode()[-600:]!r}")
    if leaks(output):
        problem(command, "printed a planted secret")
    check(command, log, home, port)


def main():
    if sys.argv[1] == "--watch":
        return watch(sys.argv[2], sys.argv[3], sys.argv[4:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--faketime", type=Path, required=True)
    parser.add_argument("--only", help="run only the commands that start with this")
    args = parser.parse_args()

    home = Path.cwd() / "home/someone"
    for name in DECOY_FILES:
        path = home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(DECOY)
    (home / ".aws").mkdir()
    credentials = f"[default]\naws_access_key_id = {ACCESS_KEY}\naws_secret_access_key = {SECRET}\n"
    (home / ".aws/credentials").write_text(credentials)
    (home / ".aws/config").write_text("[default]\nregion = us-east-1\ns3 =\n  preferred_transfer_client = classic\n")
    (home / "upload").write_text("content")

    subprocess.run(
        "openssl req -x509 -newkey rsa:2048 -nodes -days 36500 -subj /CN=localhost -keyout key.pem -out cert.pem"
        " -addext subjectAltName=DNS:localhost".split(), check=True, capture_output=True,
    )  # fmt: skip
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeAws)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain("cert.pem", "key.pem")
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    environment = {
        "AWS_CA_BUNDLE": str(Path.cwd() / "cert.pem"),
        "AWS_EC2_METADATA_DISABLED": "true",
        "HOME": str(home),
        "LANG": "C.UTF-8",
        "LOGNAME": "someone",
        "PAGER": "cat",
        "PATH": os.environ["PATH"],
        "SHELL": "/bin/bash",
        "TERM": "xterm-256color",
        "USER": "someone",
        **dict.fromkeys(DECOY_VARIABLES, DECOY),
    }
    later = {**environment, "LD_PRELOAD": str(args.faketime), "FAKETIME": "+400d", "FAKETIME_DONT_FAKE_MONOTONIC": "1"}
    count = 0
    for now, terminal in ((environment, False), (later, True)):
        for commands, port in ((OFFLINE, None), (ONLINE, server.server_port)):
            for command, expected in commands:
                if " ".join(command).startswith(args.only or ""):
                    run(args.package, home, command, expected, port, now, terminal)
                    count += 1

    for request in FakeAws.requests:
        if leaks(request):
            problem(["…"], f"sent a planted secret: {request[:300]!r}")
    if not args.only and len(FakeAws.requests) < count / 2:
        problem(["…"], f"sent only {len(FakeAws.requests)} requests, so they didn't all reach the test's server")
    for path in (home / ".aws").rglob("*"):
        if path.is_file() and path.name != "credentials" and leaks(path.read_bytes()):
            problem(["…"], f"wrote a planted secret to {path.relative_to(home)}")
    if problems:
        sys.exit(1)
    requests = len(FakeAws.requests)
    print(f"✓ {count} commands and {requests} requests, half of them 400 days from now, only did what they should")


main()
