"""Independent retry-record and per-client oracle."""
import io
import shutil
import struct
import subprocess

from check import (HERE, OK, TIMEOUT, bulk, client, read_resp, request, run,
                   same, seal, snapshot, status)


def packet(raw, reply):
    return struct.pack(">I", len(raw)) + raw + struct.pack(">I", len(reply)) + reply


def once_frame(cursor, raw, reply):
    body = struct.pack(">QB", cursor, 4) + packet(raw, reply)
    return seal(struct.pack(">II", len(body), 0xffffffff ^ len(body)) + body)


def packets(data, base=0):
    while data:
        n, mask, cursor, op = struct.unpack_from(">IIQB", data)
        same((mask, cursor, op), (0xffffffff ^ n, base + 1, 4))
        raw_len, = struct.unpack_from(">I", data, 17)
        raw = data[21:21 + raw_len]
        stream = io.BytesIO(raw)
        same(read_resp(stream), raw)
        reply_len, = struct.unpack_from(">I", data, 21 + raw_len)
        reply = data[25 + raw_len:25 + raw_len + reply_len]
        same(data[:12 + n], once_frame(cursor, raw, reply))
        yield raw, reply
        data = data[12 + n:]
        base += 1


class Model:
    def __init__(self):
        self.rows = {}
        self.latest = {}
        self.records = []

    def accept(self, who, seq, *op):
        raw = request(b"ONCE", who, str(seq).encode(), *op)
        n, old, result = self.latest.get(who, (0, None, None))
        if seq == n:
            return result if raw == old else b"-ERR conflict\r\n"
        if seq < n:
            return b"-ERR forgotten\r\n"
        if seq > n + 1:
            return b"-ERR sequence\r\n" if n else b"-ERR fresh\r\n"
        if not n and len(self.latest) == 16:
            return b"-ERR clients\r\n"
        key = op[1]
        if op[0] == b"INCR":
            try:
                value = int(self.rows.get(key, b"0")) + 1
            except ValueError:
                return b"-ERR counter\r\n"
            self.rows[key] = str(value).encode()
            result = b":%d\r\n" % value
        elif op[0] == b"SET":
            self.rows[key] = op[2]
            result = OK
        else:
            same(op[0], b"DEL")
            result = b":%d\r\n" % (self.rows.pop(key, None) is not None)
        self.records.append((raw, result))
        self.latest[who] = (seq, raw, result)
        return result

    def ask(self, conn, who, seq, *op):
        conn.ask(self.accept(who, seq, *op), b"ONCE", who, str(seq).encode(), *op)

    def image(self, cursor, stream=0):
        plain = snapshot(self.rows, cursor, stream)
        if not self.latest:
            return plain
        book = bytes([len(self.latest)]) + b"".join(
            packet(raw, result) for _, raw, result in self.latest.values())
        return seal(b"CLS\x02" + plain[4:20] + book + plain[20:-4])


def lost(suite, ir, seq):
    root = suite.fresh()
    with suite.server(root, ir) as port, client(port) as monitor:
        monitor.ask(OK, b"SET", b"n", b"7")
        with client(port) as writer:
            writer.send(b"ONCE", b"A", b"1", b"INCR", b"n")
            # Wait for post-sync visibility but never read the first reply.
            for _ in range(100):
                monitor.send(b"GET", b"n")
                if read_resp(monitor.reader) == bulk(b"8"):
                    break
            else:
                raise AssertionError("commit not observed")
        status(monitor, 0, 2)
        with client(port) as c:
            c.send(b"ONCE", b"A", str(seq).encode(), b"INCR", b"n")
            result = read_resp(c.reader)
            c.send(b"GET", b"n")
            value = read_resp(c.reader)
            c.send(b"STATUS")
            cursor = read_resp(c.reader)
    n = str(7 + seq).encode()
    same((result, value, cursor), (b":" + n + b"\r\n", bulk(n),
                                  bulk(b"0 %d %d" % (1 + seq, 1 + seq))))


def settlement(suite):
    good = HERE / "receipt_test.vva"
    same(run(*suite.command(good), "--grant", "out"), packet(b"ok", b"8"))
    bad = suite.fresh()
    shutil.copy(good, bad)
    module = HERE / "packet.vva"
    (bad / module.name).write_text(module.read_text().replace("hole.give_up(&mut packet);", ""))
    result = subprocess.run([suite.compiler, "check", bad / good.name],
                            capture_output=True, timeout=TIMEOUT)
    if not result.returncode or b"E_OBLIGATION cannot drop hole" not in result.stderr:
        raise AssertionError(result)
    suite.passed("6.packet", "receipt settlement and " + result.stderr.decode().splitlines()[0])


def retry_control(suite):
    settlement(suite)
    lost(suite, suite.writer, 1)
    lost(suite, suite.writer, 2)
    mutant = suite.variant("retry-twice", "database.vva",
                           "Ok(Some(saved)) => { out.extend_from_slice(&saved); return; }",
                           "Ok(Some(_)) => {}")
    lost(suite, mutant, 2)
    try:
        lost(suite, mutant, 1)
    except AssertionError as error:
        expected = (b":8\r\n", bulk(b"8"), bulk(b"0 2 2"))
        wrong = (b":9\r\n", bulk(b"9"), bulk(b"0 3 3"))
        same(str(error), f"expected {expected!r}, got {wrong!r}")
        suite.passed("6.lost", f"lost reply and A2 control, rejected A1 mutant for {error}")
    else:
        raise AssertionError("exact retry mutant survived")


def retries(suite):
    retry_control(suite)
    root = suite.fresh()
    model = Model()
    with suite.server(root) as port, client(port) as c:
        model.ask(c, b"A", 1, b"INCR", b"n")
        model.ask(c, b"B", 1, b"SET", b"n", b"?")
        model.ask(c, b"A", 1, b"INCR", b"n")
        model.ask(c, b"A", 1, b"DEL", b"n")
        c.ask(b"-ERR conflict\r\n", b"ONCE", b"A", b"01", b"INCR", b"n")
        model.ask(c, b"A", 2, b"INCR", b"n")
        model.ask(c, b"A", 3, b"DEL", b"n")
        model.ask(c, b"B", 2, b"DEL", b"n")
        model.ask(c, b"A", 2, b"INCR", b"n")
        model.ask(c, b"C", 2, b"DEL", b"n")
        for i in range(15):
            model.ask(c, bytes([i]), 1, b"SET", b"k", bytes([i]))
        status(c, 0, len(model.records))
    original = (root / "tail").read_bytes()
    same(list(packets(original)), model.records)
    with suite.server(root) as port, client(port) as c:
        model.ask(c, b"A", 1, b"INCR", b"n")
        model.ask(c, b"B", 2, b"DEL", b"n")
        model.ask(c, b"A", 2, b"INCR", b"n")
        for key, value in model.rows.items():
            c.get(key, value)
        status(c, 0, len(model.records))
    same((root / "tail").read_bytes(), original)
    (root / "tail").write_bytes(once_frame(1, model.records[0][0], b":9\r\n"))
    suite.refused(root, "replay")
    suite.passed("6.history", "exact requests, replayed replies, forgotten, fresh, 16/17 clients, forged reply")
