"""Independent wire and storage oracles for Cache Log. Run from the repo root."""
import argparse
import contextlib
import os
from pathlib import Path
import select
import shutil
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

    def variant(self, name, module, before, after):
        directory = self.work / name
        directory.mkdir()
        for path in HERE.glob("*.vva"):
            shutil.copy(path, directory)
        path = directory / module
        text = path.read_text()
        same(text.count(before), 1)
        path.write_text(text.replace(before, after))
        return self.emit(directory / "main.vva", name)

    def service_command(self, root, ir=None):
        return self.command(ir or self.writer) + [
            "--grant", "listener=127.0.0.1:0", "--grant", "clock", "--grant", "ready",
            "--grant", "out", "--grant", f"store={root}"]

    def refused(self, root, reason):
        line = run(*self.service_command(root))
        same(line.split()[:2], [b"REFUSED", reason.encode()])

    @contextlib.contextmanager
    def server(self, root, ir=None):
        cmd = self.service_command(root, ir)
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


def seal(data):
    h = 2166136261
    for c in data:
        h = ((h ^ c) * 16777619) & 0xffffffff
    return data + struct.pack(">I", h)


def frame(seq, op, key, value=b""):
    body = struct.pack(">QBB", seq, op, len(key)) + key + value
    return seal(struct.pack(">II", len(body), 0xffffffff ^ len(body)) + body)


def parse_log(data, base=0, initial=None):
    state = {base: dict(initial or {})}
    at = 0
    while at < len(data):
        size, complement = struct.unpack_from(">II", data, at)
        same(size ^ complement, 0xffffffff)
        if not 11 <= size <= 4170 or len(state) > 256:
            raise ValueError(size)
        end = at + size + 12
        same(data[at:end], seal(data[at:end - 4]))
        seq, op, n = struct.unpack_from(">QBB", data, at + 8)
        same(seq, base + len(state))
        key = data[at + 18:at + 18 + n]
        value = data[at + 18 + n:end - 4]
        key.decode()
        if not 1 <= n <= 64 or len(value) > 4096 or (op != 1 and value):
            raise ValueError("record")
        rows = state[seq - 1].copy()
        if op == 1:
            rows[key] = value
        elif op == 2:
            rows.pop(key, None)
        elif op == 3:
            rows[key] = str(int(rows.get(key, b"0")) + 1).encode()
        else:
            raise ValueError(op)
        state[seq] = rows
        at = end
    return state


def controls(suite):
    good = HERE / "hole.vva"
    same(run(*suite.command(good), "--grant", "out"), b"\0\0\0\x04INCR")
    bad = suite.work / "open.vva"
    bad.write_text(good.read_text().replace("hole.give_up(packet); ", ""))
    result = subprocess.run([suite.compiler, "check", bad], capture_output=True, timeout=TIMEOUT)
    if not result.returncode or b":3:17: E_OBLIGATION cannot drop hole" not in result.stderr:
        raise AssertionError(result)
    suite.passed("settled length and 3:17 E_OBLIGATION")
    root = suite.fresh()
    seen = run(*suite.command(HERE / "refill.vva"), "--grant", f"store={root}", "--grant", "out")
    same(seen, b"ax\0yb!cnew")
    same((root / "tail").read_bytes(), frame(1, 1, b"a", b"x\0y"))
    suite.passed("borrowed pipeline, compact, refill, commit original")


def durable(suite):
    controls(suite)
    root = suite.fresh()
    tail = root / "tail"
    first = frame(1, 1, b"n", b"7")
    final = frame(2, 3, b"n")
    with suite.server(root) as port, client(port) as c:
        c.ask(OK, b"SET", b"n", b"7")
        same(tail.read_bytes(), first)
        c.ask(b"-ERR command\r\n", b"DEL", b"n", b"x")
        c.ask(b":8\r\n", b"INCR", b"n")
        same(tail.read_bytes(), first + final)
        suite.refused(root, "lock")
    states = parse_log(tail.read_bytes())
    same(states, {0: {}, 1: {b"n": b"7"}, 2: {b"n": b"8"}})
    for cut in range(len(final) + 1):
        tail.write_bytes(first + final[:cut])
        last = 1 + (cut == len(final))
        prefix = first if last == 1 else first + final
        with suite.server(root) as port, client(port) as c:
            same(tail.read_bytes(), prefix)
            c.get(b"n", states[last][b"n"])
            c.ask(OK, b"SET", b"key", b"\x00\r\n")
            same(tail.read_bytes(), prefix + frame(last + 1, 1, b"key", b"\x00\r\n"))
    suite.passed(f"writer lock and {len(final) + 1} final cuts with next commit")
    for data, reason in [
        (first + final[:-1] + bytes([final[-1] ^ 1]), "checksum"),
        (first + frame(3, 3, b"n"), "gap"),
        (first + frame(2, 9, b"n"), "opcode"),
        (first + frame(2, 3, b"n", b"x"), "value"),
        (first + frame(2, 1, b"\xff"), "key"),
        (first + frame(2, 1, b"n", b"?") + frame(3, 3, b"n"), "replay"),
        (first + b"\0\0\0\x10" + final[4:], "header"),
        (bytes(4182 * 256 + 1), "oversized"),
    ]:
        tail.write_bytes(data)
        suite.refused(root, reason)
        same(tail.read_bytes(), data)
    full = b"".join(frame(n, 3, b"n") for n in range(1, 257))
    tail.write_bytes(full)
    with suite.server(root) as port, client(port) as c:
        c.get(b"n", b"256")
        c.ask(b"-ERR full %d 0\r\n" % len(full), b"INCR", b"n")
        c.get(b"n", b"256")
    same(tail.read_bytes(), full)
    tail.write_bytes(full + frame(257, 3, b"n"))
    suite.refused(root, "entries")
    suite.passed("bad complete frames, bounds, state and sequence")
    # A scratch sync error after the actual append leaves an uncertain frame.
    broken = suite.variant("uncertain", "storage.vva",
                           'io(self.log.sync(), "commit", self.end)?',
                           'io(Err::<(), i64>(5i64), "commit", self.end)?')
    root = suite.fresh()
    with suite.server(root, ir=broken) as port, client(port) as c:
        c.ask(b"-ERR commit 0 5\r\n", b"SET", b"n", b"7")
        c.get(b"n", None)
        c.ask(b"-ERR uncertain 0 0\r\n", b"INCR", b"n")
        same((root / "tail").read_bytes(), first)
    with suite.server(root) as port, client(port) as c:
        c.get(b"n", b"7")
    suite.passed("injected sync failure freezes writes, reopen resolves bytes")


def snapshot(rows, seq, stream=0):
    return seal(b"CLS\x01" + struct.pack(">QQ", stream, seq) + manifest(rows)[4:])


def status(c, base, last):
    c.ask(bulk(b"%d %d %d" % (base, last - base, last)), b"STATUS")


def inspect_rows(c, rows):
    for key, value in rows.items():
        c.get(key, value)


def checkpoints(suite):
    root = suite.fresh()
    image = root / "snapshot"
    tail = root / "tail"
    rows = {b"n": b"8", b"e": b"", b"z": b"\xff\0\r\n"}
    with suite.server(root) as port, client(port) as c:
        c.ask(OK, b"SET", b"n", b"7")
        c.ask(OK, b"SET", b"z", rows[b"z"])
        c.ask(OK, b"SET", b"e", b"")
        c.ask(b":8\r\n", b"INCR", b"n")
        old = tail.read_bytes()
        same(parse_log(old)[4], rows)
        c.ask(bulk(frame(4, 3, b"n")), b"CHANGES", b"3")
        status(c, 0, 4)
        c.ask(OK, b"CHECKPOINT")
        same(image.read_bytes(), snapshot(rows, 4))
        same(tail.read_bytes(), b"")
        status(c, 4, 4)
        c.ask(b"-ERR cursor\r\n", b"CHANGES", b"3")
    with suite.server(root) as port, client(port) as c:
        inspect_rows(c, rows)
        status(c, 4, 4)
        c.ask(OK, b"CHECKPOINT")
    tail.write_bytes(old)
    with suite.server(root) as port, client(port) as c:
        status(c, 4, 4)
        inspect_rows(c, rows)
        same(tail.read_bytes(), b"")
        c.ask(b":9\r\n", b"INCR", b"n")
        same(tail.read_bytes(), frame(5, 3, b"n"))
    tail.write_bytes(old + frame(5, 3, b"n"))
    with suite.server(root) as port, client(port) as c:
        status(c, 4, 5)
        c.get(b"n", b"9")
        c.ask(bulk(frame(5, 3, b"n")), b"CHANGES", b"4")
        c.ask(b":10\r\n", b"INCR", b"n")
        status(c, 4, 6)
    suite.passed("published snapshot, empty and overlapping journals, stored predicate")
    tail.write_bytes(frame(4, 3, b"n") + frame(6, 3, b"n"))
    suite.refused(root, "gap")
    tail.write_bytes(frame(2, 3, b"n"))
    suite.refused(root, "overlap")
    tail.write_bytes(b"")
    image.write_bytes(image.read_bytes()[:-1] + b"xx")
    suite.refused(root, "snapshot-checksum")
    image.write_bytes(snapshot({}, (1 << 64) - 1))
    with suite.server(root) as port, client(port) as c:
        c.ask(b"-ERR exhausted 0 0\r\n", b"INCR", b"n")
        c.get(b"n", None)
    suite.passed("bad overlaps, corrupt snapshot and exhausted sequence")
    root = suite.fresh()
    path = root / "import.ccm"
    rows = {b"a": None, b"b": b"", b"c": b"\0\r\n\xff", b"\xc3\xa9": b"42"}
    data = manifest(rows)
    with suite.server(root) as port, client(port) as c:
        for raw, reason in [
            (data[:4] + b"\0", b"count 4"),
            (data[:-1], b"truncated %d" % (len(data) - 2)),
            (data + b"?", b"trailing %d" % len(data)),
            (data[:6] + b"\x02" + data[7:], b"presence 6"),
            (data[:14] + b"a" + data[15:], b"order 14"),
        ]:
            path.write_bytes(raw)
            c.ask(b"-ERR " + reason + b" 0\r\n", b"IMPORT")
            status(c, 0, 0)
            c.get(b"b", None)
        path.write_bytes(data)
        c.ask(OK, b"IMPORT")
        status(c, 1, 1)
        inspect_rows(c, rows)
        c.ask(OK, b"SET", b"other", b"not in manifest")
        c.ask(b"-ERR occupied 0 0\r\n", b"IMPORT")
        c.get(b"other", b"not in manifest")
    same((root / "snapshot").read_bytes(),
         snapshot({k: v for k, v in rows.items() if v is not None}, 1))
    with suite.server(root) as port, client(port) as c:
        inspect_rows(c, rows)
        c.get(b"other", b"not in manifest")
        status(c, 1, 2)
        same(suite.invoke(port, "capture", "a", "b", "c", "é"), data)
    suite.passed("atomic CCM import, order, missing, empty, raw bytes, pinned recapture")


STAGES = [local, durable, checkpoints]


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
