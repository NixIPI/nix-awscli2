# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jaxxen

"""Runs the scripts of .github/workflows/update.yml against a stand-in for GitHub and AWS."""

import base64
import email.utils
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BOT = "github-actions[bot]"
BASE = "b" * 40
HOUR = 60 * 60
NOW = int(time.time())


class NotFound(Exception):
    pass


def digest(data):
    return hashlib.sha1(json.dumps(data, sort_keys=True).encode()).hexdigest()


def ancestors(commits, sha):
    """The commit itself, and everything it builds on."""
    found, waiting = set(), [sha]
    while waiting:
        commit = waiting.pop()
        if commit not in found:
            found.add(commit)
            waiting += commits[commit]["parents"]
    return found


def github(state, method, path, fields):
    """The parts of GitHub's REST API that the scripts use."""
    path, _, query = path.partition("?")
    refs, commits, pulls, trees = state["refs"], state["commits"], state["pulls"], state["trees"]
    if path.startswith("repos/nixos/nixpkgs/compare/"):
        return {"status": state["nixpkgs"]}
    path = path.removeprefix("repos/o/r/")
    if match := re.fullmatch(r"git/refs?/heads/(.*)", path):
        name = match[1]
        if name not in refs:
            raise NotFound
        if method == "GET":
            return {"object": {"sha": refs[name]}}
        if method == "DELETE":
            del refs[name]
            for pull in pulls.values():
                if pull["head"] == name and pull["state"] == "open":
                    pull["state"] = "closed"
            return {}
        if fields["force"] is not True and refs[name] not in ancestors(commits, fields["sha"]):
            sys.exit("Update is not a fast forward (HTTP 422)")
        refs[name] = fields["sha"]
        for pull in pulls.values():
            if pull["base"] == name and refs.get(pull["head"]) in ancestors(commits, refs[name]):
                pull["state"], pull["merged"] = "closed", True
        return {}
    if path == "git/refs":
        name = fields["ref"].removeprefix("refs/heads/")
        assert name not in refs, "Reference already exists (HTTP 422)"
        refs[name] = fields["sha"]
        return {}
    if path == "git/trees":
        (item,) = fields["tree"]
        files = {**trees[fields["base_tree"]], item["path"]: [item["mode"], item["content"]]}
        trees[digest(files)] = files
        return {"sha": digest(files)}
    if match := re.fullmatch(r"git/trees/(.*)", path):
        assert query == "recursive=1"
        files = trees[commits[refs.get(match[1], match[1])]["tree"]]
        entries = [{"path": name, "mode": mode, "sha": digest(text)} for name, (mode, text) in files.items()]
        return {"truncated": False, "tree": [{**entry, "type": "blob"} for entry in entries]}
    if path == "git/commits":
        assert fields.keys() == {"message", "tree", "parents"}, "GitHub only signs a commit without an author"
        sha = digest([len(commits), fields])
        commits[sha] = {**fields, "author": BOT, "signed": True}
        return {"sha": sha}
    if match := re.fullmatch(r"(git/)?commits/(.*)", path):
        sha = refs.get(match[2], match[2])
        if sha not in commits:
            raise NotFound
        commit, tree = commits[sha], {"sha": commits[sha]["tree"]}
        return {
            "sha": sha,
            "tree": tree,
            "commit": {"tree": tree, "verification": {"verified": commit["signed"]}},
            "parents": [{"sha": parent} for parent in commit["parents"]],
            "author": {"login": commit["author"]},
        }
    if path == "pulls" and method == "GET":
        head = re.search(r"head=o:([^&]*)", query)[1]
        return [{"number": int(n)} for n, pull in pulls.items() if pull["head"] == head and pull["state"] == "open"]
    if path == "pulls":
        assert {fields["head"], fields["base"]} <= refs.keys()
        number = len(pulls) + 1
        pulls[str(number)] = {**fields, "state": "open", "merged": False}
        return {"number": number}
    if match := re.fullmatch(r"pulls/(\d+)", path):
        pulls[match[1]].update(fields)
        return {"merged": pulls[match[1]]["merged"]}
    if match := re.fullmatch(r"statuses/(.*)", path):
        state["statuses"][match[1]] = fields["state"]
        return {}
    if match := re.fullmatch(r"contents/(.*)", path):
        ref = query.removeprefix("ref=")
        if refs.get(ref, ref) not in commits:
            raise NotFound
        return trees[commits[refs.get(ref, ref)]["tree"]][match[1]][1]
    if match := re.fullmatch(r"compare/(.*)\.\.\.(.*)", path):
        base, head = (refs.get(name, name) for name in match.groups())
        ahead, behind = base in ancestors(commits, head), head in ancestors(commits, base)
        return {"status": {(1, 1): "identical", (1, 0): "ahead", (0, 1): "behind"}.get((ahead, behind), "diverged")}
    if match := re.fullmatch(r"actions/workflows/(.*)/dispatches", path):
        if not state["dispatches"]:
            raise NotFound
        state["started"].append([match[1], fields["ref"]])
        return {}
    if path.startswith("actions/workflows/update.yml/runs"):
        return {"workflow_runs": state["runs"]}
    if match := re.fullmatch(r"actions/runs/(\d+)/jobs", path):
        return {"jobs": [{"name": name} for name in state["jobs"][match[1]]]}
    sys.exit(f"The stand-in for GitHub doesn't know {method} {path}")


def gh(state, arguments):
    """`gh api`."""
    assert arguments.pop(0) == "api"
    method, path, fields, filter_, silent = None, None, {}, None, False
    while arguments:
        argument = arguments.pop(0)
        if argument == "-X":
            method = arguments.pop(0)
        elif argument in ("-f", "-F"):
            key, _, value = arguments.pop(0).partition("=")
            fields[key] = json.loads(value) if argument == "-F" else value
        elif argument == "--input":
            assert arguments.pop(0) == "-"
            fields = json.load(sys.stdin)
        elif argument == "--jq":
            filter_ = arguments.pop(0)
        elif argument == "-H":
            arguments.pop(0)
        elif argument == "--silent":
            silent = True
        else:
            assert path is None and not argument.startswith("-"), argument
            path = argument
    try:
        answer = github(state, method or ("POST" if fields else "GET"), path, fields)
    except NotFound:
        if not silent:
            print('{"message":"Not Found","status":"404"}')  # the real one puts this where the answer would be
        sys.exit("gh: Not Found (HTTP 404)")
    if silent:
        return
    if isinstance(answer, str):
        sys.stdout.write(answer)
    else:
        subprocess.run(["jq", "-r", filter_ or "."], input=json.dumps(answer), text=True, check=True)


def curl(state, arguments):
    """Whether, and since when, AWS' download server has an installer's signature."""
    release = re.fullmatch(
        r"https://awscli\.amazonaws\.com/awscli-exe-linux-(x86_64|aarch64)-(.*)\.zip\.sig", arguments[-1]
    )[2]
    if state["down"]:
        sys.stdout.write("503 ")
    elif (age := state["releases"].get(release)) is None:
        sys.stdout.write("403 ")
    else:
        sys.stdout.write("200 " + email.utils.formatdate(time.time() - age * HOUR, usegmt=True))


def git(state, arguments):
    """The tags that upstream has, and when the last one that was fetched was made."""
    if arguments[0] == "ls-remote" and "--tags" in arguments:
        for release in state["releases"]:
            print(f"{digest(release)}\trefs/tags/{release}")
    elif arguments[0] == "ls-remote":
        print(f"{'c' * 40}\trefs/heads/nixos-unstable")
    elif arguments[0] == "-C" and arguments[2] == "log":
        print(int(time.time() - state["tagged"] * HOUR))


class Repository:
    def __init__(self, source, releases=None, latest=BASE, lock_age=1):
        self.directory = Path(tempfile.mkdtemp())
        self.pins = (source / "pins.nix").read_text()
        lock = json.loads((source / "flake.lock").read_text())
        lock["nodes"]["nixpkgs"]["locked"]["lastModified"] = NOW - lock_age * 24 * HOUR
        self.lock = json.dumps(lock, indent=2) + "\n"
        checkout = self.directory / "repository"
        (checkout / ".github").mkdir(parents=True)
        for script in [source / "update.sh", *(source / ".github").glob("*.sh")]:
            self.program(checkout / script.relative_to(source), script.read_text().partition("\n")[2])
        programs = self.directory / "programs"
        programs.mkdir()
        for name in ("gh", "curl", "git"):
            self.program(programs / name, f'exec {sys.executable} -I {Path(__file__).resolve()} {name} "$@"')
        self.program(programs / "sleep", ":")
        files = {"pins.nix": self.pins, "flake.lock": self.lock, "package.nix": "the package"}
        self.state = {
            "refs": {"main": BASE, **({"latest": latest} if latest else {})},
            "trees": {"tree": {name: ["100644", text] for name, text in files.items()}},
            "commits": {BASE: {"tree": "tree", "parents": [], "author": "someone", "signed": True}},
            "pulls": {},
            "statuses": {},
            "runs": [],
            "jobs": {},
            "nixpkgs": "ahead",
            "dispatches": True,
            "started": [],
            # How many hours ago AWS signed each release, or None
            "releases": {release(self.pins)[0]: 1000, **(releases or {})},
            "tagged": 1,
            "down": False,
        }

    @staticmethod
    def program(path, text):
        path.write_text(f"#!{shutil.which('bash')}\n{text}\n")
        path.chmod(0o755)

    def run(self, script, *arguments, **variables):
        state, output = self.directory / "state.json", self.directory / "output"
        state.write_text(json.dumps(self.state))
        output.write_text("")
        environment = {
            "PATH": f"{self.directory / 'programs'}:{os.environ['PATH']}",
            "STATE": str(state),
            "GITHUB_OUTPUT": str(output),
            "GITHUB_RUN_ID": "100",
            "RUNNER_TEMP": str(self.directory),
            "REPO": "o/r",
            "BASE": BASE,
            **variables,
        }
        files = self.state["trees"][self.state["commits"][environment["BASE"]]["tree"]]
        for name in ("pins.nix", "flake.lock"):
            (self.directory / "repository" / name).write_text(files[name][1])
        command = ["bash", f".github/{script}.sh", *arguments]
        result = subprocess.run(
            command, cwd=self.directory / "repository", env=environment, capture_output=True, text=True
        )
        self.state = json.loads(state.read_text())
        outputs = dict(line.split("=", 1) for line in output.read_text().splitlines())
        return result.returncode, outputs, result.stdout + result.stderr

    def look(self, wanted=""):
        code, outputs, log = self.run("look", WANTED=wanted)
        assert code == 0, log
        return outputs.get("target"), outputs.get("version")

    def propose(self, target="latest", text=None, title=None):
        text = next_pins(self.pins) if text is None else text
        if title is None:
            title = "flake: update nixpkgs" if target == "nixpkgs" else f"awscli2: update to {release(text)[0]}"
        file = base64.b64encode(text.encode()).decode()
        return self.run("propose", TARGET=target, TITLE=title, BODY="why", FILE=file)

    def land(self, outputs, result="success", target="latest"):
        number, sha = outputs["number"], outputs["sha"]
        return self.run("land", TARGET=target, RESULT=result, SHA=sha, PR=number, RUN="https://run")

    def commit(self, branch, parents=(BASE,), **files):
        """Somebody else's commit on a branch."""
        tree = {**self.state["trees"]["tree"], **{name: ["100644", text] for name, text in files.items()}}
        sha = digest([branch, files])
        self.state["trees"][sha] = tree
        self.state["commits"][sha] = {"tree": sha, "parents": [*parents], "author": "someone", "signed": True}
        self.state["refs"][branch] = sha
        return sha


def release(pins):
    return re.search(r'^  version = "(.*)";$', pins, re.M)[1], re.search(r'^  hash = "(.*)";$', pins, re.M)[1]


def after(pins, count=1):
    """A release that comes `count` after the one in `pins`."""
    major, minor, patch = release(pins)[0].split(".")
    return f"{major}.{minor}.{int(patch) + count}"


def next_pins(pins, count=1):
    version, hash_ = release(pins)
    previous = rf"\g<1>{version}\g<2>{hash_}\g<3>"
    new = re.sub(r'(  previous = \{\n    version = ").*(";\n    hash = ").*(";)', previous, pins)
    return new.replace(f'  version = "{version}";', f'  version = "{after(pins, count)}";', 1)


def next_lock(lock, **changes):
    lock = json.loads(lock)
    locked = lock["nodes"]["nixpkgs"]["locked"]
    locked.update({"rev": "c" * 40, "lastModified": locked["lastModified"] + 1, **changes})
    return json.dumps(lock, indent=2) + "\n"


def check(name, condition, log=""):
    if not condition:
        sys.exit(f"✗ {name}\n{log}")
    print(f"✓ {name}")


def test_wait(new):
    pins = new().pins
    now, *later = (after(pins, count) for count in range(4))

    def has(count, ages, **options):
        """A repository where latest has the release that comes `count` after main's."""
        repository = new(dict(zip(later, ages, strict=False)), **options)
        if count:
            repository.commit("latest", **{"pins.nix": next_pins(pins, count)})
        return repository

    check("nothing is due", has(0, []).look() == (None, None))
    check("latest gets a release at once", has(0, [0]).look() == ("latest", later[0]))
    check("main doesn't", has(1, [0]).look() == (None, None))
    check("nor in its 72nd hour", has(1, [71.9]).look() == (None, None))
    check("it does after that", has(1, [72.1]).look() == ("awscli2", later[0]))
    check("main gets the newest that has waited", has(3, [200, 90, 10]).look() == ("awscli2", later[1]))
    check("but not one that AWS replaced right away", has(2, [75, 70]).look() == (None, None))
    check("it waits for the one that replaced it", has(2, [85, 80]).look() == ("awscli2", later[1]))
    check("one that AWS replaced the next day is fine", has(2, [75, 51]).look() == ("awscli2", later[0]))
    check("a release waits again if AWS signs it again", has(1, [2]).look() == (None, None))

    check("latest goes back if AWS withdraws a release", has(2, [10, None]).look() == ("latest", later[0]))
    check("even to main's", has(1, [None]).look() == ("latest", now))
    repository = has(0, [])
    repository.state["releases"] = {after(pins, -1): 500, now: None}
    check("main's own being withdrawn is an update that fails", repository.look() == ("awscli2", after(pins, -1)))

    repository = has(0, [None])
    check("a release without a signature isn't due", repository.look() == (None, None))
    repository.state["tagged"] = 25
    check("until it's a day old, so that somebody notices", repository.look() == ("latest", later[0]))
    repository = has(0, [100])
    repository.state["down"] = True
    code, outputs, log = repository.run("look", WANTED="")
    check("nothing happens while AWS can't be reached", code != 0 and not outputs and "answered 503" in log, log)


def test_look(new):
    first = after(new().pins)

    def failed(*runs, **options):
        repository = new({first: 1}, **options)
        repository.state["runs"] = [
            {"id": number, "status": "completed", "conclusion": "failure", "head_sha": head}
            for number, head in enumerate(runs, 1)
        ]
        names = ["look", f"update latest to {first}"]
        repository.state["jobs"] = {str(number): names for number in range(1, len(runs) + 1)}
        return repository

    check("latest comes before main", new({first: 100}, lock_age=9).look()[0] == "latest")
    check("nixpkgs waits a week", new(lock_age=6).look()[0] is None and new(lock_age=8).look()[0] == "nixpkgs")
    check("latest is made if there's none", new(latest=None).look() == ("latest", after(new().pins, 0)))
    repository = new()
    repository.commit("latest", **{"package.nix": "an older package"})
    check("latest catches up with main", repository.look() == ("latest", after(new().pins, 0)))

    check("one failure is tried again", failed(BASE).look()[0] == "latest")
    check("two failures wait", failed(BASE, BASE).look()[0] is None)
    check("nixpkgs doesn't wait for them", failed(BASE, BASE, lock_age=8).look()[0] == "nixpkgs")
    repository = failed(BASE, BASE)
    repository.state["releases"][after(new().pins, 2)] = 0
    check("a newer release doesn't either", repository.look() == ("latest", after(new().pins, 2)))
    check("nor do failures on an older main", failed("old", "old").look()[0] == "latest")
    check("nor does a run by hand", failed(BASE, BASE).look(wanted="latest")[0] == "latest")

    repository = new({first: 1})
    repository.state["runs"] = [{"id": 99, "status": "in_progress", "conclusion": None, "head_sha": BASE}]
    check("an earlier run goes first", repository.look()[0] is None)
    repository.state["runs"][0]["id"] = 101
    check("a later run doesn't", repository.look()[0] == "latest")
    repository.commit("main", **{"package.nix": "a newer package"})
    check("a run that main has left behind does nothing", repository.look()[0] is None)
    for target in ("latest", "awscli2", "nixpkgs"):
        repository = new()
        repository.state["refs"][f"{target}-update/auto"] = BASE
        check(f"a leftover pull request for {target} is looked at", repository.look() == (target, "newest"))


def test_updates(new):
    pins = new().pins
    first = after(pins)

    repository = new({first: 1})
    before = repository.commit("latest", **{"pins.nix": "an older release"})
    code, outputs, log = repository.propose()
    state = repository.state
    check("an update becomes a pull request", code == 0 and state["pulls"]["1"]["base"] == "latest", log)
    check("it's on top of both branches", state["commits"][outputs["sha"]]["parents"] == [BASE, before])
    _, again, _ = repository.propose()
    check("trying it again keeps its commit", again == outputs)
    check("and its pull request", [pull["state"] for pull in repository.state["pulls"].values()] == ["open"])
    code, _, log = repository.land(outputs)
    state = repository.state
    check("latest moves to the commit that was tested", state["refs"] == {"main": BASE, "latest": outputs["sha"]}, log)
    check("without losing what it had", code == 0 and before in ancestors(state["commits"], outputs["sha"]))
    check("its pull request is merged", state["pulls"]["1"]["merged"])
    check("its status is on the commit", state["statuses"] == {outputs["sha"]: "success"})
    check("the macos workflow has nothing to do with latest", state["started"] == [])
    check("then there's nothing to do", repository.look() == (None, None))
    code, outputs, log = repository.propose()
    check("proposing it once more does nothing", code == 0 and not outputs and len(state["pulls"]) == 1, log)

    repository.state["releases"][first] = 73
    check("main's turn comes", repository.look() == ("awscli2", first))
    _, outputs, _ = repository.propose("awscli2")
    code, _, log = repository.land(outputs, target="awscli2")
    state = repository.state
    check("main moves to a commit of its own", code == 0 and state["refs"]["main"] == outputs["sha"], log)
    check("which leaves out latest's history", state["commits"][outputs["sha"]]["parents"] == [BASE])
    check("and starts the macos workflow", state["started"] == [["macos.yml", "main"]])
    _, _, log = repository.run("look", WANTED="", BASE=outputs["sha"])
    check("and latest has nothing to catch up with", "Nothing to update" in log, log)

    repository = new({first: 1}, latest=None)
    _, outputs, _ = repository.propose()
    code, _, log = repository.land(outputs)
    check("the first update makes latest", code == 0 and repository.state["refs"]["latest"] == outputs["sha"], log)

    repository = new()
    before = repository.commit("latest", **{"package.nix": "an older package"})
    code, outputs, log = repository.propose(title="")
    state = repository.state
    caught_up = state["commits"][state["refs"]["latest"]]
    check("latest catches up without a release", code == 0 and not outputs and caught_up["tree"] == "tree", log)
    check("which keeps its history too", caught_up["parents"] == [BASE, before] and not state["pulls"])

    for target, branch in (("latest", "latest"), ("awscli2", "main")):
        repository = new({first: 100})
        _, outputs, _ = repository.propose(target)
        code, _, _ = repository.land(outputs, result="failure", target=target)
        still_open = repository.state["pulls"][outputs["number"]]["state"] == "open"
        check(f"a failed update of {branch} stays open", code == 1 and still_open)
        check(f"and {branch} stays as it is", repository.state["refs"][branch] == BASE)
        code, outputs, _ = repository.propose(target, title="")
        closed = all(pull["state"] == "closed" for pull in repository.state["pulls"].values())
        check("an unnecessary one is closed", code == 0 and not outputs and closed)

        repository = new({first: 100})
        _, outputs, _ = repository.propose(target)
        moved = repository.commit("main", **{"package.nix": "a newer package"})
        code, _, _ = repository.land(outputs, target=target)
        refs = repository.state["refs"]
        check("it waits if main moved", code == 0 and (refs["main"], refs["latest"]) == (moved, BASE))

    repository = new()
    code, outputs, log = repository.propose("nixpkgs", next_lock(repository.lock))
    landed, _, more = repository.land(outputs, target="nixpkgs")
    check("a nixpkgs update lands on main", (code, landed) == (0, 0), log + more)
    check("with only its own change", repository.state["refs"] == {"main": outputs["sha"], "latest": BASE})

    repository = new({first: 100})
    _, outputs, _ = repository.propose("awscli2")
    repository.state["dispatches"] = False
    code, _, log = repository.land(outputs, target="awscli2")
    moved = repository.state["refs"]["main"] == outputs["sha"]
    check("main doesn't wait for the macos workflow to start", code == 0 and moved and "didn't start" in log, log)


def test_macos(new):
    def run(repository, *arguments, sha=BASE):
        code, outputs, log = repository.run("macos", *arguments, BASE=sha)
        return code, outputs, repository.state["refs"].get("macos"), log

    repository = new()
    code, outputs, macos, log = run(repository, "due")
    check("macos is due if there's none", (code, outputs, macos) == (0, {"due": "true"}, None), log)
    check("and is made from main's commit", run(repository)[2] == BASE)
    code, outputs, _, log = run(repository, "due")
    check("the same commit isn't tested twice", code == 0 and not outputs and "already has" in log, log)

    newer = repository.commit("main", **{"package.nix": "a newer package"})
    check("a newer commit is due", run(repository, "due", sha=newer)[1] == {"due": "true"})
    newest = repository.commit("main", parents=[newer], **{"package.nix": "the newest package"})
    check("macos moves to it, even if main has moved on", run(repository, sha=newer)[2] == newer)
    check("and to the newest after that", run(repository, sha=newest)[2] == newest)
    code, outputs, macos, _ = run(repository, sha=newer)
    check("it never goes back", code == 0 and macos == newest and not run(repository, "due", sha=newer)[1])

    stranger = repository.commit("somebody's", **{"package.nix": "evil"})
    for arguments in ([], ["due"]):
        code, outputs, macos, log = run(repository, *arguments, sha=stranger)
        refused = code != 0 and not outputs and macos == newest and "isn't on main" in log
        check(f"refused: a commit that isn't on main {' '.join(arguments)}".strip(), refused, log)
    repository = new()
    changed = repository.commit("macos", **{"package.nix": "somebody's change"})
    newer = repository.commit("main", **{"package.nix": "a newer package"})
    code, _, macos, log = run(repository, sha=newer)
    check("macos is never rewritten", code != 0 and macos == changed and "not a fast forward" in log, log)


def test_attacks(new):
    pins, lock = new().pins, new().lock
    good = next_pins(pins)
    first, second = after(pins), after(pins, 2)
    hash_ = release(pins)[1]
    libraries = "\n  libraries = {\n"

    def refused(name, reason, target="latest", releases=None, **proposal):
        repository = new({first: 100} if releases is None else releases)
        code, outputs, log = repository.propose(target, **proposal)
        refs = repository.state["refs"]
        check(f"refused: {name}", code != 0 and not outputs and reason in log and len(refs) == 2, log)

    for name, text in {
        "code in pins.nix": good.replace(libraries, f"{libraries}    x = import ./evil.nix;\n"),
        "code in a string": good.replace(hash_, "${builtins.readFile ./x}"),
        "a library from somewhere else": good.replace("https://files.pythonhosted.org/", "https://example.net/", 1),
        "an older release": good.replace(f'  version = "{first}";', '  version = "2.0.0";', 1),
        "the same release": pins,
        "a changed header": "# evil\n" + good,
        "a release that says it's been reviewed": re.sub(
            r'(  previous = \{\n    version = ").*(";)', rf"\g<1>{first}\g<2>", good
        ),
    }.items():
        for target in ("latest", "awscli2"):
            refused(f"{name}, for {target}", "guard refuses", target, text=text)
    other = good.replace(f'  version = "{first}";', '  version = "3.0.0";', 1)
    refused("another major version", "guard refuses", text=other, title="awscli2: update to 2.0.0")
    refused("a title that isn't an update's", "isn't the title", title="an update\n\nCo-authored-by: Evil <e@v.il>")
    refused("main skipping the wait", "for long enough", "awscli2", {first: 71})
    refused("main taking a release AWS hasn't signed", "for long enough", "awscli2", {first: None})
    for name, text in {
        "nixpkgs from somebody else": next_lock(lock).replace('"nixos"', '"evil"'),
        "an older nixpkgs": next_lock(lock, lastModified=1),
        "something that isn't a revision": next_lock(lock, rev="main"),
    }.items():
        refused(name, "guard refuses", "nixpkgs", text=text)
    fork = new()
    fork.state["nixpkgs"] = "diverged"
    code, outputs, log = fork.propose("nixpkgs", next_lock(lock))
    check("refused: a commit from a fork of nixpkgs", code != 0 and not outputs and "isn't on" in log, log)

    def tampered(name, target, reason, files=None, releases=None, **changes):
        repository = new({first: 100, second: 10})
        repository.commit("latest", **{"pins.nix": "an older release"})
        _, outputs, _ = repository.propose(target)
        commit = repository.state["commits"][outputs["sha"]]
        if files:
            repository.state["trees"]["evil"] = {**repository.state["trees"][commit["tree"]], **files}
            commit["tree"] = "evil"
        commit.update(changes)
        repository.state["releases"].update(releases or {})
        refs = {**repository.state["refs"]}
        code, _, log = repository.land(outputs, target=target)
        stayed = all(repository.state["refs"][branch] == refs[branch] for branch in ("main", "latest"))
        check(f"not landed on {target}: {name}", code != 0 and stayed and reason in log, log)

    for target in ("latest", "awscli2"):
        for name, reason, files in (
            ("a commit that changes another file", "changes other files", {"package.nix": ["100644", "evil"]}),
            ("a commit that adds a file", "changes other files", {".github/workflows/e.yml": ["100644", "evil"]}),
            ("pins.nix as a link", "changes other files", {"pins.nix": ["120000", good]}),
            ("pins swapped after the proposal", "guard refuses", {"pins.nix": ["100644", good.replace(hash_, "x")]}),
        ):
            tampered(name, target, reason, files)
        tampered("somebody else's commit", target, "somebody else made it", author="evil")
        tampered("a commit GitHub didn't sign", target, "did not sign it", signed=False)
        tampered("a commit on top of something else", target, "on top of what is there", parents=[BASE, BASE])
    too_early = good.replace(f'  version = "{first}";', f'  version = "{second}";', 1)
    tampered("a release that's too new", "awscli2", "for long enough", {"pins.nix": ["100644", too_early]})
    tampered("a release AWS withdrew during the checks", "awscli2", "for long enough", releases={first: None})


if sys.argv[1] in ("gh", "curl", "git"):
    state_file = Path(os.environ["STATE"])
    state = json.loads(state_file.read_text())
    {"gh": gh, "curl": curl, "git": git}[sys.argv[1]](state, sys.argv[2:])
    state_file.write_text(json.dumps(state))
else:
    source = Path(sys.argv[1])
    for test in (test_wait, test_look, test_updates, test_macos, test_attacks):
        test(lambda *arguments, **options: Repository(source, *arguments, **options))
