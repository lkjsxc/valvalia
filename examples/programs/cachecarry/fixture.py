"""Independent wire and binary format oracle, and disposable peers."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from io import BytesIO
import os
from pathlib import Path
import select
import signal
import socket
import struct
import subprocess
import tempfile

HERE = Path("examples/programs/cachecarry")
PIN = "6a2fa94030a84279367b359e7597d29a995e56a5"
HOST = "127.0.0.1"
TIMEOUT = 90
OK = b"+OK\r\n"


def same(actual, expected):
    if actual != expected:
        raise AssertionError(f"expected {repr(expected)[:240]}, got {repr(actual)[:240]}")


def pack(rows):
    data = bytearray(struct.pack(">3sBB", b"CCM", 1, len(rows)))
    for key, value in rows:
        data += struct.pack(">BBH", len(key), int(value is not None), len(value or b""))
        data += key + (value or b"")
    return bytes(data)


def unpack(data):
    magic, version, count = struct.unpack_from(">3sBB", data)
    same((magic, version), (b"CCM", 1))
    same(1 <= count <= 32 and len(data) <= 160 * 1024, True)
    rows = []
    at = 5
    for _ in range(count):
        n, tag, length = struct.unpack_from(">BBH", data, at)
        at += 4
        same(1 <= n <= 64 and length <= 4096, True)
        same(tag == 1 or (tag == 0 and length == 0), True)
        key, value = struct.unpack_from(f">{n}s{length}s", data, at)
        key.decode("utf-8")
        if rows:
            same(rows[-1][0] < key, True)
        rows.append((key, value if tag else None))
        at += n + length
    same(at, len(data))
    return rows


def bulk(value):
    if value is None:
        return b"$-1\r\n"
    return b"$%d\r\n" % len(value) + value + b"\r\n"


def request(*fields):
    return b"*%d\r\n" % len(fields) + b"".join(map(bulk, fields))


def gets(keys):
    return b"".join(request(b"GET", key) for key in keys)


def replies(keys, values):
    return b"".join(bulk(values.get(k)) for k in keys)


def expect(sock, data):
    buf = bytearray()
    while len(buf) < len(data):
        part = sock.recv(len(data) - len(buf))
        if not part:
            break
        buf += part
    same(bytes(buf), data)
    return bytes(buf)


def execute(data, target):
    """Apply the bytes actually received and build replies from the resulting state."""
    stream = BytesIO(data)
    result = bytearray()
    while stream.tell() < len(data):
        count = int(stream.readline()[1:])
        parts = []
        for _ in range(count):
            length = int(stream.readline()[1:])
            parts.append(stream.read(length))
            same(stream.read(2), b"\r\n")
        if parts[0] == b"GET":
            result += bulk(target.get(parts[1]))
        else:
            same(parts[0], b"SET")
            target[parts[1]] = parts[2]
            result += OK
    return result


def script(listener, exchanges, target):
    with listener.accept()[0] as sock:
        sock.settimeout(TIMEOUT)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        for wanted, chunks in exchanges:
            # Withhold all replies until the whole pipeline has arrived.
            actual = expect(sock, wanted)
            if target is not None:
                response = execute(actual, target)
                chunks = [response[:2], response[2:-1], response[-1:]]
            for chunk in chunks:
                sock.sendall(chunk)
        sock.shutdown(socket.SHUT_WR)
        same(sock.recv(1), b"")  # includes the zero-SET checks


def grants(port):
    names = ["args", "input", "out", "err", "status"]
    if port is not None:
        names.insert(1, f"peer={HOST}:{port}")
    return [item for name in names for item in ("--grant", name)]


def command(*args, data=b""):
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, start_new_session=True) as process:
        try:
            out, err = process.communicate(data, timeout=TIMEOUT)
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=5)
        return process.returncode, out, err


class Fixture:
    def __init__(self, engine, work):
        self.engine = engine
        self.work = work
        self.compiler = os.environ["VALVALIA_COMPILER"]
        self.client = self.ir(HERE / "main.vva", "client")
        # Keep the pinned tree, including its MIT license, intact in scratch.
        archive = work / "server.tar"
        subprocess.run(["git", "archive", "-o", archive, PIN, "examples/mini-redis"],
                       check=True, timeout=TIMEOUT)
        subprocess.run(["tar", "-xf", archive, "-C", work], check=True, timeout=TIMEOUT)
        self.server = self.ir(work / "examples/mini-redis/server.vva", "server")

    def ir(self, path, name):
        output = self.work / (name + ".vvair")
        rc, _, err = command(self.compiler, "ir", path, "-o", output)
        same((rc, err), (0, b""))
        return output

    def run(self, path):
        return [self.compiler, "run", path, "--engine", self.engine]

    def invoke(self, port, args, data=b"", *, client=None, error=None):
        result = command(*self.run(client or self.client), *grants(port), "--", *args, data=data)
        rc, out, err = result
        if error is None:
            same((rc, err), (0, b""))
        else:
            same(result, (1, b"", error))
        return out

    def exchange(self, exchanges, *args, target=None, **kwargs):
        with socket.socket() as listener, ThreadPoolExecutor(max_workers=1) as pool:
            listener.settimeout(TIMEOUT)
            listener.bind((HOST, 0))
            listener.listen(1)
            port = listener.getsockname()[1]
            if exchanges is None:
                self.invoke(port, *args, **kwargs)
                same(select.select([listener], [], [], 0)[0], [])
                return
            peer = pool.submit(script, listener, exchanges, target)
            out = self.invoke(port, *args, **kwargs)
            peer.result(timeout=TIMEOUT)
            return out

    @contextmanager
    def real(self):
        cmd = [*self.run(self.server), "--grant", "listener=127.0.0.1:0",
               "--grant", "clock", "--grant", "ready", "--grant", "out"]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, start_new_session=True) as server:
            try:
                if not select.select([server.stdout], [], [], TIMEOUT)[0]:
                    raise TimeoutError("server startup")
                line = os.read(server.stdout.fileno(), 32)
                same(line.endswith(b"\n"), True)
                port = int(line)
                same(0 < port <= 65535, True)
                yield port
            finally:
                if server.poll() is None:
                    os.killpg(server.pid, signal.SIGTERM)
                    try:
                        server.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        os.killpg(server.pid, signal.SIGKILL)
                        server.wait(timeout=5)


@contextmanager
def prepare(engine):
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cachecarry-", dir="target") as directory:
        yield Fixture(engine, Path(directory))
