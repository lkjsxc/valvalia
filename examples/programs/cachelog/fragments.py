"""Interleave incomplete outer requests and verify both committed wire copies."""
from check import OK, client, multi, request, same, status
from receipts import once_frame, packets


def fragments(suite):
    left = request(b"SET", b"a", b"7") + request(b"INCR", b"a")
    right = request(b"SET", b"b", b"\0\xff") + request(b"DEL", b"z")
    join = (b"ONCE", b"p", b"1", b"JOIN", left, right)
    other = (b"ONCE", b"q", b"1", b"JOIN", request(b"INCR", b"c"), request(b"INCR", b"c"))
    raw, side = request(*join), request(*other)
    result = b"*4\r\n+OK\r\n:8\r\n+OK\r\n:0\r\n"
    two = b"*2\r\n:1\r\n:2\r\n"
    root = suite.fresh()
    with suite.server(root) as port, client(port) as a, client(port) as b, client(port) as reader:
        for first, second in [(left, right[:-1]), (b"", right), (left, right + request(b"DEL", b"c")),
                              (left, request(b"GET", b"a"))]:
            a.ask(b"-ERR command\r\n", *join[:4], first, second)
        for n in range(len(raw) - 1):
            a.sock.sendall(raw[n:n + 1])
            if n < len(side) - 1:
                b.sock.sendall(side[n:n + 1])
        status(reader, 0, 0)
        b.sock.sendall(side[-1:])
        b.expect(two)
        a.sock.sendall(raw[-1:])
        a.expect(result)
        for c in (a, b):
            c.ask(multi({b"a": b"8", b"b": b"\0\xff", b"c": b"2"}, [b"a", b"b", b"c"]),
                  b"MGET", b"a", b"b", b"c")
        a.ask(result, *join)
        b.ask(two, *other)
        status(reader, 0, 2)
    tail = (root / "tail").read_bytes()
    same(tail, once_frame(1, side, two) + once_frame(2, raw, result))
    same(list(packets(tail)), [(side, two), (raw, result)])
    with suite.server(root) as port, client(port) as c:
        c.ask(result, *join)
        c.ask(two, *other)
        c.ask(OK, b"CHECKPOINT")
    suite.passed("16.join", "two JOIN pipelines, bytewise sends, malformed last group and refill after release")
