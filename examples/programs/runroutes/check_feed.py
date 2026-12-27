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
        path = scratch / "replay.vva"
        source = path.read_text()
        guard = "last >= rows[0usize].id"
        assert source.count(guard) == 1
        path.write_text(source.replace(guard, "last.saturating_add(1usize) >= rows[0usize].id"))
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


def classify(c, engine, ir):
    import subprocess
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        root = Path(tmp)
        probe = "selector_probe.vva"
        good = c.emit(c.HERE, probe)
        trial = subprocess.run([c.COMPILER, "run", good, "--engine", engine, "--grant", "output"],
                               capture_output=True, timeout=c.TIMEOUT, check=True)
        c.verify(trial.stdout, b"")
        bad = root / probe
        bad.write_text((c.HERE / probe).read_text().replace("let _ = output;", 'output.write(b"id");'))
        trial = subprocess.run([c.COMPILER, "check", bad, "--no-store"], capture_output=True, timeout=c.TIMEOUT)
        error = trial.stderr.decode()
        assert trial.returncode and ":3:5: E_AUTHORITY" in error and "include" in error, error
        c.verify(" -> trace -> stdout_write" in error, True)
        print(error.splitlines()[0], flush=True)
        model = History()
        for n in range(1, 11):
            c.generation(root, n, sample(n))
            model.publish(n, sample(n))
        c.publish(root, 10)
        journal = "".join(f"{n} {len(sample(n))}\n" for n in range(3, 11))
        path = root / "HISTORY"
        path.write_text(journal)
        with c.server(ir, engine, root, publishing=True) as port:
            for cursor in (2, 3, 9, 10, 11):
                c.verify(replay(c, port, cursor, 10), model.after(cursor))
            c.fetch(port, cache.LOG+"?generation=9", 404)
            for n in (12, 15, 17):
                if n == 12:
                    c.generation(root, 11, sample(11))
                    model.publish(11, sample(11))
                c.generation(root, n, sample(n))
                model.publish(n, sample(n))
                c.publish(root, n)
                c.fetch(port, "/refresh", dict(generation=n), "POST")
                for cursor in (n-1, n-2, n):
                    c.verify(replay(c, port, cursor, n), model.after(cursor))
        c.publish(root, 10)
        for damaged in (journal.replace("6 2\n", ""), journal[:-1], "2 2\n"+journal,
                        journal.replace("10 2", "10 1"), journal.replace("6 2", "5 1")):
            path.write_text(damaged)
            with c.server(ir, engine, root) as port:
                c.verify(replay(c, port, 9, 10), [frame(10, model.builds, "reset")])


def event_page(c, model, after, end):
    events = []
    for i in model.ids:
        if after < i <= end:
            rows = model.builds[i]
            order = sorted(rows, key=lambda key: (rows[key][1], key))
            records = [c.record(k, rows) for k in order] if i in model.ids[-2:] else None
            events.append(dict(generation=i, runs=len(rows), records=records))
    return dict(events=events, cursor=end)


def size(obj):
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode())


def pages(c, engine, ir):
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        root = Path(tmp)
        model = History()
        for i in range(1, 5):
            runs = sample(i)
            runs["r7"][3]["café"] = b""
            c.generation(root, i, runs)
            model.publish(i, runs)
        c.publish(root, 1)
        with c.server(ir, engine, root, publishing=True) as port:
            for i in range(2, 5):
                c.publish(root, i)
                c.fetch(port, "/refresh", dict(generation=i), "POST")
            for start in (1, 2, 3, 4):
                choices = [event_page(c, model, start, end) for end in range(min(start+1, 4), 5)]
                for page in choices:
                    for budget in range(size(page)-3, size(page)+4):
                        fit = [obj for obj in choices if size(obj) <= budget]
                        want = fit[-1] if fit else 400
                        c.fetch(port, f"/history?after={start}&budget={budget}", want)
            for text in ("", "after=2", "after=2&budget=0", "after=1&budget=262145", "after=1&budget=2&x=3"):
                c.fetch(port, "/history?"+text, 400)
            c.fetch(port, "/history?after=0&budget=262144", 404)
            c.fetch(port, "/history?after=1&budget=262144", event_page(c, model, 1, 4))


def subscriptions(c, engine, ir):
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        root = Path(tmp)
        model = History()
        for n in range(1, 7):
            runs = sample(n)
            c.generation(root, n, runs)
            model.publish(n, runs)
        c.publish(root, 1)
        with c.server(ir, engine, root, publishing=True) as port:
            for n in range(2, 7):
                c.publish(root, n)
                c.fetch(port, "/refresh", dict(generation=n), "POST")
            for after, names in [(1, "missing"), (1, "tools"), (2, "core"), (4, "tools,core"), (6, "core")]:
                page = event_page(c, model, after, 6)
                page["events"] = [event for event in page["events"]
                                  if any(run[0] in names.split(",")
                                         for run in model.builds[event["generation"]].values())]
                c.fetch(port, f"/history?after={after}&budget=4096&projects={names}", page)
            limited = event_page(c, model, 1, 2)
            limited["cursor"] = 3
            c.fetch(port, f"/history?after=1&budget={size(limited)}&projects=tools", limited)
            c.fetch(port, "/history?after=3&budget=4096&projects=core", event_page(c, model, 3, 6))
            for names in ("core,core", ",core", "bad.name", "a,b,c,d,e,f,g,h,i", "core,"):
                c.fetch(port, "/history?after=1&budget=4096&projects="+names, 400)
            c.fetch(port, "/history?after=1&budget=4096&projects=a,b,c,d,e,f,g,h", dict(events=[], cursor=6))


def changed(a, b, builds):
    def paths(i):
        return {key+"/"+name: data for key, row in builds[i].items() for name, data in row[3].items()}
    left, right = paths(a), paths(b)
    out = []
    for path in sorted(left.keys() | right.keys()):
        x, y = left.get(path), right.get(path)
        if x == y:
            continue
        first = None
        if x is None:
            kind = "added"
        elif y is None:
            kind = "removed"
        else:
            kind = "modified"
            first = next((i for i, (l, r) in enumerate(zip(x, y)) if l != r), min(len(x), len(y)))
        out.append(dict(path=path, change=kind, first=first))
    return {"from": a, "to": b, "changes": out}


def review(c, engine, ir):
    builds = {n: sample(n) for n in range(1, 4)}
    for n in builds:
        builds[n]["r7"][3].update(same=b"", prefix=b"abc"[:n], fixed=b"x")
        builds[n]["other"] = ("tools", n, "success", {"z": b"", "a": bytes([n])} if n != 2 else {"x": b""})
    builds[2]["r7"][3]["log"] = b""
    want = [changed(1, 2, builds), changed(2, 3, builds)]
    for width in (1, 2):
        with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
            root = Path(tmp)
            for n in builds:
                c.generation(root, n, builds[n])
            c.publish(root, 1)
            with c.server(ir, engine, root, publishing=True, width=width) as port:
                c.publish(root, 2)
                c.fetch(port, "/refresh", dict(generation=2), "POST")
                c.fetch(port, "/review", 404)
                c.publish(root, 3)
                c.fetch(port, "/prepare", dict(generation=3), "POST")
                c.fetch(port, "/review", want)
                c.fetch(port, cache.LOG, b"")
                c.fetch(port, cache.LOG+"?generation=3", 404)
                c.fetch(port, "/commit", dict(generation=3), "POST")
                c.fetch(port, cache.LOG, builds[3]["r7"][3]["log"])
                c.fetch(port, "/review", 404)
