"""Receipt inspection never registers a client or advances its sequence."""
from check import (OK, STREAM, bulk, client, envelope, replicated, request, same,
                   status, u64)
from compare import cas, stamped
from continuous import at, polling, pull, until, upstream
from receipts import packet
from rejoin import fetch


def lookup(suite):
    leader, follower = replicated(suite), replicated(suite)
    polling(follower, 10000)
    stream = u64(STREAM)
    identity = b"\xff\0" * 16
    history = [None]

    def inspect(c, n):
        c.ask(request(str(n).encode(), history[n]), b"RECEIPT", stream, identity)

    with suite.server(leader) as port, client(port) as writer:
        inspect(writer, 0)
        for bad in [b"", identity + b"!"]:
            writer.ask(b"-ERR command\r\n", b"RECEIPT", stream, bad)
        writer.ask(b"-ERR stream\r\n", b"RECEIPT", u64(STREAM + 1), identity)
        for n in range(1, 4):
            op = list(cas(n, (n - 1, b"INCR", b"x")))
            op[1] = identity
            raw = request(*op)
            reply = b"*1\r\n:%d\r\n" % n
            history.append(packet(raw, reply))
            writer.ask(reply, *op)
            inspect(writer, n)
            status(writer, 0, n)
            if n == 2:
                earlier = fetch(writer, 0)
        writer.ask(OK, b"CHECKPOINT")
        later = fetch(writer, 2)
        writer.ask(request(b"3", None), b"RECEIPT", stream, b"never")
        inspect(writer, 3)
        status(writer, 3, 3)
    # The receipt advanced, yet the replacement claims an older key counter.
    forged = stamped({b"x": b"3"}, 3, [(b"x", 1)], raw, reply)
    with upstream() as listener, suite.follow(follower, listener.getsockname()[1]) as port, \
            client(port) as reader:
        with pull(listener, 0) as link:
            inspect(reader, 0)
            link.sendall(earlier)
            at(reader, 2)
        inspect(reader, 2)
        saved = (follower / "replica").read_bytes()
        with pull(listener, 2) as link:
            link.sendall(bulk(envelope(3, image=forged)))
        with pull(listener, 2) as link:
            until(reader, b"SYNC", b"version-history")
            inspect(reader, 2)
            same((follower / "replica").read_bytes(), saved)
            link.sendall(later)
            at(reader, 3)
        inspect(reader, 3)
    with suite.server(leader) as port, client(port) as writer, \
            suite.follow(follower, port) as rp, client(rp) as reader:
        for conn in (writer, reader):
            inspect(conn, 3)
            status(conn, 3, 3)
        writer.ask(reply, *op)
        status(writer, 3, 3)
    suite.passed("26.lookup", "stream-bound receipt lookup, binary client 32/33, regression refusal and restart")
