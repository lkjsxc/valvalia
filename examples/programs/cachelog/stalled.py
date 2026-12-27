"""Two rotated cuts, a newer ticket with a stale row, and an unchanged oracle."""
from check import (OK, STREAM, bulk, client, envelope, read_resp, replicated,
                   request, same, seal, status, u64)
from compare import cas, stamped
from continuous import at, polling, pull, until, upstream
from receipts import packet
from rejoin import fetch


def directory(root):
    return {p.name: p.read_bytes() for p in root.iterdir()}


def stalled(suite):
    packets = [None]
    images = [None]
    replies = [None]
    with suite.server(replicated(suite)) as port, client(port) as c:
        for n in range(1, 4):
            value = str(n).encode()
            op = cas(n, (n-1, b"SET", b"x", value))
            reply = b"*1\r\n" + OK
            c.ask(reply, *op)
            c.ask(OK, b"CHECKPOINT")
            images.append(stamped({b"x": value}, n, [(b"x", n)], request(*op), reply))
            packets.append(packet(request(*op), reply))
            replies.append(fetch(c, n-1))
            same(replies[n], bulk(envelope(n, image=images[n])))
    stale = stamped({b"x": b"1"}, 3, [(b"x", 1)], request(*op), reply)

    def inspect(root, c, n):
        saved = directory(root)
        number = str(n).encode()
        c.get(b"x", number)
        c.ask(request(u64(STREAM), number, number, number), b"OBSERVE", b"x")
        c.ask(request(number, packets[n]), b"RECEIPT", u64(STREAM), b"cas")
        c.ask(request(number, None), b"RECEIPT", u64(STREAM), b"new")
        status(c, n, n)
        same(directory(root), saved)
        same(saved["replica"], seal(b"CLF\1" + len(images[n]).to_bytes(4, "big")
                                    + b"\0" + images[n]))

    def seed(root, n):
        polling(root, 15000)
        with upstream() as listener, suite.follow(root, listener.getsockname()[1]) as port, \
                client(port) as reader, pull(listener, 0) as link:
            link.sendall(replies[n])
            at(reader, n)
            inspect(root, reader, n)

    def switch(root, ir, forgery):
        with upstream() as listener, suite.follow(root, listener.getsockname()[1], ir) as port, \
                client(port) as reader:
            with pull(listener, 2) as link:
                inspect(root, reader, 2)
                link.sendall(bulk(envelope(3, image=stale)) if forgery else replies[3])
            # The next request is a completion barrier regardless of the resulting cursor.
            with listener.accept()[0] as link, link.makefile("rb") as stream:
                n = 2 if forgery else 3
                inspect(root, reader, n)
                same(read_resp(stream), request(b"PULL1", u64(STREAM), u64(n)))
                until(reader, b"SYNC", b"version-history" if forgery else b"ok")

    left, right = replicated(suite), replicated(suite)
    seed(left, 1)
    seed(right, 2)
    with upstream() as listener, suite.follow(left, listener.getsockname()[1]) as port, \
            client(port) as reader, pull(listener, 1) as paused:
        inspect(left, reader, 1)
        switch(right, suite.follower, True)
        inspect(left, reader, 1)
        paused.sendall(replies[3])
        at(reader, 3)
        inspect(left, reader, 3)
    switch(right, suite.follower, False)
    suite.passed("29.inspect", "exact packets, versions, directory and null across rotation and restart")

    mutant = suite.variant("regressed", "catchup.vva", "n >= stamp.counter", "n >= 1",
                           entry="follower.vva")
    for forged in (False, True):
        root = replicated(suite)
        seed(root, 2)
        try:
            switch(root, mutant, forged)
        except AssertionError as error:
            if not forged:
                raise
            same(str(error), f"expected {bulk(b'2')!r}, got {bulk(b'1')!r}")
            same((root / "replica").read_bytes(), seal(b"CLF\1" + len(stale).to_bytes(4, "big")
                                                       + b"\0" + stale))
            suite.passed("29.stale", "weaker version check installed stale 1 instead of 2")
        else:
            if forged:
                raise AssertionError("regression escaped")
