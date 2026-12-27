"""Two private viewer peers. Expectations are built from complete fixture values."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import os
from pathlib import Path
import socket
from struct import pack
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures"
BUILD = bytes.fromhex((FIXTURES / "build.hex").read_text())
TEST = bytes.fromhex((FIXTURES / "test.hex").read_text())
TIMEOUT = 40


def packet(kind, data=b""):
    return pack("<II", kind, len(data)) + data


def resize(rows, cols):
    return packet(3, pack("<HH", rows, cols))


START = packet(1, bytes(4)) + resize(3, 8)
ACK = packet(4, pack("<I", 37))


def record(line):
    return line.encode() + b"\n"


def snapshot(tag, name, consumed, data):
    data.decode("utf8")
    return record(f"{tag} {name} {consumed} {len(data)}") + data


class Peer:
    def __init__(self, name):
        self.name = name
        self.packets = []
        self.expected = START
        self.last = record(f"empty {name}")
        self.closed = False

    def exchange(self, listener):
        conn, _ = listener.accept()
        with conn:
            conn.settimeout(TIMEOUT)
            # Never wait for an acknowledgement. Capture every byte to EOF
            # on both sockets, even if the program chose the wrong one.
            for data in self.packets:
                for part in (data[:1], data[1:6], data[6:]):
                    if part:
                        conn.sendall(part)
            conn.shutdown(socket.SHUT_WR)
            result = bytearray()
            while part := conn.recv(8192):
                result.extend(part)
            return bytes(result)


class Scenario:
    def __init__(self):
        self.peers = {name: Peer(name) for name in "AB"}
        self.script = []
        self.records = [b"ready A\n", b"ready B\n"]
        self.focus = "A"

    def command(self, line, response):
        self.script.append(line)
        self.records.append(response)

    def select(self, name):
        self.focus = name
        self.command(f"focus {name}", record(f"focus {name}"))

    def send(self, data):
        name = self.focus
        self.peers[name].expected += packet(0, data)
        self.command("send-hex " + data.hex(), record(f"sent {name} {len(data)}"))

    def resize(self, name, rows, cols):
        self.peers[name].expected += resize(rows, cols)
        self.command(f"resize {name} {rows} {cols}", record(f"resized {name} {rows} {cols}"))

    def detach(self, name):
        self.peers[name].expected += packet(2)
        self.peers[name].closed = True
        self.command(f"detach {name}", record(f"detached {name}"))

    def inspect(self, name):
        self.command(f"inspect {name}", self.peers[name].last)

    def receive(self, name, wire, answer):
        peer = self.peers[name]
        assert not peer.closed
        peer.packets.append(wire)
        self.command(f"receive {name}", answer)

    def frame(self, name, consumed, data, cuts=()):
        # Yield control after each packet for interleaved receives. The
        # reference uses the whole source snapshot, never a decoded reply.
        body = pack("<IQ", consumed, len(data)) + data
        start = 0
        for end in cuts:
            assert start < end < len(body)
            self.receive(name, packet(0, body[start:end]), record(f"pending {name} {end}"))
            start = end
            yield
        self.receive(name, packet(0, body[start:]), snapshot("frame", name, consumed, data))
        self.peers[name].last = snapshot("last", name, consumed, data)

    def publish(self, *args):
        for _ in self.frame(*args):
            pass

    def exit(self, name, code, extra=b""):
        wire = packet(4, pack("<I", code))
        self.receive(name, wire, record(f"exit {name} {code}") + extra)
        self.peers[name].expected += wire
        self.peers[name].closed = True

    def fault(self, name, data, reason, offset):
        self.receive(name, data, record(f"error {name} {reason} {offset}"))
        self.peers[name].closed = True

    def input(self):
        return "\n".join(self.script).encode() + b"\n"


def demo():
    case = Scenario()
    case.inspect("A")
    case.publish("A", 0, BUILD)
    case.publish("B", 0, TEST)
    case.send(b"build\n")
    case.select("B")
    case.send(b"test\n")
    case.resize("A", 4, 12)
    a = case.frame("A", 10, TEST, [2, 12 + TEST.index("🙂".encode()) + 2])
    b = case.frame("B", 9, BUILD, [6, 80])
    next(b)
    next(a)
    case.inspect("B")
    case.inspect("A")
    next(b)
    next(a)
    case.inspect("A")
    assert list(a) == []
    case.inspect("B")
    assert list(b) == []
    case.inspect("A")
    case.exit("A", 37)
    case.command("receive A", b"error A Closed 0\n")
    case.send(b"\x00\x0a\xff")
    case.inspect("A")
    assert case.input() == (FIXTURES / "demo.txt").read_bytes()
    return case


def run(engine, path, *grants, data=b""):
    cmd = [os.environ["VALVALIA_COMPILER"], "run", path, "--engine", engine]
    for grant in grants:
        cmd.extend(("--grant", grant))
    return subprocess.run(cmd, input=data, stdout=subprocess.PIPE,
                          check=True, timeout=TIMEOUT).stdout


def compare(label, actual, expected):
    if actual == expected:
        return
    pos = next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b),
               min(len(actual), len(expected)))
    raise AssertionError(f"{label} byte {pos}: got {actual[pos:pos+32]!r}, "
                         f"expected {expected[pos:pos+32]!r}")


def exercise(case, engine, source=HERE, wrong=False):
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target", prefix="ss") as directory, ExitStack() as stack:
        pool = stack.enter_context(ThreadPoolExecutor(2))
        grants = []
        reads = {}
        for name, peer in case.peers.items():
            address = str(Path(directory).resolve() / name)
            sock = stack.enter_context(socket.socket(socket.AF_UNIX))
            sock.settimeout(TIMEOUT)
            sock.bind(address)
            sock.listen(1)
            grants.append(f"{name.lower()}=unix:{address}")
            reads[name] = pool.submit(peer.exchange, sock)
        output = run(engine, source / "main.vva", *grants, "input", "out", data=case.input())
        observed = {name: future.result() for name, future in reads.items()}
    compare("records", output, b"".join(case.records))
    expected = {k: v.expected for k, v in case.peers.items()}
    if wrong:
        # Only the EXIT moves. In particular the trailing binary command
        # still reaches B, so a short capture or timeout cannot pass.
        assert expected["A"].endswith(ACK)
        suffix = packet(0, b"\x00\x0a\xff")
        assert expected["B"].endswith(suffix)
        assert all(observed[k] != expected[k] for k in "AB")
        expected["A"] = expected["A"][:-len(ACK)]
        expected["B"] = expected["B"][:-len(suffix)] + ACK + suffix
    for name in "AB":
        compare(name, observed[name], expected[name])
    if wrong:
        print("rejected focus ACK, captured after handshake",
              *(f"{k}={v[len(START):].hex()}" for k, v in observed.items()), flush=True)
    return output
