from check import OK, STREAM, bulk, client, envelope, replicated, request, same, status, u64
from compare import cas, stamped
from receipts import once_frame, packet
from rejoin import fetch
from rotate import budget


def retained(suite):
    root = replicated(suite)
    budget(root, 2, 4096)
    (root / "pin").write_bytes(u64(1))
    follower = replicated(suite)
    frames = []
    images = {}
    with suite.server(root) as port, client(port) as writer:
        for n in range(1, 36):
            op = cas(n, (n-1, b"INCR", b"n"))
            raw = request(*op)
            reply = b"*1\r\n:%d\r\n" % n
            writer.ask(reply, *op)
            frames.append(once_frame(n, raw, reply))
            images[n] = stamped({b"n": str(n).encode()}, n, [(b"n", n)], raw, reply)
            if n == 1:
                with suite.follow(follower, port) as rp, client(rp) as reader:
                    reader.get(b"n", b"1")
            if n in [5, 33, 35]:
                base = n-1
                first = max(1, base-32)
                status(writer, base, n)
                for cursor in [first, base-1, base, n]:
                    same(fetch(writer, cursor), bulk(envelope(n, frames[cursor:])))
                same(fetch(writer, first-1), bulk(envelope(n, frames[base:], images[base])))
            if n in [33, 35]:
                with suite.follow(follower, port) as rp, client(rp) as reader:
                    reader.get(b"n", str(n).encode())
                    reader.ask(request(str(n).encode(), packet(raw, reply)),
                               b"RECEIPT", u64(STREAM), b"cas")
                    status(reader, n, n)
    with suite.server(root) as port, client(port) as writer:
        same(fetch(writer, 33), bulk(envelope(35, frames[34:], images[34])))
        same(fetch(writer, 34), bulk(envelope(35, frames[34:])))
    suite.passed("38.rotation", "pin, 32 retained, first expired, follower rejoin and restart reset")
