"""Terminate gated publishers at real syscall boundaries, then reopen.
The separate loss model restores snapshots of synced directory entries.
"""
from pathlib import Path
import os
import shutil
import signal
from advanced import frames, publish
from race import launch, ready

POINTS = ["run-written", "run-synced", "index-written", "renamed", "committed"]


def grants(root, store):
    return ["--grant", f"tables={root}", "--grant", f"store={store}", "--grant", "threads=1",
            "--grant", "options", "--"]


def call(command, program, engine, root, store, action, size, generation, frame):
    return command("run", program, "--engine", engine, "--grant", "input", "--grant", "out",
                   *grants(root, store), action, str(size), generation, frame)


def interrupt(program, engine, root, store, point, frame, action="gated", generation="editions/new"):
    processes = []
    p = launch(processes, program, engine, *grants(root, store), action, "1", generation, frame)
    try:
        for step in (POINTS if action == "gated" else POINTS[2:]):
            ready(p, (step + "\n").encode())
            if step == point:
                os.killpg(p.pid, signal.SIGKILL)
                p.communicate(timeout=30)
                assert p.returncode == -signal.SIGKILL
                return
            p.stdin.write(b"+")
            p.stdin.flush()
        raise AssertionError(point)
    finally:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGKILL)
            p.communicate()


def durable_image(before, stopped, model, step):
    # Drop unsynced writes and uncommitted directory changes. Before
    # directory sync after rename, choose rollback to the prior index.
    shutil.copytree(before, model)
    if step != "run-written":
        shutil.copyfile(stopped / "run1", model / "run1")
    if step == "committed":
        shutil.copyfile(stopped / "INDEX", model / "INDEX")


def check(here, s, engine, command, emit):
    root = s.root
    program = emit(here / "material.vva", root / "material.vvair")
    catalog = root / "editions"
    catalog.mkdir()
    for i, name in enumerate(["old", "new"]):
        s.dataset("saved" + name, T=("n:i64", [(3 + 10*i,), (1 + 10*i,), (2 + 10*i,)]))
        shutil.copytree(root / ("saved" + name), catalog / name)
    publish(catalog, "old")
    frame = "@editions\tscan\tselect n from T order by n"
    before = root / "baseline"
    before.mkdir()

    def read(store, name, query=frame):
        return call(command, program, engine, root, store, "next", 1, "editions/" + name, query)

    def page(store, name, n, offset):
        [(cols, rows, meta)] = frames(read(store, name))
        assert cols == ["n"] and rows == [(f"i{n}",)] and meta == dict(emitted="1", offset=str(offset), total="3")
        assert set(p.name for p in store.iterdir()) == {"INDEX", "lock", "run0" if name == "old" else "run1"}

    assert call(command, program, engine, root, before, "build", 1, "editions/old", frame) == "stored\n"
    page(before, "old", 1, 1)
    publish(catalog, "new")
    for point in POINTS:
        store = root / ("crash-" + point)
        shutil.copytree(before, store)
        interrupt(program, engine, root, store, point, frame)
        model = root / ("loss-" + point)
        durable_image(before, store, model, point)
        for copy, new in [(store, point in ["renamed", "committed"]), (model, point == "committed")]:
            page(copy, "new" if new else "old", 11 if new else 2, 1 if new else 2)
    assert read(before, "new") == "!\tstale\t0\n"
    assert read(before, "old", frame + " desc") == "!\tstale\t0\n"
    page(before, "old", 2, 2)
    run = before / "run0"
    run.write_bytes(run.read_bytes()[:-1])
    assert read(before, "old") == "!\tcorrupt\t0\n"
    index = before / "INDEX"
    index.write_bytes(index.read_bytes()[:-1])
    assert read(before, "old") == "!\tindex\t0\n"
    print("complete 5/5 process interruptions, 5/5 modeled losses, 4/4 rejected restarts")


def retired(s, engine, command, wire):
    root = s.root
    program = root / "material.vvair"
    store = root / "long"
    store.mkdir()
    catalog = root / "export"
    catalog.mkdir()
    rows = [(i, None if i % 11 == 0 else i % 5, f"row {i} 旅") for i in range(161)]
    s.dataset("longdata", T=("id:i64 k:i64 label:text", rows))
    shutil.copytree(root / "longdata", catalog / "v1")
    publish(catalog, "v1")
    sql = "select k,id,label from T order by k desc,id"
    line = "@export\tlarge-split-scan\t" + sql

    def request(action):
        return call(command, program, engine, root, store, action, 20, "export/v1", line)

    assert request("build") == "stored\n"
    expected = [tuple(map(wire, row)) for row in s.db["longdata"].execute(sql)]
    actual = []
    for start in range(0, len(rows), 20):
        if start == 20:
            shutil.copytree(root / "longdata", catalog / "v2")
            (catalog / "v2/T.csv").write_text("0,1,replacement\n")
            publish(catalog, "v2")
            shutil.rmtree(catalog / "v1")
            assert request("next-0") == "!\toffset\t20\n"
            [(names, empty, meta)] = frames(request("status"))
            assert empty == [] and meta == dict(emitted="0", offset="20", total="161")
        [(names, page, meta)] = frames(request(f"next-{start}"))
        assert names == ["k", "id", "label"] and page == expected[start:start+20]
        actual.extend(page)
        assert int(meta["offset"]) == len(actual) and int(meta["total"]) == len(rows)
    [(names, empty, meta)] = frames(request("next-161"))
    assert empty == [] and actual == expected and meta["offset"] == "161"
    print("complete 161/161 retired rows across 9 pages, stale retry refused, exhaustion verified")


def ack(here, root, engine, command):
    program = root / "material.vvair"
    tables = here / "fixtures"
    generation = "ranks/tie"
    line = "@ranks\tscan\tselect team,v from T order by v"
    store = root / "pending-page"
    store.mkdir()

    def request(action):
        return call(command, program, engine, tables, store, action, 1, generation, line)

    assert request("build") == "stored\n"
    assert request("ack-0") == "!\tunissued\t0\n"
    first = request("fetch-0")
    assert frames(first) == [(["team", "v"], [("tA", "i0")], dict(emitted="1", offset="0", total="5"))]
    assert request("next") == "!\tpending\t0\n"
    interrupt(program, engine, tables, store, "index-written", line, "gateack-0", generation)
    assert request("fetch-0") == first
    interrupt(program, engine, tables, store, "committed", line, "gateack-0", generation)
    assert request("ack-0") == "!\toffset\t1\n"
    assert frames(request("fetch-1"))[0][1] == [("tB", "i1")]
    assert request("ack-1") == "ack\t2\n"
    assert frames(request("status"))[0][2]["offset"] == "2"
    print("complete 2/2 ack interruptions, replay, stale and unissued controls")
