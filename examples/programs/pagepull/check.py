"""Run one engine against an independent loopback peer."""

import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import select
import signal
import socket
import subprocess
import tempfile
import time

MAIN = Path(__file__).with_name("main.vva")
COMPILER = os.environ.get("VALVALIA_COMPILER", "target/valvalia")
GRANTS = ["--grant", "out", "--grant", "status"]
TIMEOUT = 30

# Each pair gives the expected request cursor and the exact reply on the wire.
DEMO = [(0, b"\x00\x03A\x00B"), (3, b"\x03\x01\xff"), (4, b"\x04\x00")]
FULL = [(i, bytes([i, 4, i, i + 1, i + 2, i + 3])) for i in range(0, 32, 4)]
PREFIX = [(0, b"\x00\x02ok")]

# None means the client must reject the reply and emit nothing.
CASES = {
    "fragmented": (DEMO, b"A\x00B\xff"),
    "empty": ([(0, b"\x00\x00")], b""),
    "exact 32": (FULL + [(32, b"\x20\x00")], bytes(range(32))),
    "byte 33": (FULL + [(32, b"\x20\x01X")], None),
    "31 plus 2": (FULL[:7] + [(28, b"\x1c\x03abc"), (31, b"\x1f\x02de")], None),
    "false echo": (PREFIX + [(2, b"\x01\x01X")], None),
    "false terminator": (PREFIX + [(2, b"\x01\x00")], None),
    "count 5": (PREFIX + [(2, b"\x02\x05")], None),
    "short header": (PREFIX + [(2, b"\x02")], None),
    "short payload": (PREFIX + [(2, b"\x02\x04ab")], None),
    "missing terminator": (PREFIX + [(2, b"")], None),
}


def expect(actual, expected):
    if actual != expected:
        raise AssertionError(f"expected {expected!r}, got {actual!r}")


@contextmanager
def launch(*args):
    deadline = time.monotonic() + TIMEOUT

    def remaining():
        seconds = deadline - time.monotonic()
        if seconds <= 0:
            raise TimeoutError(args)
        return seconds

    with subprocess.Popen([COMPILER, *args], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, start_new_session=True) as child:
        try:
            yield child, remaining
        finally:
            # A native run can have a child of its own.
            if child.returncode is None:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait()


def invoke(*args, code=0):
    with launch(*args) as (child, remaining):
        out, err = child.communicate(timeout=remaining())
        expect((child.returncode, err if code == 0 else out), (code, b""))
        return out if code == 0 else err


def authority():
    report = invoke("authority", MAIN).decode()
    declared = report.split("declared authority:\n")[1].split("reachable operations")[0]
    expect(declared.splitlines(), [
        "  peer: Connector (--grant peer=ADDRESS)",
        "  out: Stdout (--grant out)",
        "  status: ExitStatus (--grant status)",
    ])


def request(conn, remaining):
    data = b""
    while len(data) < 2:
        conn.settimeout(remaining())
        chunk = conn.recv(2 - len(data))
        if not chunk:
            break
        data += chunk
    return data


class WrongRequest(Exception):
    pass


def exchange(source, engine, name):
    replies, payload = CASES[name]
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        grant = f"peer=127.0.0.1:{server.getsockname()[1]}"
        with launch("run", source, "--engine", engine, "--grant", grant,
                    *GRANTS) as (child, remaining):
            ready, _, _ = select.select([server, child.stdout], [], [], remaining())
            if server not in ready:
                raise AssertionError(f"no connection: {child.communicate(timeout=remaining())}")
            server.settimeout(remaining())
            with server.accept()[0] as conn:
                for index, (cursor, reply) in enumerate(replies, 1):
                    data = request(conn, remaining)
                    expected = bytes([0x47, cursor])
                    if data != expected:
                        raise WrongRequest(index, expected, data)
                    expect(select.select([child.stdout], [], [], 0)[0], [])
                    conn.settimeout(remaining())
                    if name == "fragmented":
                        for byte in reply:
                            conn.sendall(bytes([byte]))
                    else:
                        conn.sendall(reply)
                if name in ("short header", "short payload", "missing terminator"):
                    conn.shutdown(socket.SHUT_WR)
                conn.settimeout(remaining())
                try:
                    expect(conn.recv(1), b"")
                except ConnectionResetError:
                    # Rejecting a header can leave unread bytes on the socket.
                    if name not in ("byte 33", "31 plus 2", "false echo"):
                        raise
            out, err = child.communicate(timeout=remaining())
            expect((child.returncode, out, err), (int(payload is None), payload or b"", b""))
            expect(select.select([server], [], [], 0)[0], [])
            return out


def wrong_version(engine):
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "main.vva"
        original = MAIN.read_text()
        expect(original.count("cursor += count;"), 1)
        source.write_text(original.replace("cursor += count;", "cursor += 1;"))
        try:
            exchange(source, engine, "fragmented")
        except WrongRequest as mismatch:
            expect(mismatch.args, (2, b"G\x03", b"G\x01"))
            return
        raise AssertionError("accepted page counter")


def check(engine):
    yield "authority", authority
    yield "missing peer", lambda: expect(
        invoke("run", MAIN, "--engine", engine, *GRANTS, code=1).strip(),
        b"E_ENTRY missing --grant peer")
    yield "one byte per read", lambda: expect(
        invoke("test", MAIN, "--engine", engine, "--jobs", "1").strip(), b"ok 1 tests")
    for name in CASES:
        yield name, lambda name=name: exchange(MAIN, engine, name)
    yield "wrong version at request 2 (47 01 instead of 47 03)", lambda: wrong_version(engine)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("interpreter", "native"))
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    if args.demo:
        print(exchange(MAIN, args.engine, "fragmented").hex(" "))
    else:
        checks = list(check(args.engine))
        for completed, (label, run) in enumerate(checks):
            try:
                run()
            except Exception as error:
                raise SystemExit(f"{args.engine} failed {completed}/{len(checks)} "
                                 f"at {label}: {error}") from error
            print(f"ok {label}", flush=True)
        print(f"{args.engine} complete {len(checks)}/{len(checks)}")
