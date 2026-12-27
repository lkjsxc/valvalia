"""Check the finite client search and, separately, real loopback connections."""
import argparse
import hashlib
import os
from pathlib import Path
import select
import signal
import socket
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
EXPECTED = "9b5ecf18fd1f2139c41a3e2a38eecfb383afe72638dc14f23baf037ac92445bc"
REPORT = (b"1555 traces, eager and lazy agree\n"
          b"stale timer differs on 4, shortest Ab.g\n"
          b"insert first differs on 4, shortest AA.g\n")


def compare(actual, expected):
    if actual != expected:
        raise ValueError(f"expected {expected!r}, received {actual!r}")


def receive(sock, expected):
    data = b""
    while len(data) < len(expected):
        chunk = sock.recv(len(expected) - len(data))
        if not chunk:
            break
        data += chunk
    compare(data, expected)


def loopback(command):
    # Read the assigned port before connecting. No expiry depends on elapsed time.
    with subprocess.Popen(command, stdout=subprocess.PIPE, start_new_session=True) as server:
        try:
            if not select.select([server.stdout], [], [], 30)[0]:
                raise TimeoutError("listener did not announce its port")
            address = ("127.0.0.1", int(server.stdout.readline()))
            with socket.create_connection(address, 10) as a, socket.create_connection(address, 10) as b:
                get = b"*2\r\n$3\r\nGET\r\n$5\r\nhello\r\n"
                put = b"*3\r\n$3\r\nSET\r\n$5\r\nhello\r\n$5\r\nworld\r\n"
                # Leave A's SET unfinished. B must still be able to use the database.
                a.sendall(get + put[:-1])
                receive(a, b"$-1\r\n")
                b.sendall(get)
                receive(b, b"$-1\r\n")
                a.sendall(put[-1:] + get)
                receive(a, b"+OK\r\n$5\r\nworld\r\n")
                b.sendall(get)
                receive(b, b"$5\r\nworld\r\n")
                # Independent clients, no assumption about their relative reply order.
                a.sendall(b"*5\r\n+SeT\r\n+k\r\n$4\r\n\x00\r\n\xff\r\n+PX\r\n:86400000\r\n"
                          b"*2\r\n+get\r\n+k\r\n")
                b.sendall(get + get)
                receive(b, b"$5\r\nworld\r\n" * 2)
                receive(a, b"+OK\r\n$4\r\n\x00\r\n\xff\r\n")
                a.sendall(b"$-2\r\n")
                compare(a.recv(1), b"")
                b.sendall(get)
                b.shutdown(socket.SHUT_WR)
                receive(b, b"$5\r\nworld\r\n")
                compare(b.recv(1), b"")
        finally:
            if server.poll() is None:
                os.killpg(server.pid, signal.SIGTERM)
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(server.pid, signal.SIGKILL)
                    server.wait()


def main(completed):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler")
    parser.add_argument("--reference", type=Path, help="expected.resp from reference.sh")
    args = parser.parse_args()
    reference = args.reference.read_bytes() if args.reference else None
    with tempfile.TemporaryDirectory() as directory:
        search = Path(directory) / "search.vvair"
        server = Path(directory) / "server.vvair"
        for ir in (search, server):
            subprocess.run([args.compiler, "ir", HERE / (ir.stem + ".vva"), "-o", ir], check=True)
        for engine in ("native", "interpreter"):
            run = [args.compiler, "run", "--engine", engine]
            result = subprocess.run([*run, search, "--grant", "out", "--grant", "report"],
                                    capture_output=True)
            if result.returncode:
                raise RuntimeError(result.stderr.decode(errors="replace"))
            compare(result.stderr, REPORT)
            compare(hashlib.sha256(result.stdout).hexdigest(), EXPECTED)
            if reference is not None and result.stdout != reference:
                raise ValueError(f"{engine} differs from the supplied Rust transcript")
            completed.append(f"{engine} search")
            print(engine, result.stderr.decode(), sep="\n", end="", flush=True)
            loopback([*run, server, "--grant", "listener=127.0.0.1:0",
                      "--grant", "clock", "--grant", "ready", "--grant", "out"])
            completed.append(f"{engine} loopback")
            print(engine, "loopback passed", flush=True)
    print("complete, 2/2 engines, 1555/1555 traces and 2/2 timer controls per engine, 2/2 loopback runs")


if __name__ == "__main__":
    completed = []
    try:
        main(completed)
    except Exception as error:
        sys.exit(f"failed after {len(completed)}/4 checks {completed}, {error}")
