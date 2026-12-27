"""Independent HTTP clients for pinned ranges and restored subscriptions."""
from pathlib import Path
import shutil
import tempfile

import check_publish as pub
from check_cache import LOG
from check_feed import sample
from check_download import expected, get


def membership(c, engine):
    publisher = c.emit(c.HERE, function="publish")
    ir = c.emit(c.HERE, function="download")
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        root = Path(tmp)
        for n in range(1, 4):
            c.generation(root, n, sample(n))
        c.publish(root, 1)
        pub.install(c, publisher, engine, root, 1, 2)
        index = root/"PROJECTS"
        stale = index.read_bytes()
        pub.install(c, publisher, engine, root, 2, 3)
        c.verify((root/"HISTORY").read_bytes(), pub.history(3))
        c.mark("publish")
        shutil.rmtree(root/"g2")
        path = "/history?after=1&budget=4096"
        tools = path+"&projects=tools"
        prior = dict(generation=2, runs=2, records=None)
        full = dict(events=[prior, dict(generation=3, runs=1, records=[c.record("r7", sample(3))])], cursor=3)
        with c.server(ir, engine, root, download=True) as port:
            c.verify(get(c, port, LOG+"?generation=2", []), expected(3, b"", 404))
            c.mark("retired")
            c.fetch(port, tools, dict(events=[prior], cursor=3))
            c.fetch(port, path+"&projects=core", full)
            c.mark("filtered")
        valid = index.read_bytes()
        assert b"tools" in valid
        for data in (stale, valid[:-1], valid.replace(b"tools", b"pools")):
            index.write_bytes(data)
            with c.server(ir, engine, root, download=True) as port:
                c.verify(get(c, port, tools, []), expected(3, b"", 404))
                c.fetch(port, path, full)
        c.mark("damage")
        c.mark("unfiltered")
        index.unlink()
        with c.server(ir, engine, root, download=True) as port:
            c.fetch(port, path, full)
            c.verify(get(c, port, tools, []), expected(3, b"", 404))
        c.mark("legacy")
