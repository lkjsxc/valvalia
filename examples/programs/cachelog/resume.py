"""A checkpoint is sufficient to resume both the subscriber and the sender."""
from atomic import group
from check import (OK, STREAM, bulk, client, envelope, frame, multi, read_resp,
                   replicated, request, same, status, u64)
from receipts import Model, once_frame
from rotate import budget

PAIR = group(1, (b"INCR", b"x"), (b"INCR", b"y"))
ONE = b"*2\r\n:1\r\n:1\r\n"
TWO = b"*2\r\n:2\r\n:2\r\n"
KEYS = [b"x", b"y"]


class History(Model):
    def __init__(self):
        super().__init__()
        self.positions = {}
        self.log = []

    def pair(self):
        raw = request(*PAIR)
        if b"tx" in self.latest:
            return self.latest[b"tx"][2]
        values = [int(self.rows.get(k, b"0")) + 1 for k in KEYS]
        self.rows.update(zip(KEYS, (str(n).encode() for n in values)))
        reply = b"*2\r\n" + b"".join(b":%d\r\n" % n for n in values)
        self.latest[b"tx"] = (1, raw, reply)
        self.log.append(once_frame(len(self.log) + 1, raw, reply))
        return reply

    def consume(self, reader, name):
        pos = self.positions.get(name, 0)
        reader.expect(bulk(self.log[pos]))
        self.positions[name] = pos + 1


def replay(suite, ir, fresh):
    root = replicated(suite)
    model = History()
    budget(root, 3, 8192)
    if not fresh:
        with suite.server(root, ir) as port, client(port) as c:
            for k in KEYS:
                c.ask(OK, b"SET", k, b"0")
                model.rows[k] = b"0"
                model.log.append(frame(len(model.log) + 1, 1, k, b"0"))
            model.positions["a"] = 2
            with client(port) as lost, client(port) as feed:
                feed.ask(OK, b"RESUME", u64(STREAM), b"2", b"1")
                lost.send(*PAIR)
                same(model.pair(), ONE)
                # The feed is a commit barrier. Lose the entire sender reply.
                model.consume(feed, "a")
                same(feed.reader.read(1), b"")
            same((root / "tail").read_bytes(), b"".join(model.log))
            c.ask(OK, b"SET", b"z", b"")
            model.log.append(frame(4, 1, b"z"))
            status(c, 3, 4)
    with suite.server(root, ir) as port, client(port) as c:
        expected = model.pair()
        c.send(*PAIR)
        c.send(b"MGET", *KEYS)
        c.send(b"STATUS")
        actual = tuple(read_resp(c.reader) for _ in range(3))
        same(actual, (expected, multi(model.rows, KEYS), bulk(b"0 1 1" if fresh else b"3 1 4")))
        if fresh:
            return
        image = model.image(3, STREAM)
        same((root / "snapshot").read_bytes(), image)
        same((root / "tail").read_bytes(), model.log[3])
        with client(port) as bad:
            bad.ask(b"-ERR subscription\r\n", b"RESUME", u64(STREAM + 1), b"3", b"1")
        with client(port) as stale:
            stale.ask(OK, b"RESUME", u64(STREAM), b"2", b"1")
            stale.expect(b"-ERR gap 3\r\n")
            same(stale.reader.read(1), b"")
        c.ask(bulk(envelope(4, model.log[3:], image)), b"PULL1", u64(STREAM), u64(2))
        model.positions["b"] = 4
        with client(port) as live, client(port) as caught:
            live.ask(OK, b"RESUME", u64(STREAM), b"3", b"2")
            caught.ask(OK, b"RESUME", u64(STREAM), b"4", b"1")
            model.consume(live, "a")
            c.ask(OK, b"SET", b"z", b"next")
            model.log.append(frame(5, 1, b"z", b"next"))
            for reader, name in [(live, "a"), (caught, "b")]:
                model.consume(reader, name)
                same(reader.reader.read(1), b"")
        same(model.positions, {"a": 5, "b": 5})


def resume(suite):
    replay(suite, suite.writer, True)
    replay(suite, suite.writer, False)
    suite.passed("14.resume", "lost pair reply, stream-bound resume, whole batch and checked gap recovery")
    mutant = suite.variant("drop-first", "checkpoint.vva",
                            "if !table.book.entries.is_empty() {",
                            "if table.book.entries.iter().any(|ticket| ticket.number != 1) {")
    replay(suite, mutant, True)
    try:
        replay(suite, mutant, False)
    except AssertionError as error:
        good = (ONE, multi(dict.fromkeys(KEYS, b"1"), KEYS), bulk(b"3 1 4"))
        bad = (TWO, multi(dict.fromkeys(KEYS, b"2"), KEYS), bulk(b"3 2 5"))
        same(str(error), f"expected {good!r}, got {bad!r}")
    else:
        raise AssertionError("rotation lost the only receipt undetected")
    suite.passed("14.mutant", "fresh control passed, missing sequence-1 receipt gave x=y=2 and cursor 5")
