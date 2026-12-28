"""Run a private archive and show artifact bytes before and after publication."""
import argparse
from pathlib import Path
import tempfile
import time

import check as c
import check_cache as cache
import check_deploy as deploy
import check_feed as feed
import check_publish as publication


def demo(engine):
    c.WORK.mkdir(exist_ok=True, parents=True)
    archive = c.emit(c.HERE, function="cached")
    writer = cache.writer_ir(c)
    publisher = c.emit(c.HERE, function="publish")
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        root = Path(tmp) / "archive"
        store = Path(tmp) / "cache"
        root.mkdir()
        store.mkdir()
        for n, data in enumerate([b"old", b"new"], 1):
            c.generation(root, n, {"r7": ("core", n, "success", {"log": data})})
        for n in range(3, 11):
            c.generation(root, n, feed.sample(n))
        c.publish(root, 1)
        with cache.writer(c, writer, engine, store) as peer, c.server(
                archive, engine, root, publishing=True, peer=peer) as port:
            for n, data in enumerate([b"old", b"new"], 1):
                if n > 1:
                    publication.install(c, publisher, engine, root, n-1, n)
                    c.fetch(port, "/refresh", {"generation": n}, "POST")
                for _ in range(2):
                    c.fetch(port, cache.LOG, data)
                    deadline = time.monotonic()+c.TIMEOUT
                    while cache.stats(c, port)["pending"]:
                        assert time.monotonic() < deadline
                        time.sleep(0.04)
                wire = cache.raw(c, peer, cache.command(b"GET", f"{n}/r7/log".encode()))
                c.verify(wire, cache.bulk(data))
                print(n, wire, cache.stats(c, port))
            c.fetch(port, cache.LOG+"?generation=1", b"old")
            for n in range(3, 11):
                publication.install(c, publisher, engine, root, n-1, n)
                c.fetch(port, "/refresh", {"generation": n}, "POST")
        with c.server(c.emit(c.HERE), engine, root) as port:
            for cursor in (2, 3):
                print(cursor, feed.replay(c, port, cursor, 10))
            print(deploy.rebuild(c, port, 10, feed.sample(10)))


def resume(engine):
    import check_download as client
    c.WORK.mkdir(exist_ok=True, parents=True)
    ir = c.emit(c.HERE, function="download")
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        root = Path(tmp)
        for n in (1, 2):
            c.generation(root, n, feed.sample(n))
        c.publish(root, 1)
        with c.server(ir, engine, root, publishing=True, download=True) as port:
            status, headers, data = client.get(c, port, cache.LOG, [("Range", "bytes=0-0")])
            c.verify((status, headers, data), client.expected(1, b"\x01\x00\xff", 206, (0, 1)))
            print("first byte", headers["ETag"], data.hex())
            c.publish(root, 2)
            c.fetch(port, "/refresh", dict(generation=2), "POST")
            for n in (1, 2):
                fields = [("Last-Event-ID", str(n)), ("If-Range", headers["ETag"]), ("Range", "bytes=1-")]
                answer = client.get(c, port, cache.LOG+f"?generation={n}", fields)
                c.verify(answer, client.expected(1, b"\x01\x00\xff", 206, (1, 3)) if n == 1
                         else client.expected(2, b"\x02\x00\xff"))
                print("cursor", n, answer[0], answer[1]["ETag"], answer[2].hex())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["native", "interpreter"])
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    (resume if args.resume else demo)(args.engine)
