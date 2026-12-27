"""Independent cuts at physical and configured journal boundaries."""
import struct

from check import (OK, STREAM, client, frame, parse_log, replicated, request,
                   same, snapshot, status)
from receipts import Model, once_frame


def budget(root, count, size):
    (root / "rotation").write_bytes(struct.pack(">II", count, size))


def rotations(suite):
    root = replicated(suite)
    budget(root, 2, 1000)
    model = Model()
    old = b""
    with suite.server(root) as port, client(port) as c:
        for i in range(1, 9):
            if i > 1 and i % 2:
                old = model.image(i - 1, STREAM)
            name = b"A" if i == 1 else b"B"
            model.ask(c, name, max(1, i - 1), b"INCR", b"n")
            base = ((i - 1) // 2) * 2
            status(c, base, i)
            if base:
                same((root / "snapshot").read_bytes(), old)
            same((root / "tail").read_bytes(), b"".join(
                once_frame(n, *model.records[n - 1]) for n in range(base + 1, i + 1)))
        model.ask(c, b"A", 1, b"INCR", b"n")
        status(c, 6, 8)
    with suite.server(root) as port, client(port) as c:
        model.ask(c, b"A", 1, b"INCR", b"n")
        model.ask(c, b"B", 1, b"INCR", b"n")
        c.get(b"n", b"8")
        status(c, 6, 8)
        model.ask(c, b"B", 8, b"INCR", b"n")
        status(c, 8, 9)
    tail = root / "tail"
    body = tail.read_bytes()
    tail.write_bytes(body[:-1] + bytes([body[-1] ^ 1]))
    suite.refused(root, "checksum")
    suite.passed("7.receipt", "three receipt rotations, replay, forgotten high-water mark and corruption")

    root = suite.fresh()
    budget(root, 256, 46)
    with suite.server(root) as port, client(port) as c:
        for i in range(1, 4):
            c.ask(b":%d\r\n" % i, b"INCR", b"n")
            status(c, 0 if i <= 2 else 2, i)
        c.ask(b"-ERR record-size 47 0\r\n", b"SET", b"n", b"x" * 24)
        status(c, 2, 3)
        c.ask(OK, b"SET", b"n", b"x" * 23)
        status(c, 3, 4)
    same((root / "snapshot").read_bytes(), snapshot({b"n": b"3"}, 3))
    same((root / "tail").read_bytes(), frame(4, 1, b"n", b"x" * 23))
    for count, size in [(257, 46), (0, 46), (1, 22), (256, 1070593)]:
        budget(root, count, size)
        suite.refused(root, "rotation")
    suite.passed("7.bytes", "byte budget equality, next rotation, oversized request, invalid policy")

    root = suite.fresh()
    budget(root, 256, 1070592)
    with suite.server(root) as port, client(port) as c:
        c.sock.sendall(request(b"INCR", b"n") * 256)
        for i in range(1, 257):
            c.expect(b":%d\r\n" % i)
        status(c, 0, 256)
        raw = (root / "tail").read_bytes()
        same(raw, b"".join(frame(n, 3, b"n") for n in range(1, 257)))
        same(parse_log(raw)[256], {b"n": b"256"})
        for i in range(257, 262):
            c.ask(b":%d\r\n" % i, b"INCR", b"n")
        status(c, 256, 261)
    same((root / "snapshot").read_bytes(), snapshot({b"n": b"256"}, 256))
    same((root / "tail").read_bytes(), b"".join(frame(n, 3, b"n") for n in range(257, 262)))
    with suite.server(root) as port, client(port) as c:
        c.get(b"n", b"261")
        status(c, 256, 261)
    suite.passed("7.count", "261 consecutive acknowledged increments, 256 physical slots and reopen")
