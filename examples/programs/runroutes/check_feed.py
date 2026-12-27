"""Keep all model builds, applying separate summary and view retention rules."""
import contextlib
import json
from pathlib import Path
import shutil
import tempfile

import check_cache as cache
from check_client import command, bulk


class History:
    def __init__(self):
        self.builds = {}
        self.ids = []
        self.start = 0

    def publish(self, n, runs):
        if self.ids and n != self.ids[-1] + 1:
            self.start = len(self.ids)
        self.ids.append(n)
        self.builds[n] = runs

    def after(self, cursor):
        ids = self.ids[self.start:][-8:]
        if cursor == ids[-1]:
            return [b": current\n\n"]
        if cursor not in ids:
            return [frame(ids[-1], self.builds, "reset")]
        return [frame(n, self.builds) for n in ids if n > cursor]

    def artifact(self, n):
        if n in self.ids[-2:]:
            return self.builds[n]["r7"][3]["log"]
        return 404


def frame(n, builds, kind="build"):
    obj = dict(generation=n, runs=len(builds[n]))
    payload = json.dumps(obj, separators=(",", ":"))
    return f"id: {n}\nevent: {kind}\ndata: {payload}\n\n".encode()


def receive(stream):
    lines = []
    for _ in range(4):
        line = stream.readline(256)
        assert line.endswith(b"\n"), line
        lines.append(line)
        if line == b"\n":
            break
    wire = b"".join(lines)
    if wire == b": current\n\n":
        return None, wire
    ident, event, payload, end = lines
    assert ident.startswith(b"id: ") and end == b"\n"
    assert event in (b"event: build\n", b"event: reset\n") and payload.startswith(b"data: ")
    data = json.loads(payload[6:])
    assert int(ident[4:]) == data["generation"] and set(data) == {"generation", "runs"}
    return data["generation"], wire


def replay(c, port, cursor, latest):
    with contextlib.ExitStack() as stack:
        stream = c.subscribe(stack, port, cursor)
        frames = []
        for _ in range(8):
            ident, wire = receive(stream)
            frames.append(wire)
            if ident in (None, latest):
                return frames
    raise AssertionError(frames)


def sample(n):
    runs = {"r7": ("core", n, "success", {"log": bytes([n, 0, 255])})}
    if n % 2 == 0:
        runs["aux"] = ("tools", n, "failure", {})
    return runs


def exercise(c, engine, ir, root, upstream=None, listener=None):
    history = History()
    c.publish(root, 1)
    peer = listener.getsockname()[1] if listener else None
    with c.server(ir, engine, root, publishing=True, peer=peer) as port:
        for n in range(1, 11):
            history.publish(n, sample(n))
            if n > 1:
                c.publish(root, n)
                c.fetch(port, "/refresh", dict(generation=n), "POST")
            data = history.artifact(n)
            c.fetch(port, cache.LOG, data)
            if upstream:
                key = f"{n}/r7/log".encode()
                wire, counts = cache.drain(c, listener, port, upstream)
                want = cache.fill(key, data)
                if n == 10:
                    want = [want[0], (command(b"SET", key, data), b"-ERR full\r\n")]
                c.verify(wire, want)
                c.verify(counts, dict(pending=0, hits=min(n, 9), misses=n, fills=min(n, 9),
                                      served=0, conflicts=0, failed=0, bypass=int(n == 10), cancelled=0))
                c.verify(cache.raw(c, upstream, command(b"GET", key)), bulk(data) if n < 10 else cache.NULL)
            else:
                c.fetch(port, "/cache", 404)
            if n >= 8:
                for cursor in (1, 2, 3, n):
                    c.verify(replay(c, port, cursor, n), history.after(cursor))
        for n in (3, 8, 9):
            c.fetch(port, cache.LOG+f"?generation={n}", history.artifact(n))
        if upstream:
            c.verify(cache.stats(c, port), counts)
            c.verify(cache.raw(c, upstream, command(b"STATUS")), bulk(b"0 32 32"))
        return history


def rollover(c, engine, ir, archive, peer):
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        base = Path(tmp)
        root = base / "root"
        root.mkdir()
        store = base / "store"
        store.mkdir()
        for n in range(1, 11):
            c.generation(root, n, sample(n))
        model = exercise(c, engine, ir, root)
        with cache.writer(c, peer, engine, store) as upstream, cache.proxy() as listener:
            for i in range(23):
                c.verify(cache.raw(c, upstream, command(b"SET", f"seed{i}".encode(), b"")), b"+OK\r\n")
            exercise(c, engine, archive, root, upstream, listener)
        scratch = base / "mutant"
        scratch.mkdir()
        for source in c.HERE.glob("*.vva"):
            shutil.copyfile(source, scratch / source.name)
        path = scratch / "feed.vva"
        source = path.read_text()
        guard = "last >= self.builds[0usize].id"
        assert source.count(guard) == 1
        path.write_text(source.replace(guard, "last.saturating_add(1usize) >= self.builds[0usize].id"))
        c.publish(root, 1)
        with c.server(c.emit(scratch), engine, root, publishing=True) as port:
            for n in range(2, 11):
                c.publish(root, n)
                c.fetch(port, "/refresh", dict(generation=n), "POST")
            observed = {i: replay(c, port, i, 10) for i in (2, 3)}
            c.verify([i for i in observed if observed[i] != model.after(i)], [2])
            c.verify(observed[2], [frame(i, model.builds) for i in range(3, 11)])
            c.verify(observed[3], model.after(3))
        print(engine, "cursor 2 reset 10, mutant 3..10, cursor 3 both 4..10, 32 stored, 33 bypass", flush=True)
