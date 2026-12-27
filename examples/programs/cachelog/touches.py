"""Use an independent first-touch oracle for cache invalidation pages."""
from atomic import group
from check import OK, STREAM, bulk, client, replicated, same, status, u64
from compare import cas


def notice(cursor, *keys):
    return bulk(u64(cursor) + b"".join(bytes([len(k)]) + k for k in dict.fromkeys(keys)))


def subscribe(c, cursor, count, reply=OK, stream=STREAM):
    c.ask(reply, b"TOUCHES", u64(stream), str(cursor).encode(), str(count).encode())


def touches(suite):
    root = replicated(suite)
    keys = [bytes([i]) * 64 for i in range(4)]
    first = cas(1, *((0, b"SET", k, b"0") for k in keys))
    again = group(1, (b"INCR", keys[1]), (b"SET", keys[0], b"0"),
                  (b"INCR", keys[1]), (b"DEL", b"missing"))
    with suite.server(root) as port, client(port) as c:
        for cursor, count, stream in [(0, 0, STREAM), (0, 17, STREAM),
                                      (1, 1, STREAM), (0, 1, STREAM + 1)]:
            with client(port) as bad:
                subscribe(bad, cursor, count, b"-ERR subscription\r\n", stream)
        c.ask(b"*4\r\n" + OK * 4, *first)
        with client(port) as sub:
            subscribe(sub, 0, 2)
            sub.expect(notice(1, *keys))
            for _ in range(2):
                c.ask(b"*4\r\n:1\r\n+OK\r\n:2\r\n:0\r\n", *again)
            sub.expect(notice(2, keys[1], keys[0], keys[1], b"missing"))
            same(sub.reader.read(1), b"")
        c.ask(b"-ERR version\r\n", *cas(2, (1, b"INCR", keys[1])))
        with client(port) as drop:
            subscribe(drop, 2, 2)
            c.ask(OK, b"SET", b"plain", b"hidden")
            partial = notice(3, b"plain")[:-1]
            same(drop.reader.read(len(partial)), partial)
        status(c, 0, 3)
    with suite.server(root) as port, client(port) as c, client(port) as replay:
        subscribe(replay, 2, 1)
        replay.expect(notice(3, b"plain"))
        same(replay.reader.read(1), b"")
        c.ask(OK, b"CHECKPOINT")
        with client(port) as stale:
            subscribe(stale, 2, 1)
            stale.expect(b"-ERR gap 3\r\n")
        for i in range(16):
            c.ask(b":%d\r\n" % (i + 1), b"INCR", b"n")
        with client(port) as page:
            subscribe(page, 3, 16)
            for i in range(4, 20):
                page.expect(notice(i, b"n"))
            same(page.reader.read(1), b"")
        status(c, 3, 19)
    suite.passed("24.touches", "touched keys in first-use order, retry, split reply, gap and 16/17 page bound")
