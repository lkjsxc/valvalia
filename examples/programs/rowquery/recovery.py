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


def interrupt(program, engine, root, store, point, frame):
    processes = []
    p = launch(processes, program, engine, *grants(root, store), "gated", "1", "editions/new", frame)
    try:
        for step in POINTS:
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
