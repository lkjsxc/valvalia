"""Process interruption at named operations, with no hooks in shipped code."""
import contextlib
import select
import shutil
import signal
import subprocess
import time

from check import (HERE, OK, STREAM, TIMEOUT, bulk, client, envelope, frame,
                   replica_bytes, replicated, request, run, same, status)
from continuous import at, polling, pull, until, upstream
from receipts import Model, once_frame


def instrument(suite, writer_only=False):
    directory = suite.fresh()
    for source in HERE.glob("*.vva"):
        shutil.copy(source, directory)

    def surround(module, line, root, label, guard=""):
        path = directory / (module + ".vva")
        text = path.read_text()
        same(text.count(line), 1)
        def hook(side):
            call = f'crate::files::barrier({root}, "{side}-{label}");'
            return f'if {guard} {{ {call} }}' if guard else call
        path.write_text(text.replace(line, "\n".join([hook("before"), line, hook("after")])))

    files = directory / "files.vva"
    with files.open("a") as f:
        f.write("""
pub fn barrier(root: &mut Directory, name: &str) {
    if root.open(name).is_ok() {
        let mut marker = root.create_new("reached").unwrap();
        marker.write_all(name.as_bytes()).unwrap();
        while root.open(name).is_ok() {}
    }
}
""")
    surround("storage", 'io(self.log.sync(), "commit", self.end)?;', "&mut self.root", "tail")
    surround("files", 'io(root.rename(".next", name), "publish", 0)?;', "root", "rename",
             'name == "snapshot"')
    files.write_text(files.read_text().replace('io(root.sync(), "publish-sync", 0)',
                                             'io(root.sync(), "publish-sync", 0)?;\n    Ok(())'))
    surround("files", 'io(root.sync(), "publish-sync", 0)?;', "root", "directory",
             'name == "snapshot"')
    if writer_only:
        return suite.emit(directory / "main.vva", "cut-writer")
    surround("watch", 'state.commit(&mut db.store)?;', "&mut db.store.root", "replica")
    return (suite.emit(directory / "main.vva", "cut-writer"),
            suite.emit(directory / "follower.vva", "cut-follower"))


@contextlib.contextmanager
def interrupt(suite, root, ir, phase, peer=None):
    cmd = suite.service_command(root, ir, peer)
    if suite.engine == "native" and peer is not None:
        # Take the PID of the actual ELF, with the exact peer grant.
        image = root.parent / (phase + ".elf")
        run(suite.compiler, "build", ir, "--no-store", "-o", image, *cmd[5:])
        cmd = [image]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        try:
            if not select.select([proc.stdout], [], [], TIMEOUT)[0]:
                raise TimeoutError(phase)
            port = int(proc.stdout.readline())
            if peer is not None:
                (root / phase).touch()
            yield port
            marker = root / "reached"
            end = time.monotonic() + TIMEOUT
            while not marker.exists() or marker.read_bytes() != phase.encode():
                if proc.poll() is not None:
                    raise RuntimeError(proc.stderr.read())
                if time.monotonic() >= end:
                    raise TimeoutError(phase)
                time.sleep(.002)
            proc.kill()
            same(proc.wait(TIMEOUT), -signal.SIGKILL)
            same(proc.stderr.read(), b"")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(TIMEOUT)


def writer_cuts(suite, writer):
    mutation = (b"ONCE", b"A", b"1", b"INCR", b"n")
    first = frame(1, 1, b"n", b"7")
    complete = first + once_frame(2, request(*mutation), b":8\r\n")
    model = Model()
    model.rows[b"n"] = b"7"
    model.accept(b"A", 1, b"INCR", b"n")
    for point in ("tail", "rename", "directory"):
        for side in ("before", "after"):
            phase = side + "-" + point
            root = replicated(suite)
            with interrupt(suite, root, writer, phase) as port, client(port) as c:
                c.ask(OK, b"SET", b"n", b"7")
                (root / phase).touch()
                if point == "tail":
                    c.send(*mutation)
                else:
                    c.ask(b":8\r\n", *mutation)
                    c.send(b"CHECKPOINT")
            image = point == "directory" or (point == "rename" and side == "after")
            same((root / "snapshot").exists(), image)
            if image:
                same((root / "snapshot").read_bytes(), model.image(2, STREAM))
            # A killed process leaves the page cache intact. Even before
            # sync the append completed at this barrier. No power cut here.
            same((root / "tail").read_bytes(), complete)
            with suite.server(root) as port, client(port) as c:
                status(c, 2 if image else 0, 2)
                c.ask(b":8\r\n", *mutation)
                c.get(b"n", b"8")
                status(c, 2 if image else 0, 2)
                same((root / "tail").read_bytes(), b"" if image else complete)
                c.ask(b":9\r\n", b"ONCE", b"A", b"2", b"INCR", b"n")
                status(c, 2 if image else 0, 3)
    suite.passed("9.writer", "six writer process cuts, complete append, snapshot overlap, exact retry and A2")


def follower_cuts(suite, follower):
    first = frame(1, 1, b"n", b"7")
    second = frame(2, 3, b"n")
    for side in ("before", "after"):
        with upstream() as listener:
            leader = listener.getsockname()[1]
            root = replicated(suite)
            polling(root)
            previous = replica_bytes({b"n": b"7"}, 1, [first])
            latest = replica_bytes({b"n": b"8"}, 2, [first, second])
            (root / "replica").write_bytes(previous)
            with interrupt(suite, root, follower, side + "-replica", leader) as port:
                with client(port) as c, pull(listener, 1) as sock:
                    c.get(b"n", b"7")
                    sock.sendall(bulk(envelope(2, [second])))
            cursor = 1 if side == "before" else 2
            same((root / "replica").read_bytes(), previous if cursor == 1 else latest)
            with suite.follow(root, leader) as port, client(port) as c, pull(listener, cursor) as sock:
                status(c, cursor, cursor)
                c.get(b"n", b"7" if cursor == 1 else b"8")
                sock.sendall(bulk(envelope(2, [second])))
                until(c, b"SYNC", b"ok")
                at(c, 2)
                c.get(b"n", b"8")
                same((root / "replica").read_bytes(), latest)
    suite.passed("9.follower", "before and after follower publication, recovered old/new view and duplicate")


def cuts(suite):
    writer, follower = instrument(suite)
    suite.cut_writer = writer
    writer_cuts(suite, writer)
    follower_cuts(suite, follower)
    first = frame(1, 1, b"n", b"7")
    root = replicated(suite)
    polling(root)
    with upstream() as listener, suite.follow(root, listener.getsockname()[1]) as port, \
            client(port) as c, client(port) as other:
        with pull(listener, 0) as sock:
            sock.sendall(bulk(envelope(1, [first])))
            at(c, 1)
        with pull(listener, 1) as sock:
            bad = bulk(envelope(4, [frame(2, 3, b"n"), frame(4, 3, b"n")]))
            sock.sendall(bad[:-1])
            c.get(b"n", b"7")
            sock.sendall(bad[-1:])
            until(other, b"SYNC", b"gap")
            for reader in (c, other):
                status(reader, 1, 1)
                reader.get(b"n", b"7")
        same((root / "replica").read_bytes(), replica_bytes({b"n": b"7"}, 1, [first]))
    suite.passed("9.partial", "bad later frame never publishes the valid batch prefix to either reader")
