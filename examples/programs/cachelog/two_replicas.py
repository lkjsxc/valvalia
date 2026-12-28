"""Deliver real cuts to two independent polling followers in a scripted order."""
from check import (OK, STREAM, bulk, client, envelope, replicated, request, same,
                   seal, status, u64)
from compare import cas, stamped
from continuous import at, polling, pull, until, upstream
from receipts import once_frame
from rejoin import fetch
from rotate import budget

KEYS = (b"x", b"y")


def observed(cursor, version, value):
    return request(u64(STREAM), str(cursor).encode(), version, value, version, value)


def two_replicas(suite):
    leader, left, right = replicated(suite), replicated(suite), replicated(suite)
    polling(left, 10000)
    polling(right, 10000)
    budget(leader, 2, 8192)
    log = []
    images = {}
    positions = {left: 0, right: 0}

    def inspect(c, cursor):
        n = str(cursor).encode()
        c.ask(observed(cursor, n, n if cursor else None), b"OBSERVE", *KEYS)

    def commit(c):
        seq = len(log) + 1
        op = cas(seq, *((seq - 1, b"INCR", k) for k in KEYS))
        reply = b"*2\r\n" + (b":%d\r\n" % seq) * 2
        c.ask(reply, *op)
        c.ask(reply, *op)
        raw = request(*op)
        log.append(once_frame(seq, raw, reply))
        images[seq] = stamped(dict.fromkeys(KEYS, str(seq).encode()), seq,
                              [(k, seq) for k in KEYS], raw, reply)
        base = (seq - 1) // 2 * 2
        status(c, base, seq)
        inspect(c, seq)
        same((leader / "tail").read_bytes(), b"".join(log[base:]))
        if base:
            same((leader / "snapshot").read_bytes(), images[base])

    def deliver(writer, destination, partial=False):
        root, listener, reader = destination
        cursor = positions[root]
        last = len(log)
        base = (last - 1) // 2 * 2
        payload = fetch(writer, cursor)
        same(payload, bulk(envelope(last, log[max(base, cursor):],
                                    images[base] if cursor < base else b"")))
        with pull(listener, cursor) as wire:
            wire.sendall(payload[:len(payload)//2] if partial else payload)
        if partial:
            until(reader, b"SYNC", b"short-reply")
        else:
            positions[root] = last
            at(reader, last)
        inspect(reader, positions[root])

    with suite.server(leader) as port, client(port) as writer, upstream() as la, upstream() as lb, \
            suite.follow(left, la.getsockname()[1]) as pa, client(pa) as a, \
            suite.follow(right, lb.getsockname()[1]) as pb, client(pb) as b:
        first, second = (left, la, a), (right, lb, b)
        commit(writer)
        deliver(writer, first)
        deliver(writer, second, partial=True)
        commit(writer)
        deliver(writer, second)
        deliver(writer, first, partial=True)
        commit(writer)
        deliver(writer, first)
        inspect(b, 2)
        commit(writer)
        deliver(writer, second, partial=True)
        inspect(a, 3)
        commit(writer)
        deliver(writer, first, partial=True)
        deliver(writer, second)
        deliver(writer, first)
        same(positions, {left: 5, right: 5})
    expected = seal(b"CLF\1" + len(images[5]).to_bytes(4, "big") + b"\1" + images[5] + log[4])
    for root in (left, right):
        same((root / "replica").read_bytes(), expected)
        with upstream() as listener, suite.follow(root, listener.getsockname()[1]) as port, \
                client(port) as reader:
            inspect(reader, 5)
            with pull(listener, 5):
                reader.ask(b"-ERR command\r\n", b"OBSERVE", *([b"x"] * 8))
                reader.ask(request(u64(STREAM), b"5", *([b"5"] * 14)), b"OBSERVE", *([b"x"] * 7))
    with suite.server(leader) as port, client(port) as writer:
        writer.ask(OK, b"SET", b"plain", b"")
        writer.ask(request(u64(STREAM), b"6", None, b"", b"0", None), b"OBSERVE", b"plain", b"absent")
    suite.passed("25.observe", "independent partial pulls and two compactions converge byte-for-byte at 5, restart and OBSERVE")
