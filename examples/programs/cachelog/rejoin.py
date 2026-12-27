"""Replay real captured leader replies with a deterministic break inside a batch."""
from atomic import group
from check import (OK, STREAM, bulk, client, envelope, multi, read_resp, replicated,
                   request, same, seal, status, u64)
from continuous import at, polling, pull, until, upstream
from receipts import once_frame
from resume import History, KEYS, ONE, PAIR


def fetch(c, cursor):
    c.send(b"PULL1", u64(STREAM), u64(cursor))
    return read_resp(c.reader)


def rejoin(suite):
    leader, replica = replicated(suite), replicated(suite)
    second = group(2, (b"INCR", b"x"), (b"INCR", b"y"))
    first = History()
    first.pair()
    model = History()
    model.pair()
    with suite.server(leader) as port, client(port) as c:
        c.ask(ONE, *PAIR)
        initial = fetch(c, 0)
        same(initial, bulk(envelope(1, first.log)))
        c.ask(b"*2\r\n:2\r\n:2\r\n", *second)
        delta = fetch(c, 1)
        model.rows = dict.fromkeys(KEYS, b"2")
        model.latest[b"tx"] = (2, request(*second), b"*2\r\n:2\r\n:2\r\n")
        c.ask(OK, b"CHECKPOINT")
        replacement = fetch(c, 1)
        marker = model.image(2, STREAM)
        same(replacement, bulk(envelope(2, image=marker)))
    polling(replica, 10000)
    # Same stream and cursor advance, but the known receipt has changed.
    wrong = History()
    wrong.rows = dict(model.rows)
    wrong.latest[b"tx"] = (1, request(*PAIR), b"*2\r\n:2\r\n:2\r\n")
    old = multi(first.rows, KEYS)
    with upstream() as listener, suite.follow(replica, listener.getsockname()[1]) as port, \
            client(port) as a, client(port) as b:
        with pull(listener, 0) as sock:
            sock.sendall(initial)
            at(a, 1)
        before = (replica / "replica").read_bytes()
        with pull(listener, 1) as sock:
            sock.sendall(delta[:len(delta)//2])
            a.ask(old, b"MGET", *KEYS)
        with pull(listener, 1) as sock:
            until(a, b"SYNC", b"short-reply")
            sock.sendall(bulk(envelope(2, image=wrong.image(2, STREAM))))
        with pull(listener, 1) as sock:
            until(b, b"SYNC", b"receipt-history")
            sock.sendall(replacement[:-1])
        with pull(listener, 1) as sock:
            until(a, b"SYNC", b"short-reply")
            sock.sendall(replacement[:-2])
            for reader in [a, b]:
                status(reader, 1, 1)
                reader.ask(old, b"MGET", *KEYS)
            same((replica / "replica").read_bytes(), before)
            sock.sendall(replacement[-2:])
            at(b, 2)
        a.ask(multi(model.rows, KEYS), b"MGET", *KEYS)
    same((replica / "replica").read_bytes(),
         seal(b"CLF\1" + len(marker).to_bytes(4, "big") + b"\0" + marker))
    with suite.server(leader) as port, suite.follow(replica, port) as rp, client(rp) as c:
        status(c, 2, 2)
        c.ask(multi(model.rows, KEYS), b"MGET", *KEYS)
    suite.passed("21.rejoin", "real batch break, wrong receipt history, short final packet, complete snapshot and restart")
