"""Drive a close-delimited local transfer service using real HTTP clients."""
import http.client
from pathlib import Path
import tempfile

from check_cache import LOG
from check_feed import sample


def get(c, port, path, fields, method="GET", fragment=False):
    with c.connect(port) as conn:
        wire = (f"{method} {path} HTTP/1.1\r\nHost: localhost\r\n" +
                "".join(f"{k}: {v}\r\n" for k, v in fields) + "\r\n").encode()
        stride = 3 if fragment else len(wire)
        for i in range(0, len(wire), stride):
            conn.sendall(wire[i:i+stride])
        with http.client.HTTPResponse(conn, method=method) as reply:
            reply.begin()
            headers = dict(reply.getheaders())
            assert len(headers) == len(reply.getheaders())
            data = reply.read()
            assert conn.recv(1) == b""
            return reply.status, headers, data


def tag(n, name="log"):
    return f'"{n}/r7/{name.encode().hex()}"'


def expected(n, data, code=200, span=None, name="log", head=False):
    headers = {"Connection": "close"}
    body = b""
    if code in (200, 206, 304, 416):
        headers.update({"ETag": tag(n, name), "Accept-Ranges": "bytes"})
        if code != 304:
            headers["Content-Type"] = "application/octet-stream"
    if code == 206:
        a, b = span
        body = data[a:b]
        headers["Content-Range"] = f"bytes {a}-{b-1}/{len(data)}"
    elif code == 416:
        headers["Content-Range"] = f"bytes */{len(data)}"
    elif code == 200:
        body = data
    if code != 304:
        headers["Content-Length"] = str(len(body))
    return code, headers, b"" if head else body


def ranges(c, engine, ir):
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        root = Path(tmp)
        runs = sample(1)
        data = b"a\0b\xff\rc"
        runs["r7"][3].update(log=data, empty=b"")
        runs["r7"][3]["café"] = data
        c.generation(root, 1, runs)
        c.publish(root, 1)
        with c.server(ir, engine, root, download=True) as port:
            for text, code, span in [
                ("0-0", 206, (0, 1)), ("1-4", 206, (1, 5)), ("5-", 206, (5, 6)),
                ("-1", 206, (5, 6)), ("-99", 206, (0, 6)), ("1-99", 206, (1, 6)),
                ("6-", 416, None), ("-0", 416, None), ("4-3", 400, None),
                ("1-2,3-4", 400, None), ("01-", 400, None), ("-", 400, None),
                ("18446744073709551616-", 400, None), ("0-18446744073709551615", 206, (0, 6)),
            ]:
                fields = [("rAnGe", "bytes="+text)]
                c.verify(get(c, port, LOG, fields, fragment=True), expected(1, data, code, span))
            for method in ("HEAD", "GET"):
                for value in (tag(1), "W/"+tag(1), "*"):
                    fields = [("If-None-Match", value), ("Range", "bytes=99-")]
                    c.verify(get(c, port, LOG, fields, method, True), expected(1, data, 304))
                c.verify(get(c, port, LOG, [("If-None-Match", tag(2))], method),
                         expected(1, data, head=method=="HEAD"))
            c.verify(get(c, port, LOG, [("Range", "bytes=1-")], "HEAD"), expected(1, data, head=True))
            empty = LOG.replace("log", "empty")
            c.verify(get(c, port, empty, []), expected(1, b"", name="empty"))
            for value in ("bytes=0-", "bytes=-1"):
                c.verify(get(c, port, empty, [("Range", value)]), expected(1, b"", 416, name="empty"))
            for fields in [[("If-None-Match", "unquoted")], [("Range", "bytes=0-")]*2,
                           [("If-None-Match", tag(1))]*2]:
                c.verify(get(c, port, LOG, fields), expected(1, b"", 400))
            c.verify(get(c, port, LOG.replace("log", "caf%C3%A9"), []), expected(1, data, name="café"))


def subscriber(c, stack, port, name):
    conn = stack.enter_context(c.connect(port))
    stream = stack.enter_context(conn.makefile("rb"))
    conn.sendall(c.request("/events?subscriber="+name))
    c.verify(stream.readline(128), b"HTTP/1.1 200 OK\r\n")
    c.verify(stream.readline(128), b"Connection: close\r\n")
    c.verify(stream.readline(128), b"Content-Type: text/event-stream\r\n")
    c.verify(stream.readline(128), b"\r\n")
    return stream


def ack(c, port, name, n):
    c.verify(get(c, port, f"/ack?subscriber={name}&id={n}", [], "POST"),
             (204, {"Connection": "close"}, b""))


def drain(c, engine, ir):
    import contextlib
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp, contextlib.ExitStack() as stack:
        root = Path(tmp)
        for n in range(1, 19):
            c.generation(root, n, sample(n))
        c.publish(root, 1)
        with c.server(ir, engine, root, publishing=True, download=True) as port:
            slow = subscriber(c, stack, port, "slow")
            trickle = subscriber(c, stack, port, "trickle")
            c.read_event(trickle, c.event_frame(1, 1))
            ack(c, port, "trickle", 1)
            c.fetch(port, "/drain", dict(active=2, pending=1, peak=2, resets=0))
            for n in range(2, 19):
                c.publish(root, n)
                c.fetch(port, "/refresh", dict(generation=n), "POST")
                c.verify(get(c, port, LOG, [("If-None-Match", tag(n))]), expected(n, b"", 304))
                c.read_event(trickle, c.event_frame(n, len(sample(n))))
                ack(c, port, "trickle", n)
            c.fetch(port, "/drain", dict(active=2, pending=1, peak=2, resets=0))
            c.read_event(slow, c.event_frame(1, 1))
            c.verify(get(c, port, "/ack?subscriber=slow&id=2", [], "POST"), expected(1, b"", 400))
            ack(c, port, "slow", 1)
            c.read_event(slow, c.event_frame(18, 2, "reset"))
            ack(c, port, "slow", 18)
            c.fetch(port, "/drain", dict(active=2, pending=0, peak=2, resets=1))
        for stream in (slow, trickle):
            c.verify(stream.read(1), b"")


def resume(c, engine, ir):
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        root = Path(tmp)
        data = {1: b"old\xffbody", 2: b"new\0body", 3: b"x"}
        for n, value in data.items():
            runs = sample(n)
            runs["r7"][3]["log"] = value
            c.generation(root, n, runs)
        c.publish(root, 1)
        with c.server(ir, engine, root, publishing=True, download=True) as port:
            first = get(c, port, LOG, [("Range", "bytes=0-2")])
            c.verify(first, expected(1, data[1], 206, (0, 3)))
            validator = first[1]["ETag"]
            fields = [("Range", "bytes=3-"), ("If-Range", validator)]
            c.publish(root, 2)
            c.fetch(port, "/refresh", dict(generation=2), "POST")
            c.verify(get(c, port, LOG, fields, fragment=True), expected(2, data[2]))
            pin = LOG+"?generation=1"
            rest = get(c, port, pin, fields)
            c.verify(rest, expected(1, data[1], 206, (3, len(data[1]))))
            c.verify(first[2]+rest[2], data[1])
            c.verify(get(c, port, pin, [("Range", "bytes=3-"), ("If-Range", "W/"+validator)]),
                     expected(1, data[1]))
            c.verify(get(c, port, LOG, fields+[("If-None-Match", tag(2))]), expected(2, b"", 304))
            c.verify(get(c, port, LOG, fields+[("If-Range", tag(2))]), expected(2, b"", 400))
            c.publish(root, 3)
            c.fetch(port, "/refresh", dict(generation=3), "POST")
            c.verify(get(c, port, pin, fields), expected(1, b"", 404))
            c.verify(get(c, port, LOG, fields), expected(3, data[3]))


def partial(c, engine, ir, peer):
    import time
    import check_cache as cache

    def wait_idle(port):
        until = time.monotonic()+c.TIMEOUT
        while time.monotonic() < until:
            counts = cache.stats(c, port)
            if not counts["cache"]["pending"]:
                return counts
            time.sleep(0.02)
        raise AssertionError("cache did not drain")

    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        store = Path(tmp)/"store"
        store.mkdir()
        root = Path(tmp)/"root"
        root.mkdir()
        data = {1: bytes(range(256))*16, 2: b"y"*4096, 3: b"z"*4096}
        for n, value in data.items():
            runs = sample(n)
            runs["r7"][3]["log"] = value
            c.generation(root, n, runs)
        c.publish(root, 1)
        with cache.writer(c, peer, engine, store) as upstream, c.server(
                ir, engine, root, download=True, peer=upstream, publishing=True) as port:
            c.verify(get(c, port, LOG, []), expected(1, data[1]))
            c.verify(wait_idle(port)["cache"]["hits"], 1)
            with c.connect(port) as conn:
                conn.sendall(f"GET {LOG} HTTP/1.1\r\nHost: localhost\r\nRange: bytes=1-\r\n\r\n".encode())
                with http.client.HTTPResponse(conn) as response:
                    response.begin()
                    prefix = response.read(10)
                    counts = cache.stats(c, port)
                    c.verify((counts["partial"], counts["cache"]["served"]), (1, 1))
                    for n in (2, 3):
                        c.publish(root, n)
                        c.fetch(port, "/refresh", dict(generation=n), "POST")
                    c.verify(cache.stats(c, port)["overlap"], 2)
                    c.verify(get(c, port, LOG, []), expected(3, data[3]))
                    c.verify((response.status, dict(response.getheaders()), prefix+response.read()),
                             expected(1, data[1], 206, (1, 4096)))
            c.verify(wait_idle(port)["partial"], 0)
            for n in (1, 3):
                c.verify(cache.raw(c, upstream, cache.command(b"GET", f"{n}/r7/log".encode())), cache.bulk(data[n]))
