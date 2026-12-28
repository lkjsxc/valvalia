"""Deadline-bound loopback drivers. Every schedule checks the peer's EOF."""
import contextlib
import select
import socket
import subprocess
import time


@contextlib.contextmanager
def server(compiler, root, engine, name, extra=()):
    command = [compiler, "run", root / name, "--engine", engine,
               "--grant", "listener=127.0.0.1:0", "--grant", "clock",
               "--grant", "ready", "--grant", "out", *extra]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL) as proc:
        try:
            assert select.select([proc.stdout], [], [], 150)[0], "listener startup deadline"
            port = int(proc.stdout.readline())
            assert 0 < port < 65536
            yield proc, ("127.0.0.1", port)
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)


def receive(peer, size=None):
    deadline = time.monotonic()+8
    data = bytearray()
    while size is None or len(data) < size:
        peer.settimeout(max(0.01, deadline-time.monotonic()))
        block = peer.recv(4096 if size is None else size-len(data))
        if not block:
            break
        data.extend(block)
        assert len(data) <= 32768
        assert time.monotonic() < deadline
    return bytes(data)


def exercise(compiler, root, engine, schedules):
    with server(compiler, root, engine, "listen.vva") as (proc, address):
        for chunks, expected in schedules:
            with socket.create_connection(address, timeout=5) as peer:
                got = bytearray()
                for data, read_count in chunks:
                    peer.sendall(data)
                    if read_count:
                        got.extend(receive(peer, read_count))
                        assert got == expected[:len(got)]
                peer.shutdown(socket.SHUT_WR)
                got.extend(receive(peer))
                assert got == expected, (got, expected)
        assert proc.wait(timeout=8) == 0
        assert proc.stdout.read() == b"handled 6\n"
    print(engine, "loopback PASS three connections, six requests, EOF")
