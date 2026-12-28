"""Finite live subscriptions, exact raw receipts and explicit history gaps."""
from check import (OK, STREAM, bulk, client, envelope, frame, manifest, replicated,
                   request, same, snapshot, status, u64)
from receipts import once_frame
from rotate import budget


def subscriptions(suite):
    root = replicated(suite)
    budget(root, 16, 8192)
    with suite.server(root) as port, client(port) as writer, client(port) as live:
        live.ask(OK, b"SUBSCRIBE", b"0", b"16")
        mutation = (b"ONCE", b"s", b"1", b"INCR", b"n")
        writer.ask(b":1\r\n", *mutation)
        writer.ask(b":1\r\n", *mutation)
        live.expect(bulk(once_frame(1, request(*mutation), b":1\r\n")))
        for n in range(2, 17):
            writer.ask(b":%d\r\n" % n, b"INCR", b"n")
            live.expect(bulk(frame(n, 3, b"n")))
        same(live.reader.read(1), b"")
        for cursor, limit in [(b"0", b"17"), (b"0", b"0"), (b"17", b"1")]:
            with client(port) as c:
                c.ask(b"-ERR subscription\r\n", b"SUBSCRIBE", cursor, limit)
                same(c.reader.read(1), b"")
        writer.ask(b":17\r\n", b"INCR", b"n")
        status(writer, 16, 17)
        with client(port) as stale:
            stale.ask(OK, b"SUBSCRIBE", b"15", b"2")
            stale.expect(b"-ERR gap 16\r\n")
            same(stale.reader.read(1), b"")
        with client(port) as recent:
            recent.ask(OK, b"SUBSCRIBE", b"16", b"2")
            recent.expect(bulk(frame(17, 3, b"n")))
            writer.ask(OK, b"SET", b"key", b"\x00\xff")
            recent.expect(bulk(frame(18, 1, b"key", b"\x00\xff")))
            same(recent.reader.read(1), b"")
        writer.get(b"n", b"17")
    suite.passed("12.live", "live 16-frame subscription, no duplicate on retry, gap and bounded resume")

    # Force the gap during a live wait, independent of packet boundaries.
    # IMPORT publishes checkpoint one without ever adding a tail frame.
    root = replicated(suite)
    (root / "import.ccm").write_bytes(manifest({b"k": b"7"}))
    with suite.server(root) as port, client(port) as writer, client(port) as waiting:
        waiting.ask(OK, b"SUBSCRIBE", b"0", b"1")
        writer.ask(OK, b"IMPORT")
        waiting.expect(b"-ERR gap 1\r\n")
        same(waiting.reader.read(1), b"")
        image = snapshot({b"k": b"7"}, 1, STREAM)
        writer.ask(bulk(envelope(1, image=image)), b"PULL1", u64(STREAM), u64(0))
        with client(port) as resumed:
            resumed.ask(OK, b"SUBSCRIBE", b"1", b"1")
            writer.ask(b":8\r\n", b"INCR", b"k")
            resumed.expect(bulk(frame(2, 3, b"k")))
            same(resumed.reader.read(1), b"")
    suite.passed("12.gap", "live gap across checkpoint import, resume at first available ID")
