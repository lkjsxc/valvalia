"""Independent wire and storage oracles for Cache Log. Run from the repo root."""
import argparse
import contextlib
import os
from pathlib import Path
import select
import socket
import struct
import subprocess
import tempfile
import time

HERE = Path(__file__).parent
PIN = "ef4307932d5a22375814a7a417f6896d7e43825e"
CARRY = "examples/programs/cachecarry"
TIMEOUT = 20
OK = b"+OK\r\n"


def same(actual, expected):
    if actual != expected:
        raise AssertionError(f"expected {repr(expected)[:160]}, got {repr(actual)[:160]}")


def bulk(value):
    if value is None:
        return b"$-1\r\n"
    return b"$%d\r\n" % len(value) + value + b"\r\n"


def request(*parts):
    return b"*%d\r\n" % len(parts) + b"".join(map(bulk, parts))


def manifest(entries):
    rows = bytearray(b"CCM\x01" + bytes([len(entries)]))
    for key, value in sorted(entries.items()):
        rows += struct.pack(">BBH", len(key), value is not None, len(value or b""))
        rows += key + (value or b"")
    return bytes(rows)


def exact(stream, size):
    data = stream.read(size)
    if len(data) != size:
        raise EOFError(f"expected {size} bytes, got {len(data)}")
    return data


def read_resp(stream):
    header = stream.readline(80)
    if not header.endswith(b"\r\n"):
        raise EOFError(header)
    if header.startswith(b"$") and header != bulk(None):
        size = int(header[1:-2])
        if not 0 <= size <= 1_250_000:
            raise ValueError(size)
        data = exact(stream, size + 2)
        same(data[-2:], b"\r\n")
        return header + data
    if header[:1] not in (b"-", b":", b"+", b"$"):
        raise ValueError(header)
    return header


class Client:
    def __init__(self, port):
        self.sock = socket.create_connection(("127.0.0.1", port), TIMEOUT)
        self.reader = self.sock.makefile("rb")

    def close(self):
        self.reader.close()
        self.sock.close()

    def send(self, *parts):
        self.sock.sendall(request(*parts))

    def expect(self, reply):
        same(read_resp(self.reader), reply)

    def ask(self, reply, *parts):
        self.send(*parts)
        self.expect(reply)

    def get(self, key, expected):
        self.ask(bulk(expected), b"GET", key)


def client(port):
    return contextlib.closing(Client(port))


def run(*args, data=b""):
    result = subprocess.run(args, input=data, capture_output=True, timeout=TIMEOUT)
    if result.returncode:
        raise RuntimeError(f"{args}: {result.stderr.decode(errors='replace')[:2000]}")
    return result.stdout


class Suite:
    def __init__(self, engine, work):
        self.work = work
        self.engine = engine
        self.compiler = os.environ["VALVALIA_COMPILER"]
        self.count = 0
        self.writer = self.emit(HERE / "main.vva", "writer")
        archive = work / "carry.tar"
        run("git", "archive", "-o", archive, PIN, CARRY, "LICENSE", "NOTICE")
        run("tar", "-xf", archive, "-C", work)
        self.carry = self.emit(work / CARRY / "main.vva", "carry")

    def emit(self, source, name):
        path = self.work / (name + ".vvair")
        run(self.compiler, "ir", source, "-o", path)
        return path

    def command(self, ir):
        return [self.compiler, "run", ir, "--engine", self.engine]

    def fresh(self):
        return Path(tempfile.mkdtemp(dir=self.work))

    @contextlib.contextmanager
    def server(self, root):
        cmd = self.command(self.writer) + [
            "--grant", "listener=127.0.0.1:0", "--grant", "clock", "--grant", "ready",
            "--grant", "out", "--grant", f"store={root}"]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                if not select.select([proc.stdout], [], [], TIMEOUT)[0]:
                    raise TimeoutError("waiting for server")
                line = proc.stdout.readline()
                if not line:
                    raise RuntimeError(proc.stderr.read().decode()[:2000])
                port = int(line)
                yield port
                with client(port) as conn:
                    conn.ask(OK, b"STOP")
                same(proc.wait(TIMEOUT), 0)
                same(proc.stderr.read(), b"")
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(TIMEOUT)

    def invoke(self, port, *args, data=b""):
        return run(*self.command(self.carry), "--grant", "args",
                   "--grant", f"peer=127.0.0.1:{port}", "--grant", "input",
                   "--grant", "out", "--grant", "err", "--grant", "status",
                   "--", *args, data=data)

    def passed(self, name):
        self.count += 1
        print("PASS", name, flush=True)


def local(suite):
    with suite.server(suite.fresh()) as port:
        rows = {b"a": None, b"b": b"", b"c": b"\0\r\n\xff", b"d": b"x" * 4096}
        data = manifest(rows)
        same(suite.invoke(port, "restore", data=data), b"")
        same(suite.invoke(port, "capture", "d", "c", "b", "a"), data)
        suite.passed("pinned Cache Carry v1 round trip")
        with client(port) as a, client(port) as b, client(port) as c, client(port) as d:
            frame = request(b"SET", b"n", b"-2")
            a.sock.sendall(frame[:-1])
            b.get(b"n", None)
            c.ask(b":1\r\n", b"INCR", b"n")
            d.get(b"n", b"1")
            a.sock.sendall(frame[-1:] + request(b"incr", b"n") * 20)
            a.expect(OK)
            for n in range(-1, 19):
                a.expect(b":%d\r\n" % n)
            b.get(b"n", b"18")
            b.ask(b":1\r\n", b"DEL", b"n")
            c.ask(b":0\r\n", b"DEL", b"n")
            with client(port) as extra:
                same(extra.reader.read(1), b"")
            for key, value in rows.items():
                d.get(key, value)
        suite.passed("four peers, partial array, 21 queued operations")
        with client(port) as a:
            for value in (b"9223372036854775807", b"-9223372036854775809",
                          b"\x00", b"1 ", b"", b"3.5"):
                a.ask(OK, b"SET", b"n", value)
                a.ask(b"-ERR counter\r\n", b"INCR", b"n")
                a.get(b"n", value)
            a.ask(OK, b"SET", b"n", b"-9223372036854775808")
            a.ask(b":-9223372036854775807\r\n", b"INCR", b"n")
            for parts in [(b"SET", b"n"), (b"DEL", b"n", b"x"),
                          (b"SET", b"", b"0"), (b"GET", b"\xff"), (b"BAD",)]:
                a.ask(b"-ERR command\r\n", *parts)
            a.get(b"n", b"-9223372036854775807")
            for i in range(28):
                a.ask(OK, b"SET", str(i).encode(), b"")
            a.ask(b"-ERR full\r\n", b"INCR", b"missing")
            a.ask(b"-ERR full\r\n", b"SET", b"missing", b"x")
            a.ask(OK, b"SET", b"n", b"9")
        suite.passed("capacity, bad requests and checked i64 boundaries")
        for invalid in [b"*0\r\n", b"*x", request(b"SET", b"n", b"0")[:-2] + b"xx",
                        request(b"SET", b"n", b"x" * 4097), request(b"GET", b"x" * 65)]:
            with client(port) as a:
                a.sock.sendall(invalid)
                a.expect(b"-ERR frame\r\n")
        with client(port) as a:
            a.get(b"n", b"9")
        suite.passed("framing errors isolate the sender")


STAGES = [local]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, len(STAGES) + 1),
                        default=len(STAGES))
    args = parser.parse_args()
    Path("target").mkdir(exist_ok=True)
    done = 0
    suite = None
    with tempfile.TemporaryDirectory(prefix="cachelog-", dir="target") as directory:
        try:
            suite = Suite(args.engine, Path(directory))
            for stage in STAGES[:args.through]:
                stage(suite)
                done += 1
        except Exception as error:
            print(f"{args.engine} expected={args.through} completed={done} "
                  f"results={suite.count if suite else 0} failed {error}", flush=True)
            raise
        print(f"{args.engine} expected={args.through} completed={done} "
              f"results={suite.count} complete")


if __name__ == "__main__":
    main()
