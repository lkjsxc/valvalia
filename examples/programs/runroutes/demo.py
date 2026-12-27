"""Run a private archive and show artifact bytes before and after publication."""
import argparse
from pathlib import Path
import tempfile
import time

import check as c
import check_cache as cache


def demo(engine):
    c.WORK.mkdir(exist_ok=True, parents=True)
    archive = c.emit(c.HERE, function="cached")
    writer = cache.writer_ir(c)
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        root = Path(tmp) / "archive"
        store = Path(tmp) / "cache"
        root.mkdir()
        store.mkdir()
        for n, data in enumerate([b"old", b"new"], 1):
            c.generation(root, n, {"r7": ("core", n, "success", {"log": data})})
        c.publish(root, 1)
        with cache.writer(c, writer, engine, store) as peer, c.server(
                archive, engine, root, publishing=True, peer=peer) as port:
            for n, data in enumerate([b"old", b"new"], 1):
                if n > 1:
                    c.publish(root, n)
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["native", "interpreter"])
    demo(parser.parse_args().engine)
