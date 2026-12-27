"""Keep all five direct-form fallback sites live on the same durable path."""
from check import OK, STREAM, client, replicated, request, same, status, u64
from receipts import packet


def adapters(suite):
    leader, follower = replicated(suite), replicated(suite)
    op = (b"ONCE", b"\0", b"1", b"JOIN",
          request(b"SET", b"a", b"") + request(b"SET", b"b", b"\0"),
          request(b"DEL", b"absent") + request(b"INCR", b"n"))
    reply = b"*4\r\n" + OK + OK + b":0\r\n:1\r\n"
    for restart in [False, True]:
        with suite.server(leader) as port, client(port) as c:
            c.ask(reply, *op)
            if not restart:
                c.ask(OK, b"CHECKPOINT")
            with suite.follow(follower, port) as rp, client(rp) as f:
                before = (follower / "replica").read_bytes()
                for peer in (c, f):
                    peer.ask(request(b"1", packet(request(*op), reply)), b"RECEIPT", u64(STREAM), b"\0")
                    peer.get(b"a", b"")
                    peer.get(b"b", b"\0")
                    peer.get(b"absent", None)
                    peer.get(b"n", b"1")
                    status(peer, 1, 1)
                same((follower / "replica").read_bytes(), before)
    suite.passed("30.binary", "visitor, result, slice and stored status on JOIN and replay")
