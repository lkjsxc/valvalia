"""Process interruptions and a separate model of lost unsynced state."""
import contextlib
import os
from pathlib import Path
import select
import signal
import subprocess
import tempfile

import check_feed as f
from check_cache import LOG


STEPS = [f"{name} {op}" for name in ("HISTORY", "CURRENT")
         for op in ("written", "synced", "renamed", "durable")]


def args(c, ir, engine, root, parent, new):
    return [c.COMPILER, "run", ir, "--entry", "publish", "--engine", engine,
            "--grant", f"state={root}", "--grant", f"root={root}", "--grant", "args",
            "--grant", "input", "--grant", "output", "--", str(parent), str(new)]


def install(c, ir, engine, root, parent, new):
    result = subprocess.run(args(c, ir, engine, root, parent, new), input=b"", capture_output=True,
                            timeout=c.TIMEOUT, check=True)
    c.verify(result.stdout, f"published {new}\n".encode())


@contextlib.contextmanager
def paused(c, ir, engine, root, parent, new):
    argv = args(c, ir, engine, root, parent, new) + ["step"]
    with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          start_new_session=True) as proc:
        try:
            yield proc
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=c.TIMEOUT)


def barrier(c, proc, step):
    assert select.select([proc.stdout], [], [], c.TIMEOUT)[0], step
    c.verify(proc.stdout.readline(96), (step+"\n").encode())


def resume(proc):
    proc.stdin.write(b"+")
    proc.stdin.flush()


def history(n):
    return "".join(f"{i} {len(f.sample(i))}\n" for i in range(1, n+1)).encode()


def model():
    # Keep durable file data separate from the names that point at it.
    # Before a directory sync both the old and new names are possible.
    durable = {"HISTORY": history(2), "CURRENT": b"2\n"}
    visible = durable.copy()
    states = set()
    for step in STEPS:
        name, op = step.split()
        if op == "written":
            temporary = history(3) if name == "HISTORY" else b"3\n"
            synced = None
        elif op == "synced":
            synced = temporary
        elif op == "renamed":
            assert synced == temporary
            visible[name] = synced
        else:
            durable = visible.copy()
        for version in [durable, visible]:
            states.add((version["CURRENT"], version["HISTORY"]))
    return states


def restart(c, engine, ir, root, current, journal):
    c.verify((root/"CURRENT").read_bytes(), current)
    c.verify((root/"HISTORY").read_bytes(), journal)
    n = int(current)
    builds = {i: f.sample(i) for i in range(1, n+1)}
    with c.server(ir, engine, root) as port:
        c.fetch(port, "/generation", dict(generation=n))
        c.fetch(port, LOG, builds[n]["r7"][3]["log"])
        want = ([f.frame(i, builds) for i in range(2, n+1)] if journal == history(n)
                else [f.frame(n, builds, "reset")])
        c.verify(f.replay(c, port, 1, n), want)


def setup(c, root):
    for n in range(1, 5):
        c.generation(root, n, f.sample(n))
    c.publish(root, 2)
    (root/"HISTORY").write_bytes(history(2))


def check(c, engine, ir, stage=18):
    publisher = c.emit(c.HERE, function="publish")
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        root = Path(tmp)
        setup(c, root)
        for stop, step in enumerate(STEPS):
            c.publish(root, 2)
            (root/"HISTORY").write_bytes(history(2))
            with paused(c, publisher, engine, root, 2, 3) as proc:
                for i in range(stop+1):
                    barrier(c, proc, STEPS[i])
                    if i < stop:
                        resume(proc)
            restart(c, engine, ir, root, b"3\n" if stop >= 6 else b"2\n", history(3 if stop >= 2 else 2))
        allowed = model()
        c.verify(allowed, {(b"2\n", history(2)), (b"2\n", history(3)), (b"3\n", history(3))})
        for current, journal in sorted(allowed):
            (root/"CURRENT").write_bytes(current)
            (root/"HISTORY").write_bytes(journal)
            restart(c, engine, ir, root, current, journal)
        c.publish(root, 2)
        (root/"HISTORY").write_bytes(history(2))
        install(c, publisher, engine, root, 2, 3)
        restart(c, engine, ir, root, b"3\n", history(3))


def race(c, engine, ir):
    publisher = c.emit(c.HERE, function="publish")
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        root = Path(tmp)
        setup(c, root)
        old = f.sample(2)["r7"][3]["log"]
        new = f.sample(3)["r7"][3]["log"]
        with c.server(ir, engine, root, publishing=True) as port:
            with paused(c, publisher, engine, root, 2, 3) as winner:
                barrier(c, winner, STEPS[0])
                with paused(c, publisher, engine, root, 2, 4) as loser:
                    barrier(c, loser, "waiting")
                    resume(loser)
                    c.fetch(port, LOG, old)
                    for step in STEPS[1:]:
                        resume(winner)
                        barrier(c, winner, step)
                        if step == "CURRENT renamed":
                            c.fetch(port, "/prepare", dict(generation=3), "POST")
                            c.fetch(port, LOG, old)
                            c.fetch(port, "/commit", dict(generation=3), "POST")
                            c.fetch(port, LOG, new)
                            c.fetch(port, LOG+"?generation=2", old)
                            c.fetch(port, "/runs/r7?generation=2", c.record("r7", f.sample(2)))
                            c.fetch(port, "/runs/r7", c.record("r7", f.sample(3)))
                    resume(winner)
                    c.verify(winner.communicate(timeout=c.TIMEOUT)[0], b"published 3\n")
                    c.verify(loser.communicate(timeout=c.TIMEOUT)[0],
                             b"catalog error row=0 op=parent subject=CURRENT errno=0\n")
                    c.verify((winner.returncode, loser.returncode), (0, 0))
            c.verify((root/"CURRENT").read_bytes(), b"3\n")
            c.verify((root/"HISTORY").read_bytes(), history(3))
            install(c, publisher, engine, root, 3, 4)
            c.fetch(port, "/refresh", dict(generation=4), "POST")
            c.fetch(port, LOG+"?generation=2", 404)
            c.fetch(port, LOG+"?generation=3", new)
