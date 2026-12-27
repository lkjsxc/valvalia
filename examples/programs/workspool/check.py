"""Single-threaded reference model and real loopback peers for Work Spool."""
import argparse
from contextlib import contextmanager
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import signal
import socket
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
GRANTS = "--grant listener=127.0.0.1:0 --grant clock --grant ready --grant out".split()
LIMIT = 2**32 - 1


def frame(data):
    return struct.pack(">H", len(data)) + data


def number(n):
    return struct.pack(">I", n)


def name(data):
    return bytes([len(data)]) + data


def submit(key, body=b""):
    return b"S" + name(key) + body


def advance(delta):
    return b"D" + number(delta)


def settle(key, lease, opcode=b"A"):
    return opcode + name(key) + number(lease)


@dataclass
class Job:
    key: bytes
    body: bytes
    place: int
    worker: str = ""
    lease: int = 0
    due: int = 0

    def describe(self):
        return name(self.key) + number(self.lease) + number(self.due)


class Model:
    """One record per name. Derive ordering from tickets on demand."""
    def __init__(self):
        self.jobs = {}
        self.ticket = self.tick = self.serial = 0

    def waiting(self):
        return sorted((j for j in self.jobs.values() if not j.worker), key=lambda j: j.place)

    def working(self):
        return sorted((j for j in self.jobs.values() if j.worker), key=lambda j: j.lease)

    def status(self):
        queued, held = self.waiting(), self.working()
        return (b"T" + number(self.tick) + bytes([len(queued)]) +
                b"".join(name(j.key) for j in queued) + bytes([len(held)]) +
                b"".join(j.describe() for j in held))

    def enqueue(self, job):
        self.ticket += 1
        job.place = self.ticket
        job.worker = ""
        self.jobs[job.key] = job

    def drop(self, peer):
        for job in self.working():
            if job.worker == peer:
                self.enqueue(job)

    def apply(self, peer, data):
        if data == b"T":
            return self.status()
        if data == b"F":
            return b"K"
        if data == b"C":
            if any(j.worker == peer for j in self.jobs.values()):
                return b"L"
            if not self.waiting():
                return b"E"
            if self.serial == LIMIT or self.tick + 3 > LIMIT:
                return b"X"
            job = self.waiting()[0]
            self.serial += 1
            job.worker, job.lease, job.due = peer, self.serial, self.tick + 3
            return b"J" + job.describe() + job.body
        op = data[:1]
        if op == b"D":
            delta = int.from_bytes(data[1:], "big")
            if self.tick + delta > LIMIT:
                return b"X"
            self.tick += delta
            for job in self.working():
                if job.due <= self.tick:
                    self.enqueue(job)
            return self.status()
        end = 2 + data[1]
        key, arg = data[2:end], data[end:]
        if op == b"S":
            if key in self.jobs:
                return b"U"
            if len(self.jobs) == 32 or len(arg) > 1024:
                return b"B"
            self.enqueue(Job(key, arg, 0))
            return b"K"
        if op not in (b"A", b"R"):
            raise ValueError(data)
        job = self.jobs.get(key)
        if not job or job.worker != peer or job.lease != int.from_bytes(arg, "big"):
            return b"L"
        if op == b"R":
            self.enqueue(job)
        else:
            del self.jobs[key]
        return b"K"


def equal(actual, expected, label):
    if actual != expected:
        raise AssertionError(f"{label}: got {actual!r}, expected {expected!r}")


def read_exact(sock, length):
    data = bytearray()
    while len(data) < length:
        chunk = sock.recv(length - len(data))
        if not chunk:
            raise EOFError(f"EOF after {len(data)} of {length} bytes")
        data.extend(chunk)
    return bytes(data)


class Farm:
    def __init__(self, port):
        self.port = port
        self.peers = {}
        self.model = Model()
        self.replies = 0

    def connect(self, peer):
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        self.peers[peer] = sock
        self.run(peer, b"T")

    def expect(self, peer, payload, label):
        sock = self.peers[peer]
        expected = frame(payload)
        equal(read_exact(sock, len(expected)), expected, (peer, label))
        self.replies += 1

    def run(self, peer, *commands):
        self.peers[peer].sendall(b"".join(map(frame, commands)))
        for data in commands:
            self.expect(peer, self.model.apply(peer, data), data[:32])

    def closed(self, peer):
        sock = self.peers[peer]
        equal(sock.recv(1), b"", f"{peer} drain")
        sock.close()
        del self.peers[peer]
        self.model.drop(peer)


@contextmanager
def serve(compiler, engine, main):
    command = [compiler, "run", str(main.relative_to(ROOT)), "--engine", engine, *GRANTS]
    process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, start_new_session=True)
    farm = None
    try:
        signal.alarm(25)
        farm = Farm(int(process.stdout.readline(7)))
        signal.alarm(0)
        yield farm
        equal(process.wait(timeout=5), 0, "child exit")
        equal(process.stdout.read(), b"", "extra stdout")
    finally:
        signal.alarm(0)
        if farm:
            for sock in farm.peers.values():
                sock.close()
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=5)
        process.stdout.close()


def stale(farm, mutant=False):
    farm.connect("a")
    farm.run("a", submit(b"j", b"payload"), b"C", advance(3), b"C")
    # The same transcript must expose all three consequences of the mutation.
    commands = [settle(b"j", 1), b"T", settle(b"j", 2)]
    correct = [farm.model.apply("a", cmd) for cmd in commands]
    equal(correct, [b"L", bytes.fromhex("54 00000003 00 01 016a 00000002 00000006"), b"K"],
          "stale ACK control")
    wrong = [b"K", bytes.fromhex("54 00000003 00 00"), b"L"]
    farm.peers["a"].sendall(b"".join(map(frame, commands)))
    for cmd, answer in zip(commands, wrong if mutant else correct):
        farm.expect("a", answer, cmd)
    farm.run("a", b"T")


def peers(farm):
    farm.connect("b")
    farm.connect("c")
    binary = bytes(range(256)) * 4
    request = submit(b"split", binary)
    packet = frame(request)
    middle = len(packet) // 2
    farm.peers["a"].sendall(packet[:middle])
    farm.run("b", submit(b"quick"), b"C", settle(b"quick", 3), b"T")
    farm.peers["a"].sendall(packet[middle:])
    farm.expect("a", farm.model.apply("a", request), "split submit")
    # Claim in reverse connection order. Neither slot order nor name order
    # agrees with lease order, and another job is already waiting.
    farm.run("b", submit(b"aa"), submit(b"tail"), b"T")
    farm.run("c", b"C", b"C", submit(b"split"), b"T")
    farm.run("a", b"C", settle(b"split", 4), settle(b"aa", 4, b"R"))
    farm.run("b", settle(b"split", 4), advance(2), b"T", advance(1), b"T")
    farm.run("a", b"C", settle(b"tail", 6, b"R"), b"T")
    farm.run("b", b"C", b"T")
    # Fill the table before freeing one slot. EOF acknowledges retirement,
    # so the next connection necessarily reuses that worker's slot.
    farm.connect("d")
    farm.peers["b"].shutdown(socket.SHUT_WR)
    farm.closed("b")
    farm.run("c", b"T")
    farm.connect("e")
    farm.run("e", settle(b"split", 7), b"C", settle(b"aa", 8), b"T")
    farm.run("c", b"C", settle(b"tail", 9), b"C", settle(b"split", 10), b"C", b"T")


def four_workers(farm):
    farm.run("a", *(submit(key) for key in (b"one", b"two", b"three", b"four")))
    for peer in "deca":
        farm.run(peer, b"C")
    farm.run("e", settle(b"two", 12, b"R"), b"T")
    farm.run("c", settle(b"three", 13), b"T")
    farm.run("e", b"C", advance(0), advance(5), b"T")
    for lease, key in enumerate((b"one", b"four", b"two"), 16):
        farm.run("d", b"C", settle(key, lease))
    farm.run("a", b"T")


def malformed(farm):
    for bad in [frame(b"S\x00"), frame(b"A\x02ab"), frame(b"?"), b"\x00\x00", b"\xff\xff"]:
        farm.peers["e"].sendall(frame(b"T") + bad)
        farm.expect("e", farm.model.status(), "before malformed")
        farm.expect("e", b"M", "malformed")
        farm.closed("e")
        farm.run("a", b"T")
        farm.connect("e")


def limits(farm):
    long_key = b"x" * 31
    farm.run("a", submit(b"x", b"z" * 1025), submit(long_key, b"z" * 1024), b"C")
    farm.run("c", *(submit(bytes([i]) * 31) for i in range(31)))
    farm.run("d", submit(b"full"), b"T", submit(long_key), advance(4), b"T")
    farm.run("a", advance(LIMIT - farm.model.tick - 3), b"C", advance(3), advance(1), b"C", b"T")


def finish(farm):
    # Queue multiple long replies before F. Closing on the first F write
    # or dropping another pending frame corrupts the observed byte stream.
    farm.run("a", *([b"T"] * 8), b"F")
    for peer in list(farm.peers):
        farm.closed(peer)


def replace(path, old, new):
    source = path.read_text()
    equal(source.count(old), 1, f"scratch edit {old}")
    path.write_text(source.replace(old, new))


def sink_test(compiler, scratch):
    main = scratch / "main.vva"
    start = "let mut spool = Spool::new();"
    replace(main, start, start + '\n    let mut bad = Writer { out };\n'
            '    let _ = spool.dispatch(0, b"T", &mut bad);')
    with main.open("a") as output:
        output.write((HERE / "fixtures/write_sink.vva").read_text())
    result = subprocess.run([compiler, "check", str(main.relative_to(ROOT))], cwd=ROOT,
                            text=True, capture_output=True, timeout=25)
    diagnostics = result.stdout + result.stderr
    errors = [line for line in diagnostics.splitlines() if " E_" in line and " E_BLOCKED " not in line]
    if result.returncode != 1 or not errors or not all(
            "events.vva:" in line and "E_AUTHORITY" in line and ":emit" in line and
            "exceeds declared authority: stdout_write" in line and
            " -> host_write -> stdout_write" in line for line in errors):
        raise AssertionError(diagnostics)
    print("writer refused at Sink::emit with E_AUTHORITY via host_write -> stdout_write")


def startup_timeout(signum, stack):
    raise TimeoutError("waiting for port")


def main():
    signal.signal(signal.SIGALRM, startup_timeout)
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    engine = parser.parse_args().engine
    compiler = os.environ["VALVALIA_COMPILER"]
    target = ROOT / "target"
    target.mkdir(exist_ok=True)
    completed = []
    cases = [stale, peers, four_workers, malformed, limits, finish]
    expected = len(cases) + 2
    replies = 0
    try:
        with serve(compiler, engine, HERE / "main.vva") as farm:
            for case in cases:
                case(farm)
                completed.append(case.__name__)
            replies = farm.replies
        print(f"{engine} stale ACK L, j held under lease 2, valid ACK K; {replies} replies")
        with tempfile.TemporaryDirectory(dir=target) as temp:
            scratch = Path(temp)
            for file in HERE.glob("*.vva"):
                shutil.copyfile(file, scratch / file.name)
            replace(scratch / "spool.vva", "|| held.number != number",
                    "|| (release && held.number != number)")
            with serve(compiler, engine, scratch / "main.vva") as mutant:
                stale(mutant, True)
                mutant.run("a", b"F")
                mutant.closed("a")
            print(f"{engine} mutant ACK K, j missing, valid ACK L; {mutant.replies} replies")
            replies += mutant.replies
            completed.append("mutant")
            shutil.copyfile(HERE / "spool.vva", scratch / "spool.vva")
            sink_test(compiler, scratch)
            completed.append("writer")
    except BaseException as error:
        print(f"{engine} failed {len(completed)}/{expected} cases {completed}, {replies} replies: {error}")
        raise
    print(f"{engine} complete {len(completed)}/{expected} cases {completed}, {replies} replies")


if __name__ == "__main__":
    main()
