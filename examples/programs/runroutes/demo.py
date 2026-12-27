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


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["native", "interpreter"])
    demo(parser.parse_args().engine)
