# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jaxxen


def generated_code(source, name):
    # ruleid: runs-generated-code
    exec(source)
    # ruleid: runs-generated-code
    eval(name)
    # ruleid: runs-generated-code
    exec(compile(source, name, "exec"))
    # ruleid: runs-generated-code
    marshal.loads(source)
    # ruleid: runs-generated-code
    importlib.util.spec_from_file_location(name, source)
    # ok: runs-generated-code
    re.compile(source)
    # ruleid: unpickles
    pickle.loads(source)
    # ok: unpickles
    json.loads(source)


def imports(name):
    # ruleid: computes-an-import
    importlib.import_module(name)
    # ruleid: computes-an-import
    __import__("o" + name)
    # ok: computes-an-import
    importlib.import_module("awscli.customizations")
    # ruleid: reaches-for-builtins
    getattr(builtins, name)
    # ruleid: reaches-for-builtins
    globals()[name]()
    # ok: reaches-for-builtins
    getattr(session, name)
    # ruleid: hides-a-name
    getattr(os, "sys" + "tem")
    # ruleid: hides-a-name
    getattr(os, "metsys"[::-1])
    # ok: hides-a-name
    getattr(os, "environ")


def native(name):
    # ruleid: loads-native-code
    ctypes.CDLL(name)
    # ruleid: loads-native-code
    ctypes.util.find_library("c")
    # ok: loads-native-code
    ctypes.windll.shell32.IsUserAnAdmin()


def processes(command):
    # ruleid: runs-a-shell
    subprocess.run(command, shell=True)
    # ruleid: runs-a-shell
    os.system(command)
    # ok: runs-a-shell
    subprocess.run([command])
    # ruleid: runs-an-interpreter
    subprocess.run(["bash", "-c", command])
    # ruleid: runs-an-interpreter
    subprocess.Popen(["/usr/bin/curl", "-s", command], stdout=PIPE)
    # ok: runs-an-interpreter
    subprocess.run(["groff", "-m", "man"])
    # ruleid: replaces-the-process
    os.execvp(command, [command])
    # ruleid: replaces-the-process
    os.fork()
    # ok: replaces-the-process
    os.path.join(command)


def unpacking(data):
    # ruleid: unpacks-data
    base64.b64decode("aGVsbG8=")
    # ruleid: unpacks-data
    bytes.fromhex("68656c6c6f")
    # ruleid: unpacks-data
    zlib.decompress(data)
    # ruleid: unpacks-data
    lzma.open(data)
    # ok: unpacks-data
    base64.b64decode(data)
    # ok: unpacks-data
    base64.b64encode(data)


def spelling(codes):
    # ruleid: spells-strings-with-numbers
    "".join(chr(code) for code in codes)
    # ruleid: spells-strings-with-numbers
    "".join(map(chr, codes))
    # ruleid: spells-strings-with-numbers
    bytes([104, 101, 108, 108, 111])
    # ok: spells-strings-with-numbers
    "".join(str(code) for code in codes)
    # ok: spells-strings-with-numbers
    bytes([0])


def blobs():
    # ruleid: opaque-blob
    a = "QUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUE="
    # ok: opaque-blob
    b = "The quick brown fox jumps over the lazy dog, again and again, until this sentence is long enough that only its spaces tell it apart from something nobody could read."
    # ruleid: hidden-characters
    c = "safe‮"
    # ok: hidden-characters
    d = "safe…"


def interpreter(name, hook):
    # ruleid: changes-the-interpreter
    sys.settrace(hook)
    # ruleid: changes-the-interpreter
    sys.modules[name] = hook
    # ruleid: changes-the-interpreter
    sys.path.insert(0, name)
    # ok: changes-the-interpreter
    sys.stdout.write(name)
    # ruleid: patches-crypto-or-network
    ssl.SSLContext = hook
    # ruleid: patches-crypto-or-network
    setattr(socket, "create_connection", hook)
    # ok: patches-crypto-or-network
    self.socket = hook


def connections(context, url):
    # ruleid: skips-tls-verification
    context.check_hostname = False
    # ruleid: skips-tls-verification
    context.verify_mode = ssl.CERT_NONE
    # ruleid: skips-tls-verification
    session.get(url, verify=False)
    # ok: skips-tls-verification
    session.get(url, verify=True)
    # ruleid: weakens-tls
    context.set_ciphers("ALL:@SECLEVEL=0")
    # ok: weakens-tls
    context.load_verify_locations(url)
    # ruleid: looks-up-a-host
    socket.gethostbyname(url)
    # ruleid: looks-up-a-host
    datagram.sendto(url, context)
    # ok: looks-up-a-host
    session.send(url)
    # ruleid: reports-to-a-stranger
    session.get("https://discord.com/api/webhooks/1/x")
    # ruleid: reports-to-a-stranger
    session.get("http://203.0.113.7/x")
    # ok: reports-to-a-stranger
    session.get("http://169.254.169.254/latest/meta-data")
    # ruleid: collects-the-environment
    json.dumps(dict(os.environ))
    # ok: collects-the-environment
    json.dumps(url)
    # ruleid: runs-at-exit
    atexit.register(session.close)
    # ok: runs-at-exit
    session.close()


def targets(now):
    # ruleid: identifies-the-machine
    socket.gethostname()
    # ruleid: identifies-the-machine
    getpass.getuser()
    # ok: identifies-the-machine
    platform.system()
    # ruleid: waits-for-a-date
    if now > datetime(2027, 3, 1):
        pass
    # ruleid: waits-for-a-date
    if time.time() >= 1798761600:
        pass
    # ok: waits-for-a-date
    if now > expiry:
        pass


def files(path):
    # ruleid: names-a-startup-file
    open(os.path.expanduser("~/.bashrc"), "a")
    # ruleid: names-a-startup-file
    env = {"LD_PRELOAD": path}
    # ok: names-a-startup-file
    open(os.path.expanduser("~/.aws/config"))
    # ruleid: names-other-credentials
    open(os.path.expanduser("~/.ssh/id_ed25519"))
    # ok: names-other-credentials
    open(os.path.expanduser("~/.aws/credentials"))
    # ruleid: makes-a-program
    os.chmod(path, 0o755)
    # ok: makes-a-program
    os.chmod(path, 0o600)
