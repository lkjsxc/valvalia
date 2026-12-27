"""Versions are per-key write counts since enrollment, including tombstones."""
from check import (OK, STREAM, bulk, client, replicated, request, seal, same,
                   snapshot, status, u64)
from receipts import once_frame, packet


def cas(seq, *commands):
    return (b"ONCE", b"cas", str(seq).encode(), b"CAS",
            *(request(*op, str(n).encode()) for n, *op in commands))


def stamped(rows, cursor, versions, raw, reply):
    plain = snapshot(rows, cursor, STREAM)
    body = b"CLS\3" + plain[4:20] + b"\1" + packet(raw, reply)
    body += bytes([len(versions)])
    for key, counter in versions:
        body += bytes([len(key)]) + key + u64(counter)
    return seal(body + plain[20:-4])


def compare(suite):
    root, follower = replicated(suite), replicated(suite)
    first = cas(1, (0, b"SET", b"x", b"8"), (0, b"INCR", b"x"), (0, b"INCR", b"y"))
    one = b"*3\r\n+OK\r\n:9\r\n:1\r\n"
    bad = cas(2, (2, b"DEL", b"x"), (1, b"INCR", b"y"), (3, b"INCR", b"x"))
    second = cas(2, (2, b"DEL", b"x"), (1, b"INCR", b"y"))
    two = b"*2\r\n:1\r\n:2\r\n"
    with suite.server(root) as port, client(port) as c:
        c.ask(one, *first)
        c.ask(one, *first)
        c.ask(b"-ERR version\r\n", *bad)
        c.get(b"x", b"9")
        c.get(b"y", b"1")
        status(c, 0, 1)
        same((root / "tail").read_bytes(), once_frame(1, request(*first), one))
        c.ask(two, *second)
        with suite.follow(follower, port) as rp, client(rp) as reader:
            for conn in (c, reader):
                conn.ask(bulk(b"3"), b"VERSION", b"x")
                conn.ask(bulk(b"2"), b"VERSION", b"y")
                conn.get(b"x", None)
                conn.get(b"y", b"2")
        c.ask(OK, b"CHECKPOINT")
    def image(versions):
        return stamped({b"y": b"2"}, 2, versions, request(*second), two)
    same((root / "snapshot").read_bytes(), image([(b"x", 3), (b"y", 2)]))
    with suite.server(root) as port, client(port) as c:
        c.ask(two, *second)
        c.ask(b"-ERR version\r\n", *cas(3, (0, b"INCR", b"x")))
        c.ask(b"*1\r\n:1\r\n", *cas(3, (3, b"INCR", b"x")))
        c.ask(b":2\r\n", b"INCR", b"x")
        c.ask(bulk(b"5"), b"VERSION", b"x")
        c.ask(OK, b"SET", b"z", b"")
        c.ask(b"-ERR untracked\r\n", b"VERSION", b"z")
        status(c, 2, 5)
    suite.passed("15.versions", "CAS repeated preconditions, no partial writes, tombstone across restart and replay")
    root = replicated(suite)
    for versions, reason in [([(b"x", 1)] * 2, "duplicate-version"), ([(b"x", 0)], "version"),
                             ([(bytes([i]), 1) for i in range(65)], "versions")]:
        (root / "snapshot").write_bytes(image(versions))
        suite.refused(root, reason)
    (root / "snapshot").write_bytes(image([(bytes([i]), 1) for i in range(63)] +
                                          [(b"x", 2**64 - 1)]))
    with suite.server(root) as port, client(port) as c:
        c.ask(b"-ERR versions\r\n", *cas(3, (0, b"INCR", b"q")))
        c.ask(b"-ERR version-limit\r\n", b"INCR", b"x")
        status(c, 2, 2)
    suite.passed("15.limits", "64/65 version entries, duplicate, zero and exhausted revision")
