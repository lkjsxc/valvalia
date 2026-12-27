"""Drive real follower sockets through bounded, externally ordered transfers."""
import contextlib
import socket
import struct
import time

from check import (OK, STREAM, TIMEOUT, bulk, client, envelope, frame, read_resp,
                   replica_bytes, replicated, same, snapshot, status, u64)


def polling(root, timeout=2000, period=30):
    (root / "poll").write_bytes(struct.pack(">II", timeout, period))


def until(c, command, expected):
    end = time.monotonic() + TIMEOUT
    while time.monotonic() < end:
        c.send(command)
        value = read_resp(c.reader)
        if value == bulk(expected):
            return
        time.sleep(.02)
    raise AssertionError((command, expected, value))


def at(c, cursor):
    until(c, b"STATUS", b"%d 0 %d" % (cursor, cursor))


@contextlib.contextmanager
def upstream():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(4)
        listener.settimeout(TIMEOUT)
        yield listener


@contextlib.contextmanager
def pull(listener, cursor):
    with listener.accept()[0] as conn:
        conn.settimeout(TIMEOUT)
        with conn.makefile("rb") as request:
            same(read_resp(request), b"*3\r\n" + bulk(b"PULL1") + bulk(u64(STREAM)) + bulk(u64(cursor)))
            yield conn


def continuous(suite):
    root = replicated(suite)
    polling(root, 1200)
    rows = {b"n": b"33"}
    records = [frame(i, 3, b"n") for i in range(1, 34)]
    with upstream() as listener, suite.follow(root, listener.getsockname()[1]) as port, \
            client(port) as a, client(port) as b:
        with pull(listener, 0) as sock:
            raw = bulk(envelope(33, records))
            sock.sendall(raw[:-6])
            for reader in (a, b):
                status(reader, 0, 0)
                reader.get(b"n", None)
            sock.sendall(raw[-6:])
            at(a, 33)
        b.get(b"n", b"33")
        old = replica_bytes(rows, 33, records[-32:])
        same((root / "replica").read_bytes(), old)
        with pull(listener, 33) as stalled:
            stalled.sendall(b"$99\r\nCLP")
            b.get(b"n", b"33")
            same(stalled.recv(1), b"")
            until(a, b"SYNC", b"timeout")
        with pull(listener, 33) as partial:
            partial.sendall(bulk(envelope(34, [frame(34, 3, b"n")]))[:-1])
        with pull(listener, 33) as duplicate:
            until(b, b"SYNC", b"short-reply")
            duplicate.sendall(bulk(envelope(34, [records[0], frame(34, 3, b"n")])))
        with pull(listener, 33) as compact:
            until(a, b"SYNC", b"unverifiable")
            b.get(b"n", b"33")
            same((root / "replica").read_bytes(), old)
            image = snapshot({b"n": b"40"}, 40, STREAM)
            compact.sendall(bulk(envelope(41, [frame(41, 3, b"n")], image)))
            at(a, 41)
            b.get(b"n", b"41")
        same((root / "replica").read_bytes(),
             replica_bytes({b"n": b"41"}, 41, [frame(41, 3, b"n")]))
    suite.passed("8.stalled", "split view, stalled transfer, retry, unverified old ID refused, snapshot resumes")

    leader = replicated(suite)
    root = replicated(suite)
    polling(root)
    with suite.server(leader) as wp, client(wp) as writer, suite.follow(root, wp) as rp, \
            client(rp) as reader:
        writer.ask(OK, b"SET", b"k", b"first")
        at(reader, 1)
        reader.get(b"k", b"first")
        writer.ask(OK, b"ONCE", b"A", b"1", b"SET", b"k", b"second")
        writer.ask(OK, b"CHECKPOINT")
        writer.ask(b":1\r\n", b"INCR", b"x")
        at(reader, 3)
        reader.get(b"k", b"second")
        reader.get(b"x", b"1")
        reader.ask(b"-ERR readonly\r\n", b"ONCE", b"A", b"1", b"SET", b"k", b"second")
    with suite.server(leader) as wp, suite.follow(root, wp) as rp, client(rp) as reader:
        status(reader, 3, 3)
        reader.get(b"x", b"1")
    suite.passed("8.real", "recurring pulls from real leader, receipt checkpoint, read-only restart")
