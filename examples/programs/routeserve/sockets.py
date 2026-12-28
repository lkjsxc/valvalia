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
    with subprocess.Popen(command, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, bufsize=0) as proc:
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


def expect_line(proc, expected, timeout=12):
    assert select.select([proc.stdout], [], [], timeout)[0], ("server timeout", expected)
    got = proc.stdout.readline()
    assert got == expected, (got, expected)


def task_directories(pid):
    # Only this invocation and its own children, after the listening port
    # is announced. No assumptions about the compiler's execution strategy.
    from pathlib import Path
    directory = Path(f"/proc/{pid}/task")
    if not directory.exists():
        return []
    child_list = directory / str(pid) / "children"
    children = child_list.read_text().split() if child_list.exists() else []
    return [directory]+[Path(f"/proc/{child}/task") for child in children]


def observe(directories):
    import os
    # Observation has a short deadline. Scheduling and runtime fallback
    # can hide a worker. A missed sample is reported separately.
    deadline = time.monotonic()+0.025
    while directories and time.monotonic() < deadline:
        for directory in directories:
            try:
                if len(os.listdir(directory)) >= 2:
                    return True
            except FileNotFoundError:
                pass
    return False


def paired(compiler, root, engine, batch):
    seen = False
    with server(compiler, root, engine, "paired.vva", ("--grant", "threads=2")) as (proc, address):
        for base, order in [(0, (0, 1)), (2, (1, 0))]:
            with contextlib.ExitStack() as opened:
                peers = [opened.enter_context(socket.create_connection(address, timeout=5))
                         for _ in batch]
                # The first half of each pipeline must make progress
                # before either peer sends EOF. Hold back the final byte
                # of one request across a completed response.
                dirs = task_directories(proc.pid) if engine == "native" else []
                for peer, (raw, _, _, _, _, cut, _) in zip(peers, batch):
                    peer.sendall(raw[:cut])
                seen |= observe(dirs)
                for peer, (_, wire, _, _, _, _, prefix) in zip(peers, batch):
                    assert receive(peer, prefix) == wire[:prefix]
                for index in order:
                    raw, wire, count, close, rejected, cut, prefix = batch[index]
                    peer = peers[index]
                    peer.sendall(raw[cut:])
                    peer.shutdown(socket.SHUT_WR)
                    seen |= observe(dirs)
                    got = receive(peer)
                    assert got == wire[prefix:], (base, index, len(got), len(wire)-prefix)
                    line = f"done {base+index} {count} {len(raw)} {str(close).lower()} {rejected}\n"
                    expect_line(proc, line.encode())
        total = 2*sum(item[2] for item in batch)
        expect_line(proc, f"handled {total}\n".encode())
        assert proc.wait(timeout=8) == 0 and proc.stdout.read() == b""
    print(engine, "paired PASS orders 01/10, requests", total, "observed multiple tasks", seen)
