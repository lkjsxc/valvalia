"""Independent wire and storage oracles for Cache Log. Run from the repo root."""
import argparse
import contextlib
from functools import cached_property
from concurrent.futures import ThreadPoolExecutor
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
TIMEOUT = int(os.environ.get("VALVALIA_CACHELOG_SECONDS", "45"))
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
    if header.startswith(b"*"):
        count = int(header[1:-2])
        if not 0 <= count <= 16:
            raise ValueError(count)
        return header + b"".join(read_resp(stream) for _ in range(count))
    if header.startswith(b"$") and header != bulk(None):
        size = int(header[1:-2])
        if not 0 <= size <= 1_500_000:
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
        self.seen = set()

    @cached_property
    def writer(self):
        return self.emit(HERE / "main.vva", "writer")

    @cached_property
    def follower(self):
        return self.emit(HERE / "follower.vva", "follower")

    @cached_property
    def cut_writer(self):
        from cuts import instrument
        return instrument(self, writer_only=True)

    @cached_property
    def carry(self):
        work = self.work
        archive = work / "carry.tar"
        run("git", "archive", "-o", archive, PIN, CARRY, "LICENSE", "NOTICE")
        run("tar", "-xf", archive, "-C", work)
        return self.emit(work / CARRY / "main.vva", "carry")

    def emit(self, source, name):
        path = self.work / (name + ".vvair")
        run(self.compiler, "ir", source, "-o", path)
        return path

    def command(self, ir):
        return [self.compiler, "run", ir, "--engine", self.engine]

    def fresh(self):
        return Path(tempfile.mkdtemp(dir=self.work))

    def variant(self, name, module, before, after, entry="main.vva"):
        directory = self.work / name
        directory.mkdir()
        for path in HERE.glob("*.vva"):
            shutil.copy(path, directory)
        path = directory / module
        text = path.read_text()
        same(text.count(before), 1)
        path.write_text(text.replace(before, after))
        return self.emit(directory / entry, name)

    def service_command(self, root, ir=None, peer=None):
        cmd = self.command(ir or self.writer) + [
            "--grant", "listener=127.0.0.1:0", "--grant", "clock", "--grant", "ready",
            "--grant", "out", "--grant", f"store={root}"]

        # Native restart fixtures use the same checked image with a different
        # private Directory at each launch. Connector grants stay literal.
        if self.engine == "native" and peer is None:
            image = (ir or self.writer).with_suffix(".elf")
            if not image.exists():
                run(self.compiler, "build", ir or self.writer, "-o", image,
                    "--no-store", *cmd[5:-1], "store=env:VALVALIA_CACHELOG_ROOT")
            return ["env", f"VALVALIA_CACHELOG_ROOT={root.resolve()}", image]
        if peer is not None:
            cmd.extend(["--grant", f"peer=127.0.0.1:{peer}"])
        return cmd

    def follow(self, root, port, ir=None):
        return self.server(root, ir or self.follower, port)

    def refused(self, root, reason, ir=None, peer=None):
        line = run(*self.service_command(root, ir, peer))
        same(line.split()[:2], [b"REFUSED", reason.encode()])

    @contextlib.contextmanager
    def server(self, root, ir=None, peer=None):
        cmd = self.service_command(root, ir, peer)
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

    def passed(self, case, name):
        if case in self.seen:
            raise AssertionError(f"duplicate {case}")
        self.seen.add(case)
        self.count += 1
        print("PASS", case, name, flush=True)


def quota(root, peers=8, batch=8, window=8192):
    (root / "quota").write_bytes(struct.pack(">BBI", peers, batch, window))


def local(suite):
    root = suite.fresh()
    quota(root, peers=4)
    with suite.server(root) as port:
        rows = {b"a": None, b"b": b"", b"c": b"\0\r\n\xff", b"d": b"x" * 4096}
        data = manifest(rows)
        same(suite.invoke(port, "restore", data=data), b"")
        same(suite.invoke(port, "capture", "d", "c", "b", "a"), data)
        suite.passed("1.carry", "pinned Cache Carry v1 round trip")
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
        suite.passed("1.pipeline", "four peers, partial array, 21 queued operations")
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
            for i in range(28, 60):
                a.ask(OK, b"SET", str(i).encode(), b"")
            a.ask(b"-ERR full\r\n", b"INCR", b"missing")
            a.ask(b"-ERR full\r\n", b"SET", b"missing", b"x")
            a.ask(OK, b"SET", b"n", b"9")
        suite.passed("1.capacity", "capacity, bad requests and checked i64 boundaries")
        for invalid in [b"*0\r\n", b"*x", request(b"SET", b"n", b"0")[:-2] + b"xx",
                        request(b"SET", b"n", b"x" * 4097), request(b"GET", b"x" * 65)]:
            with client(port) as a:
                a.sock.sendall(invalid)
                a.expect(b"-ERR frame\r\n")
        with client(port) as a:
            a.get(b"n", b"9")
        suite.passed("1.framing", "framing errors isolate the sender")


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


def lengths(suite):
    good = HERE / "hole.vva"
    same(run(*suite.command(good), "--grant", "out"), b"\0\0\0\x04INCR")
    suite.passed("2.length", "settled length")
    bad = suite.work / "open.vva"
    bad.write_text(good.read_text().replace("hole.give_up(packet); ", ""))
    result = subprocess.run([suite.compiler, "check", bad], capture_output=True, timeout=TIMEOUT)
    if not result.returncode or b":3:17: E_OBLIGATION cannot drop hole" not in result.stderr:
        raise AssertionError(result)
    suite.passed("2.unsettled", "3:17 E_OBLIGATION")


def controls(suite):
    lengths(suite)
    root = suite.fresh()
    seen = run(*suite.command(HERE / "refill.vva"), "--grant", f"store={root}", "--grant", "out")
    same(seen, b"ax\0yb!cnew+OK\r\n:8\r\n$1\r\n8\r\n")
    from receipts import once_frame
    same((root / "tail").read_bytes(), frame(1, 1, b"a", b"x\0y")
         + once_frame(2, request(b"ONCE", b"A", b"1", b"SET", b"n", b"7"), OK)
         + once_frame(3, request(b"ONCE", b"A", b"2", b"INCR", b"n"), b":8\r\n"))
    suite.passed("2.refill", "borrowed pipeline, compact, refill, commit original")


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
    suite.passed("2.cuts", f"writer lock and {len(final) + 1} final cuts with next commit")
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
        same(tail.read_bytes(), full)
        c.ask(b":257\r\n", b"INCR", b"n")
        c.get(b"n", b"257")
        status(c, 256, 257)
    same(tail.read_bytes(), frame(257, 3, b"n"))
    same((root / "snapshot").read_bytes(), snapshot({b"n": b"256"}, 256))
    tail.write_bytes(full + frame(257, 3, b"n"))
    suite.refused(root, "entries")
    suite.passed("2.corrupt", "bad complete frames, bounds, state and sequence")
    # A scratch sync error after the actual append leaves an uncertain frame.
    broken = suite.variant("uncertain", "storage.vva",
                           'io(self.log.sync(), "commit", self.end)?',
                           'io(Err::<(), i64>(5i64), "commit", self.end)?')
    root = suite.fresh()
    with suite.server(root, ir=broken) as port, client(port) as c, client(port) as second:
        c.ask(b"-ERR commit 0 5\r\n", b"SET", b"n", b"7")
        c.get(b"n", None)
        c.ask(b"-ERR uncertain 0 0\r\n", b"INCR", b"n")
        second.get(b"n", None)
        second.ask(b"-ERR uncertain\r\n", b"RECEIPT", u64(0), b"absent")
        status(second, 0, 0)
        same((root / "tail").read_bytes(), first)
    with suite.server(root) as port, client(port) as c:
        c.get(b"n", b"7")
    suite.passed("2.sync", "injected sync failure freezes writes, reopen resolves bytes")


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
    suite.passed("3.overlap", "published snapshot, empty and overlapping journals, stored predicate")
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
    suite.passed("3.bad", "bad overlaps, corrupt snapshot and exhausted sequence")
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
    suite.passed("3.import", "atomic CCM import, order, missing, empty, raw bytes, pinned recapture")


STREAM = 0x1234_5678_90AB_CDEF


def u64(value):
    return struct.pack(">Q", value)


def replicated(suite):
    root = suite.fresh()
    (root / "stream").write_bytes(u64(STREAM))
    return root


def envelope(through, records=(), image=b"", stream=STREAM, version=1):
    header = b"CLP" + bytes([version]) + struct.pack(
        ">QQII", stream, through, len(image), len(records))
    return seal(header + image + b"".join(records))


def replica_bytes(rows, cursor, recent):
    image = snapshot(rows, cursor, STREAM)
    return seal(b"CLF\x01" + struct.pack(">IB", len(image), len(recent))
                + image + b"".join(recent))


def follower_reads(c, cursor, rows):
    status(c, cursor, cursor)
    inspect_rows(c, rows)
    for args in [(b"SET", b"n", b"1"), (b"INCR", b"n"), (b"DEL", b"n"),
                 (b"CHECKPOINT",), (b"IMPORT",), (b"PULL1", u64(STREAM), u64(0))]:
        c.ask(b"-ERR readonly\r\n", *args)
    inspect_rows(c, rows)
    status(c, cursor, cursor)


def live(suite):
    leader = replicated(suite)
    follower = replicated(suite)
    first = frame(1, 1, b"n", b"7")
    second = frame(2, 3, b"n")
    third = frame(3, 1, b"e", b"")
    fourth = frame(4, 2, b"n")
    binary = b"\x00\r\n\xff" * 1024
    fifth = frame(5, 1, b"z", binary)
    states = parse_log(first + second + third + fourth + fifth)
    with suite.server(leader) as port, client(port) as writer:
        writer.ask(OK, b"SET", b"n", b"7")
        writer.ask(b":8\r\n", b"INCR", b"n")
        writer.ask(bulk(envelope(2, [first, second])), b"PULL1", u64(STREAM), u64(0))
        writer.ask(b"-ERR stream\r\n", b"PULL1", u64(1), u64(0))
        writer.ask(b"-ERR cursor\r\n", b"PULL1", u64(STREAM), u64(3))
        with suite.follow(follower, port) as replica_port, client(replica_port) as c:
            follower_reads(c, 2, states[2])
            writer.ask(OK, b"SET", b"e", b"")
            c.get(b"e", None)
        same((follower / "replica").read_bytes(),
             replica_bytes(states[2], 2, [first, second]))
        with suite.follow(follower, port) as replica_port, client(replica_port) as c:
            follower_reads(c, 3, states[3])
        same((follower / "replica").read_bytes(),
             replica_bytes(states[3], 3, [first, second, third]))
        writer.ask(b":1\r\n", b"DEL", b"n")
        writer.ask(OK, b"CHECKPOINT")
        writer.ask(OK, b"SET", b"z", binary)
        image = snapshot(states[4], 4, STREAM)
        writer.ask(bulk(envelope(5, [fifth], image)), b"PULL1", u64(STREAM), u64(3))
        writer.ask(bulk(envelope(5, [fifth])), b"PULL1", u64(STREAM), u64(4))
    # The listener address changes. Reconnect by stream and the persisted ID.
    with suite.server(leader) as port:
        for _ in range(2):
            with suite.follow(follower, port) as replica_port, client(replica_port) as c:
                follower_reads(c, 5, {**states[5], b"n": None})
            same((follower / "replica").read_bytes(), replica_bytes(states[5], 5, [fifth]))
        suite.refused(follower, "identity")
        (follower / "stream").write_bytes(u64(22))
        suite.refused(follower, "identity", suite.follower, port)
        (follower / "stream").write_bytes(u64(STREAM))
        (follower / "replica").write_bytes(b"CLF\x01" + bytes(24))
        suite.refused(follower, "replica-checksum", suite.follower, port)
    suite.passed("4.live", "live finite pulls, read-only restart, compaction, reconnect and root binding")


def answer(listener, cursor, reply):
    with listener.accept()[0] as sock:
        sock.settimeout(TIMEOUT)
        with sock.makefile("rb") as stream:
            same(stream.readline(16), b"*3\r\n")
            same([read_resp(stream) for _ in range(3)],
                 [bulk(b"PULL1"), bulk(u64(STREAM)), bulk(u64(cursor))])
            # Exercise short header, body and trailer transfers without
            # assuming that send and receive boundaries coincide.
            for start, stop in [(0, 1), (1, 4), (4, 13), (13, -1), (-1, None)]:
                piece = reply[start:stop]
                if piece:
                    sock.sendall(piece)
                    time.sleep(.003)


@contextlib.contextmanager
def scripted(cursor, reply):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(TIMEOUT)
        with ThreadPoolExecutor(max_workers=1) as executor:
            task = executor.submit(answer, listener, cursor, reply)
            try:
                yield listener.getsockname()[1]
            finally:
                task.result(timeout=TIMEOUT)


def reject_batch(suite, root, cursor, reply, reason):
    before = (root / "replica").read_bytes()
    with scripted(cursor, reply) as port:
        suite.refused(root, reason, suite.follower, port)
    same((root / "replica").read_bytes(), before)


def scripted_cases(suite):
    root = replicated(suite)
    first = frame(1, 1, b"n", b"7")
    second = frame(2, 3, b"n")
    third = frame(3, 1, b"x", b"ok")
    fourth = frame(4, 3, b"n")
    with scripted(0, bulk(envelope(2, [first, second]))) as port:
        with suite.follow(root, port) as rp, client(rp) as c:
            follower_reads(c, 2, {b"n": b"8"})
    original = replica_bytes({b"n": b"8"}, 2, [first, second])
    same((root / "replica").read_bytes(), original)
    for reply, reason in [
        (b"", "short-reply"),
        (bulk(envelope(3, [third]))[:-8], "short-reply"),
        (bulk(envelope(4, [fourth])), "gap"),
        (bulk(envelope(4, [third, frame(5, 3, b"n")])), "gap"),
        (bulk(envelope(3, [third], stream=1)), "stream"),
        (bulk(envelope(2, [second], version=2)), "version"),
        (bulk(envelope(2, [frame(2, 1, b"n", b"8")])), "divergent"),
        (bulk(envelope(1)), "rollback"),
        (bulk(envelope(4, [third])), "incomplete"),
        (bulk(envelope(3, [third[:-1]])), "short-frame"),
        (bulk(envelope(3, [third + b"!"])), "trailing-frames"),
        (bulk(envelope(3, image=snapshot({}, 3, 1))), "stream"),
        (bulk(envelope(3, image=snapshot({}, 2, STREAM))), "snapshot-id"),
        (bulk(envelope(3, [third])[:-1] + b"\x00\x01"), "envelope-checksum"),
    ]:
        reject_batch(suite, root, 2, reply, reason)
    with scripted(2, bulk(envelope(3, [first, second, third]))) as port:
        with suite.follow(root, port) as rp, client(rp) as c:
            follower_reads(c, 3, {b"n": b"8", b"x": b"ok"})
    same((root / "replica").read_bytes(),
         replica_bytes({b"n": b"8", b"x": b"ok"}, 3, [first, second, third]))
    suite.passed("4.split", "dropped replies, splits, gap, stream, version, divergent duplicates and retry")
    records = [frame(n, 3, b"n") for n in range(4, 39)]
    with scripted(3, bulk(envelope(38, records))) as port:
        with suite.follow(root, port) as rp, client(rp) as c:
            follower_reads(c, 38, {b"n": b"43", b"x": b"ok"})
    same((root / "replica").read_bytes(),
         replica_bytes({b"n": b"43", b"x": b"ok"}, 38, records[-32:]))
    reject_batch(suite, root, 38, bulk(envelope(38, [frame(7, 2, b"x")])), "divergent")
    suite.passed("4.window", "retained window and oldest retained duplicate")


def duplicate_fixture(suite, ir):
    root = replicated(suite)
    first = frame(1, 1, b"n", b"7")
    second = frame(2, 3, b"n")
    with scripted(0, bulk(envelope(2, [first, second]))) as port:
        with suite.follow(root, port, ir) as rp, client(rp) as c:
            follower_reads(c, 2, {b"n": b"8"})
    with scripted(2, bulk(envelope(2, [second]))) as port:
        with suite.follow(root, port, ir) as rp, client(rp) as c:
            status(c, 2, 2)
            c.send(b"GET", b"n")
            actual = read_resp(c.reader)
    same(actual, bulk(b"8"))
    with scripted(2, bulk(envelope(2))) as port:
        with suite.follow(root, port, ir) as rp, client(rp) as c:
            follower_reads(c, 2, {b"n": b"8"})
    same((root / "replica").read_bytes(), replica_bytes({b"n": b"8"}, 2, [first, second]))


def catchup(suite):
    live(suite)
    scripted_cases(suite)
    duplicate_fixture(suite, suite.follower)
    suite.passed("4.duplicate", "duplicate ID 2 keeps n=8 at cursor 2, including reopen")
    mutant = suite.variant("reapply", "catchup.vva",
                           "// Duplicate IDs leave both the state and cursor untouched.",
                           "apply_change(state, &frame, at)?;", entry="follower.vva")
    try:
        duplicate_fixture(suite, mutant)
    except AssertionError as error:
        same(str(error), f"expected {bulk(b'8')!r}, got {bulk(b'9')!r}")
        suite.passed("4.mutant", f"mutant at cursor 2 rejected for {error}")
    else:
        raise AssertionError("duplicate mutant survived")


def multi(rows, keys):
    return b"*%d\r\n" % len(keys) + b"".join(bulk(rows.get(k)) for k in keys)


def traffic(suite):
    root = suite.fresh()
    quota(root, peers=6, batch=2, window=128)
    rows = {b"e": b"", b"k\0\r\n": b"\0\xff\r\n"}
    with suite.server(root) as port, contextlib.ExitStack() as stack:
        a, b, c, d, e, f = [stack.enter_context(client(port)) for _ in range(6)]
        for conn in (a, b, c, d, e, f):
            status(conn, 0, 0)
        with client(port) as extra:
            same(extra.reader.read(1), b"")
        for key, value in rows.items():
            a.ask(OK, b"SET", key, value)
        keys = [b"k\0\r\n", b"e", b"x", b"e", b"k\0\r\n", b"\xff"]
        before = multi(rows, keys)
        prefix = request(b"SET", b"x", b"")
        data = b"z" * (128 - len(prefix) - 2)
        raw = request(b"SET", b"x", data)
        same(len(raw), 128)
        b.sock.sendall(raw[:-1])
        c.sock.sendall(request(b"MGET", *keys) * 7)
        # Keep the reply queued until independent peers have made progress.
        c.send(b"STATUS")
        d.ask(before, b"mget", *keys)
        e.get(b"x", None)
        f.ask(b"-ERR command\r\n", b"MGET", b"")
        for _ in range(7):
            c.expect(before)
        c.expect(bulk(b"0 2 2"))
        b.sock.sendall(raw[-1:])
        b.expect(OK)
        rows[b"x"] = data
        d.ask(multi(rows, keys), b"MGET", *keys)
        f.sock.sendall(request(b"SET", b"x", data + b"!"))
        f.expect(b"-ERR frame\r\n")
        e.get(b"x", data)
    same(parse_log((root / "tail").read_bytes())[3], rows)
    suite.passed("5.pipeline", "six peers, paused pipeline, fragmented 128-byte SET and 129 refusal")
    root = suite.fresh()
    with suite.server(root) as port, contextlib.ExitStack() as stack:
        peers = [stack.enter_context(client(port)) for _ in range(8)]
        for c in peers:
            status(c, 0, 0)
        with client(port) as extra:
            same(extra.reader.read(1), b"")
        rows = {str(i).encode(): bytes([i]) for i in range(64)}
        for i, (key, value) in enumerate(rows.items()):
            peers[i % 8].ask(OK, b"SET", key, value)
        peers[0].ask(b"-ERR full\r\n", b"SET", b"65", b"!")
        peers[0].ask(OK, b"CHECKPOINT")
        peers[1].ask(b"-ERR frame\r\n", b"MGET", *([b"x"] * 17))
    same((root / "snapshot").read_bytes(), snapshot(rows, 64))
    with suite.server(root) as port, client(port) as c:
        for i in range(0, 64, 16):
            keys = list(rows)[i:i + 16]
            c.ask(multi(rows, keys), b"MGET", *keys)
    for args in [(9, 8, 8192), (8, 9, 8192), (8, 8, 8193), (0, 1, 32)]:
        quota(root, *args)
        suite.refused(root, "quota")
    suite.passed("5.quota", "8/9 peers, 64/65 keys, 16/17 MGET, snapshot reopen and quota limits")


def retries(suite):
    from receipts import retries as exercise
    exercise(suite)


def rotations(suite):
    from rotate import rotations as exercise
    exercise(suite)


def continuous(suite):
    from continuous import continuous as exercise
    exercise(suite)


def cuts(suite):
    from cuts import cuts as exercise
    exercise(suite)


def mill(suite):
    from mill import mill as exercise
    exercise(suite)


def atomic(suite):
    from atomic import atomic as exercise
    exercise(suite)


def subscriptions(suite):
    from subscriptions import subscriptions as exercise
    exercise(suite)


def restore(suite):
    from restore import restore as exercise
    exercise(suite)


def resume(suite):
    from resume import resume as exercise
    exercise(suite)


def compare(suite):
    from compare import compare as exercise
    exercise(suite)


def fragments(suite):
    from fragments import fragments as exercise
    exercise(suite)


def prefixes(suite):
    from prefixes import prefixes as exercise
    exercise(suite)


def paired(suite):
    from paired import paired as exercise
    exercise(suite)


def fencing(suite):
    from fencing import fencing as exercise
    exercise(suite)


def persistence(suite):
    from persistence import persistence as exercise
    exercise(suite)


def rejoin(suite):
    from rejoin import rejoin as exercise
    exercise(suite)


def peers(suite):
    from peers import peers as exercise
    exercise(suite)


def publication(suite):
    from publication import publication as exercise
    exercise(suite)


def touches(suite):
    from touches import touches as exercise
    exercise(suite)


def two_replicas(suite):
    from two_replicas import two_replicas as exercise
    exercise(suite)


def lookup(suite):
    from lookup import lookup as exercise
    exercise(suite)


def resnapshot(suite):
    from resnapshot import resnapshot as exercise
    exercise(suite)


def stalled(suite):
    from stalled import stalled as exercise
    exercise(suite)


def adapters(suite):
    from adapters import adapters as exercise
    exercise(suite)


def shared(suite):
    from shared import shared as exercise
    exercise(suite)


def watchers(suite):
    from watchers import watchers as exercise
    exercise(suite)


def paused(suite):
    from paused import paused as exercise
    exercise(suite)


def preflight(suite):
    from preflight import preflight as exercise
    exercise(suite)


def overlap(suite):
    from overlap import overlap as exercise
    exercise(suite)


def sealed_ticket(suite):
    from sealed_ticket import sealed_ticket as exercise
    exercise(suite)


def contracts(suite):
    from contracts import contracts as exercise
    exercise(suite)


def retained(suite):
    from retained import retained as exercise
    exercise(suite)


def promotion(suite):
    from promotion import promotion as exercise
    exercise(suite)


def authority(suite):
    from authority import authority as exercise
    exercise(suite)


SAMPLE = {"2.length", "2.unsettled", "6.packet"}
CASES = [
    "carry pipeline capacity framing",  # 1
    "length unsettled refill cuts corrupt sync",  # 2
    "overlap bad import",  # 3
    "live split window duplicate mutant",  # 4
    "pipeline quota",  # 5
    "packet lost history",  # 6
    "receipt bytes count",  # 7
    "stalled real",  # 8
    "writer follower partial",  # 9
    "build rotate selector",  # 10
    "atomic limits",  # 11
    "live gap",  # 12
    "refused recover",  # 13
    "resume mutant",  # 14
    "versions limits",  # 15
    "join",  # 16
    "prefix",  # 17
    "pair",  # 18
    "fence",  # 19
    "cuts model",  # 20
    "rejoin",  # 21
    "pipeline",  # 22
    "publish",  # 23
    "touches",  # 24
    "observe",  # 25
    "lookup",  # 26
    "inventory",  # 27
    "restart",  # 28
    "inspect stale",  # 29
    "binary",  # 30
    "batches pages",  # 31
    "closure",  # 32
    "iterator",  # 33
    "errors",  # 34
    "workers alias",  # 35
    "reopen seal",  # 36
    "pre post",  # 37
    "rotation",  # 38
    "interrupt model",  # 39
    "role",  # 40
]


def expected(number):
    return {f"{number}.{name}" for name in CASES[number - 1].split()}


def account(wanted, seen):
    if wanted != seen:
        raise AssertionError(f"missing={sorted(wanted - seen)} extra={sorted(seen - wanted)}")


def inventory(suite):
    same(len(STAGES), len(CASES))
    old = set().union(*(expected(i) for i in range(1, 27)))
    same(len(old), 56)
    full = set().union(*(expected(i) for i in range(1, len(STAGES) + 1)))
    same(len(full), sum(len(names.split()) for names in CASES))
    same(len(full), 76)
    same(SAMPLE <= old, True)
    try:
        account(SAMPLE, SAMPLE - {"6.packet"})
    except AssertionError as error:
        same(str(error), "missing=['6.packet'] extra=[]")
    else:
        raise AssertionError("omission escaped")
    suite.passed("27.inventory", "exact case inventory and omitted packet detected")


def sample(suite, stages):
    if 2 not in stages:
        lengths(suite)
    if 6 not in stages:
        from receipts import settlement
        settlement(suite)


STAGES = [
    local, durable, checkpoints, catchup, traffic, retries, rotations,
    continuous, cuts, mill, atomic, subscriptions,
    restore,
    resume,
    compare,
    fragments,
    prefixes,
    paired,
    fencing,
    persistence,
    rejoin,
    peers,
    publication,
    touches,
    two_replicas,
    lookup,
    inventory,
    resnapshot,
    stalled,
    adapters,
    shared,
    watchers,
    paused,
    preflight,
    overlap,
    sealed_ticket,
    contracts,
    retained,
    promotion,
    authority,
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    mode = parser.add_mutually_exclusive_group()
    for name in ["--through", "--stage"]:
        mode.add_argument(name, type=int, choices=range(1, len(STAGES) + 1))
    args = parser.parse_args()
    stages = [args.stage] if args.stage else range(1, (args.through or len(STAGES)) + 1)
    wanted = set().union(*(expected(i) for i in stages))
    if args.stage:
        wanted.update(SAMPLE)
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cachelog-", dir="target") as directory:
        suite = Suite(args.engine, Path(directory))
        def report(outcome):
            print(f"{args.engine} expected={len(wanted)} completed={len(wanted & suite.seen)} "
                  f"results={suite.count} {outcome}", flush=True)
        try:
            if args.stage:
                sample(suite, stages)
                account(SAMPLE - expected(args.stage), suite.seen)
            for number in stages:
                before = suite.seen.copy()
                STAGES[number - 1](suite)
                account(expected(number), suite.seen - before)
            account(wanted, suite.seen)
        except Exception as error:
            report(f"failed {error!r}")
            raise
        report("complete")


if __name__ == "__main__":
    main()
