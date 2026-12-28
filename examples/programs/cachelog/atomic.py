"""Whole-message retries and all-or-nothing multi-key publication."""
from check import OK, client, multi, replicated, request, same, status
from continuous import at, polling
from receipts import once_frame


def group(seq, *operations):
    return (b"ONCE", b"tx", str(seq).encode(), b"BATCH",
            *(request(*op) for op in operations))


def atomic(suite):
    root = replicated(suite)
    replica = replicated(suite)
    polling(replica)
    first = group(1, (b"SET", b"a", b"7"), (b"INCR", b"a"),
                  (b"SET", b"b", b"?"), (b"DEL", b"missing"))
    reply = b"*4\r\n+OK\r\n:8\r\n+OK\r\n:0\r\n"
    rows = {b"a": b"8", b"b": b"?"}
    keys = [b"a", b"b", b"missing"]
    second = group(2, (b"DEL", b"b"), (b"INCR", b"a"))
    next_reply = b"*2\r\n:1\r\n:9\r\n"
    with suite.server(root) as port, client(port) as c, client(port) as other:
        c.ask(b"-ERR command\r\n", *first, request(b"INCR", b"fifth"))
        c.ask(b"-ERR command\r\n", *first[:-1], request(b"INCR", b"x")[:-1])
        c.ask(reply, *first)
        c.ask(reply, *first)
        c.ask(b"-ERR conflict\r\n", *first[:-1])
        c.ask(b"-ERR counter\r\n", *group(2, (b"DEL", b"a"), (b"INCR", b"b")))
        other.ask(multi(rows, keys), b"MGET", *keys)
        status(c, 0, 1)
        same((root / "tail").read_bytes(), once_frame(1, request(*first), reply))
        with suite.follow(replica, port) as rp, client(rp) as reader:
            at(reader, 1)
            reader.ask(multi(rows, keys), b"MGET", *keys)
        c.ask(OK, b"CHECKPOINT")
    with suite.server(root) as port, client(port) as c:
        c.ask(reply, *first)
        status(c, 1, 1)
        c.ask(next_reply, *second)
        c.ask(b"-ERR forgotten\r\n", *first)
        status(c, 1, 2)
        same((root / "tail").read_bytes(), once_frame(2, request(*second), next_reply))
    with suite.server(root) as port, client(port) as c, suite.follow(replica, port) as rp, \
            client(rp) as reader:
        c.ask(next_reply, *second)
        at(reader, 2)
        for conn in (reader, c):
            conn.ask(multi({b"a": b"9"}, keys), b"MGET", *keys)
    suite.passed("11.atomic", "one receipt for four operations, transactional counter failure, replay and replication")

    # Exact wire bounds include the inner and outer RESP headers.
    root = replicated(suite)

    def payload(size):
        return request(b"SET", b"k", b"x" * size)

    maximum = payload(4096 - len(payload(1000)) + 1000)
    same(len(maximum), 4096)

    def pair(n):
        return (b"ONCE", b"T" * 32, b"1", b"BATCH", maximum, payload(n))

    size = 4352 - len(request(*pair(100))) + 100
    limit = pair(size)
    same(len(request(*pair(size + 1))), 4353)
    same(len(request(*limit)), 4352)
    result = b"*2\r\n+OK\r\n+OK\r\n"
    with suite.server(root) as port, client(port) as c:
        c.ask(b"-ERR command\r\n", b"ONCE", b"T" * 33, b"1", b"BATCH", maximum)
        c.ask(b"-ERR command\r\n", b"ONCE", b"T", b"1", b"BATCH")
        c.ask(b"-ERR command\r\n", *pair(size + 1))
        status(c, 0, 0)
        c.ask(result, *limit)
        c.ask(result, *limit)
        same((root / "tail").read_bytes(), once_frame(1, request(*limit), result))
        with client(port) as invalid:
            invalid.ask(b"-ERR frame\r\n", b"ONCE", b"X", b"1", b"BATCH", maximum + b"!")
        status(c, 0, 1)
    with suite.server(root) as port, client(port) as c:
        c.ask(result, *limit)
        c.ask(b"*1\r\n:1\r\n", *group(1, (b"DEL", b"k")))
        status(c, 0, 2)
    suite.passed("11.limits", "4096-byte inner array, 4352-byte receipt, 32-byte client and first rejections")
