"""Two real loopback clients for the one-shot Meet Pair server."""

import argparse
import os
from pathlib import Path
import re
import select
import signal
import socket
import subprocess
import sys
import tempfile
import time


MAIN = Path(__file__).with_name("main.vva")
COMPILER = os.environ.get("VALVALIA_COMPILER", "target/valvalia")
TIMEOUT = 15
DEMO = (b"10110000\n", b"11110000\n")
CASES = {
    "skip isolated zero": DEMO,
    "first of several": (b"11001111\n", b"11111111\n"),
    "last pair": (b"01000011\n", b"10111111\n"),
    "isolated overlaps": (b"11001100\n", b"01100110\n"),
    "truncated": (b"11111111\n", b"111"),
    "missing LF": (b"11111111", b"11111111\n"),
    "early LF": (b"11\n", b"11000000\n"),
    "nonbinary": (b"11000000\n", b"1100000x\n"),
    "too long": (b"111111111\n", b"11111111\n"),
}


def expected(a, b):
    def starts(line):
        return {i for i in range(7) if line[i:i + 2] == b"11"}

    if not all(re.fullmatch(rb"[01]{8}\n", line) for line in (a, b)):
        return b"bad\n"
    common = starts(a) & starts(b)
    return f"{min(common)}\n".encode() if common else b"none\n"


def read_port(pipe):
    deadline = time.monotonic() + TIMEOUT
    data = b""
    while len(data) < 6:
        if not select.select([pipe], [], [], max(0, deadline - time.monotonic()))[0]:
            raise TimeoutError("waiting for port")
        byte = pipe.read(1)
        if not byte:
            break
        data += byte
        if byte == b"\n":
            if re.fullmatch(rb"[1-9][0-9]{0,4}\n", data) and int(data) <= 65535:
                return int(data)
            break
    raise AssertionError(f"invalid port line {data!r}")


def exchange(source, engine, lines):
    cmd = [COMPILER, "run", source, "--engine", engine,
           "--grant", "listener=127.0.0.1:0", "--grant", "out"]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=0, start_new_session=True) as server:
        try:
            address = ("127.0.0.1", read_port(server.stdout))
            with socket.create_connection(address, TIMEOUT) as a, socket.create_connection(address, TIMEOUT) as b:
                for peer, line in zip((a, b), lines):
                    peer.sendall(line[:2])
                    peer.sendall(line[2:])
                    if not line.endswith(b"\n"):
                        peer.shutdown(socket.SHUT_WR)
                # Six bytes exceeds every valid reply, so a short read requires EOF.
                with a.makefile("rb") as left, b.makefile("rb") as right:
                    replies = left.read(6), right.read(6)
            extra, _ = server.communicate(timeout=TIMEOUT)
            if server.returncode != 0 or extra:
                raise AssertionError("server failed or wrote extra output")
            return replies
        finally:
            if server.returncode is None:
                os.killpg(server.pid, signal.SIGKILL)
                server.wait()


def check_case(source, engine, lines):
    answer = expected(*lines)
    replies = exchange(source, engine, lines)
    if replies != (answer, answer):
        raise AssertionError(f"{lines!r}: expected {answer!r} twice, got {replies!r}")
    return replies


def replace(text, old, new):
    if text.count(old) != 1:
        raise AssertionError(f"expected one occurrence of {old!r}")
    return text.replace(old, new)


def authority(source):
    return subprocess.run([COMPILER, "authority", source], capture_output=True,
                          text=True, timeout=TIMEOUT)


def check_authority(scratch, text):
    result = authority(MAIN)
    result.check_returncode()
    grants = result.stdout.split("declared authority:\n")[1].split("reachable operations")[0]
    if grants.splitlines() != ["  listener: Listener (--grant listener=ADDRESS)",
                               "  out: Stdout (--grant out)"]:
        raise AssertionError(grants)
    write = replace(text, "fn first_hour(", "fn first_hour(out: &mut Stdout, ")
    write = replace(write, "first_hour(x, y)", "first_hour(&mut out, x, y)")
    write = replace(write, "let common", 'let _ = out.write(b"test");\n    let common')
    scratch.write_text(write)
    result = authority(scratch)
    diagnostic = "E_AUTHORITY function first_hour exceeds declared authority: stdout_write"
    if result.returncode == 0 or diagnostic not in result.stderr:
        raise AssertionError(result.stderr)
    scratch.write_text(replace(write, "#[authority()]", "#[authority(stdout_write)]"))
    authority(scratch).check_returncode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    engine = args.engine
    if args.demo:
        replies = check_case(MAIN, engine, DEMO)
        for line, reply in zip(DEMO, replies):
            print(f"{line.decode().strip()} -> {reply.decode().strip()}")
        return

    total = len(CASES) + 3
    completed = 0
    try:
        text = MAIN.read_text()
        with tempfile.TemporaryDirectory() as directory:
            scratch = Path(directory) / "main.vva"
            check_authority(scratch, text)
            completed += 1
            for lines in CASES.values():
                check_case(MAIN, engine, lines)
                completed += 1

            # TCP can coalesce writes. Limit each read even when all bytes arrived.
            scratch.write_text(replace(text, "bytes[used..]", "bytes[used..used + 1]"))
            check_case(scratch, engine, DEMO)
            completed += 1

            single = replace(text, "start in 0usize..7", "start in 0usize..8")
            scratch.write_text(replace(single, "& 3 == 3", "& 1 == 1"))
            wrong = exchange(scratch, engine, DEMO)
            if expected(*DEMO) != b"2\n" or wrong != (b"0\n", b"0\n"):
                raise AssertionError(f"unexpected single-slot result {wrong!r}")
            completed += 1
    except Exception as error:
        print(f"{engine} failed after {completed}/{total} checks: {error}", file=sys.stderr)
        raise
    print(f"{engine} complete ({completed}/{total}): {len(CASES)} cases, 1 single-byte read case, "
          "single-slot variant returned 0 twice instead of 2, authority checks passed")


if __name__ == "__main__":
    main()
