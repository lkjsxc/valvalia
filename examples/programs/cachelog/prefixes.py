"""One cursor per consumer. Prefix overlap never duplicates a grouped record."""
from atomic import group
from check import OK, STREAM, bulk, client, frame, replicated, request, same, status, u64
from receipts import once_frame
from rotate import budget


def watch(c, cursor, count, *keys, reply=OK):
    c.ask(reply, b"WATCH", u64(STREAM), str(cursor).encode(), str(count).encode(), *keys)


def prefixes(suite):
    root = replicated(suite)
    budget(root, 4, 20000)
    both = group(1, (b"SET", b"ab", b"!"), (b"INCR", b"c"))
    reply = b"*2\r\n+OK\r\n:1\r\n"
    commit = once_frame(2, request(*both), reply)
    with suite.server(root) as port, client(port) as c, client(port) as slow:
        watch(slow, 0, 3, b"a", b"ab")
        with client(port) as other:
            watch(other, 0, 2, b"c")
            c.ask(OK, b"SET", b"unrelated", b"")
            c.ask(reply, *both)
            c.ask(reply, *both)
            other.expect(bulk(commit))
            # The second connection drops after an entire batch.
        with client(port) as again:
            watch(again, 2, 1, b"c")
            data = b"n" * 4096
            c.ask(OK, b"SET", b"abc", data)
            c.ask(OK, b"SET", b"ab", data)
            c.ask(OK, b"SET", b"cc", b"")
            again.expect(bulk(frame(5, 1, b"cc")))
            same(again.reader.read(1), b"")
            status(c, 4, 5)
        for record in (commit, frame(3, 1, b"abc", data), frame(4, 1, b"ab", data)):
            slow.expect(bulk(record))
        same(slow.reader.read(1), b"")
        with client(port) as stale:
            watch(stale, 3, 1, b"a")
            stale.expect(b"-ERR gap 4\r\n")
        for bad in [(), (b"",), (b"x" * 65,), (b"x",) * 5]:
            with client(port) as conn:
                watch(conn, 4, 1, *bad, reply=b"-ERR subscription\r\n")
        with client(port) as end:
            watch(end, 4, 1, b"x" * 64, b"cc", b"p", b"q")
            end.expect(bulk(frame(5, 1, b"cc")))
    suite.passed("17.prefix", "overlap, slow reader, whole commit, reconnect at ID 2, gap and prefix limits")
