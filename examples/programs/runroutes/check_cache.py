"""Observe the cache adapter at both wire endpoints with a pinned writer."""
import contextlib
import http.client
import json
import os
from pathlib import Path
import select
import shutil
import signal
import socket
import subprocess
import tempfile
import time

from check_client import bulk, command

PIN = "d11c4e245c7a12caa549cf6f5074abf4c3cdbfc5"
PEER = "examples/programs/cachelog"
LOG = "/runs/r7/artifacts/log"
NULL = b"$-1\r\n"


def writer_ir(c):
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        archive = Path(tmp) / "peer.tar"
        subprocess.run(["git", "archive", "-o", archive, PIN, PEER, "LICENSE", "NOTICE"],
                       check=True, timeout=c.TIMEOUT)
        subprocess.run(["tar", "-xf", archive, "-C", tmp], check=True, timeout=c.TIMEOUT)
        return c.emit(Path(tmp) / PEER)


def raw(c, port, frame):
    with c.connect(port) as peer, peer.makefile("rb") as stream:
        peer.sendall(frame)
        reply = stream.readline(128)
        assert reply.endswith(b"\r\n"), reply
        if reply.startswith(b"$") and reply != NULL:
            n = int(reply[1:-2])
            assert 0 <= n <= 4096
            data = stream.read(n + 2)
            assert len(data) == n+2 and data.endswith(b"\r\n")
            reply += data
        return reply


@contextlib.contextmanager
def writer(c, ir, engine, store):
    args = [c.COMPILER, "run", ir, "--engine", engine, "--grant", "listener=127.0.0.1:0",
            "--grant", "clock", "--grant", "ready", "--grant", "out", "--grant", f"store={store}"]
    with subprocess.Popen(args, stdout=subprocess.PIPE, start_new_session=True) as proc:
        try:
            assert select.select([proc.stdout], [], [], c.TIMEOUT)[0]
            port = int(proc.stdout.readline(80))
            assert 0 < port < 65536
            yield port
            c.verify(raw(c, port, command(b"STOP")), b"+OK\r\n")
            proc.communicate(timeout=c.TIMEOUT)
            assert proc.returncode == 0
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=c.TIMEOUT)


def read_command(conn):
    with conn.makefile("rb") as stream:
        header = stream.readline(16)
        assert header in (b"*2\r\n", b"*3\r\n"), header
        data = header
        for _ in range(int(header[1:-2])):
            length = stream.readline(16)
            assert length.startswith(b"$") and length.endswith(b"\r\n")
            n = int(length[1:-2])
            assert 0 <= n <= 4096
            part = stream.read(n + 2)
            assert len(part) == n+2 and part.endswith(b"\r\n")
            data += length + part
        return data


def stats(c, port):
    with contextlib.closing(http.client.HTTPConnection("127.0.0.1", port, timeout=c.TIMEOUT)) as client:
        client.request("GET", "/cache")
        response = client.getresponse()
        data = response.read()
        assert response.status == 200 and int(response.getheader("Content-Length")) == len(data)
        return json.loads(data)


def drain(c, listener, port, upstream):
    # The proxy copies complete frames verbatim. The checked program builds
    # keys, converts binary artifact data and interprets all writer replies.
    transcript = []
    deadline = time.monotonic() + c.TIMEOUT
    while True:
        assert time.monotonic() < deadline and len(transcript) <= 3, transcript
        if select.select([listener], [], [], 0.04)[0]:
            with listener.accept()[0] as conn:
                conn.settimeout(c.TIMEOUT)
                frame = read_command(conn)
                reply = raw(c, upstream, frame)
                transcript.append((frame, reply))
                conn.sendall(reply)
        else:
            counters = stats(c, port)
            if not counters["pending"]:
                return transcript, counters


@contextlib.contextmanager
def proxy():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(8)
        listener.settimeout(10)
        yield listener


def fill(key, value):
    return [(command(b"GET", key), NULL), (command(b"SET", key, value), b"+OK\r\n"),
            (command(b"GET", key), bulk(value))]


def observed(c, engine, archive, peer):
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        base = Path(tmp)
        root, store = base / "root", base / "store"
        root.mkdir()
        store.mkdir()
        for n, value in enumerate([b"old", b"new"], 1):
            c.generation(root, n, {"r7": ("core", 7, "success", {"log": value})})
        c.publish(root, 1)
        with writer(c, peer, engine, store) as upstream, proxy() as listener, c.server(
                archive, engine, root, publishing=True, peer=listener.getsockname()[1]) as port:
            c.fetch(port, LOG, b"old")
            warm, first = drain(c, listener, port, upstream)
            c.fetch(port, LOG, b"old")
            repeat, second = drain(c, listener, port, upstream)
            c.verify((first["misses"], first["fills"], first["hits"], second["served"],
                      second["hits"], second["failed"]), (1, 1, 1, 1, 2, 0))
            c.publish(root, 2)
            c.fetch(port, "/refresh", {"generation": 2}, "POST")
            c.fetch(port, LOG, b"new")
            replacement, last = drain(c, listener, port, upstream)
            c.fetch(port, LOG + "?generation=1", b"old")
            records = [raw(c, upstream, command(b"GET", k))
                       for k in [b"1/r7/log", b"2/r7/log", b"r7/log"]]
            return warm, repeat, replacement, records, last


def differences(observation):
    warm, repeat, replacement, records, last = observation
    expected = [fill(b"1/r7/log", b"old"), [(command(b"GET", b"1/r7/log"), bulk(b"old"))],
                fill(b"2/r7/log", b"new"), [bulk(b"old"), bulk(b"new"), NULL], (2, 2, 3, 0)]
    actual = [warm, repeat, replacement, records,
              (last["misses"], last["fills"], last["hits"], last["conflicts"])]
    return [i for i, (got, want) in enumerate(zip(actual, expected)) if got != want]


def check(c, engine, archive, peer):
    good = observed(c, engine, archive, peer)
    c.verify(differences(good), [])
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        scratch = Path(tmp)
        for source in c.HERE.glob("*.vva"):
            shutil.copyfile(source, scratch / source.name)
        source = scratch / "cache.vva"
        original = source.read_text()
        assert original.count("{generation}/{run}/{file}") == 1
        source.write_text(original.replace("{generation}/{run}/{file}", "{run}/{file}"))
        bad = observed(c, engine, c.emit(scratch, function="cached"), peer)
    c.verify(differences(bad), [0, 1, 2, 3, 4])
    wrong = b"r7/log"
    hit = [(command(b"GET", wrong), bulk(b"old"))]
    c.verify(bad[:4], (fill(wrong, b"old"), hit, hit, [NULL, NULL, bulk(b"old")]))
    c.verify((bad[4]["failed"], bad[4]["conflicts"], bad[4]["fills"]), (0, 1, 1))
    print(engine, "wire GET 2/r7/log miss -> fill new, 1/r7/log=old; mutant GET r7/log=old,"
          " conflict=1, missing second record; repeat hit both", flush=True)
