"""Interrupt the actual consumer, including its native ELF, at the named edge."""
import signal
import subprocess
import time

from check import HERE, OK, STREAM, TIMEOUT, client, replicated, request, run, same, snapshot, u64


def stop_at(suite, cmd, root, side):
    flag = root / side
    flag.touch()
    marker = root / "reached"
    if suite.engine == "native":
        image = suite.fresh() / "fixture"
        split = cmd.index("--")
        run(suite.compiler, "build", cmd[2], "--no-store", "-o", image, *cmd[5:split])
        cmd = [image, *cmd[split+1:]]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        try:
            end = time.monotonic() + TIMEOUT
            while not marker.exists() or marker.read_bytes() != side.encode():
                if proc.poll() is not None:
                    raise AssertionError(proc.communicate())
                if time.monotonic() > end:
                    raise TimeoutError(side)
                time.sleep(.005)
            proc.kill()
            same(proc.wait(TIMEOUT), -signal.SIGKILL)
            same(proc.stderr.read(), b"")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(TIMEOUT)
    flag.unlink()
    marker.unlink()


def instrument(suite, entry, name):
    line = 'io(root.rename(".next", name), "publish", 0)?;'
    def gate(side):
        return f'''if name == "{name}" && root.open("{side}").is_ok() {{
            let mut marker = root.create_new("reached").unwrap();
            marker.write_all(b"{side}").unwrap();
            while root.open("{side}").is_ok() {{}}
        }}'''
    return suite.variant("cut-" + name, "files.vva", line,
                         gate("before") + line + gate("after"), entry)


def resnapshot(suite):
    leader = replicated(suite)
    ir = instrument(suite, "resnapshot.vva", "cache")
    clean = suite.emit(HERE / "resnapshot.vva", "resnapshot")
    with suite.server(leader) as port, client(port) as c:
        def command(root, count, entry=clean):
            return [*suite.command(entry), "--grant", "args", "--grant", "out", "--grant", "status",
                    "--grant", "clock", "--grant", "ready", "--grant", f"root={root}",
                    "--grant", f"peer=127.0.0.1:{port}", "--", str(count)]
        rows = {b"a": b"\0", b"b": b"", b"c": b"old"}
        for k, v in rows.items():
            c.ask(OK, b"SET", k, v)
        roots = [replicated(suite), replicated(suite)]
        old = snapshot(rows, 3, STREAM)
        for root in roots:
            same(run(*command(root, 0)), old)
        c.ask(OK, b"SET", b"a", b"new")
        c.ask(b":1\r\n", b"DEL", b"b")
        partial = snapshot({b"c": b"old"}, 5, STREAM)
        for root, side in zip(roots, ["before", "after"]):
            stop_at(suite, command(root, 2, ir), root, side)
            same((root / "cache").read_bytes(), old if side == "before" else partial)
        c.ask(OK, b"SET", b"c", b"next")
        for root, n in zip(roots, [3, 1]):
            same(run(*command(root, n)), snapshot({}, 6, STREAM))
        c.ask(OK, b"SET", b"a", b"\0new")
        c.ask(OK, b"CHECKPOINT")
        c.ask(OK, b"SET", b"d", b"tail")
        for root in roots:
            expected = snapshot({b"a": b"\0new", b"c": b"next", b"d": b"tail"}, 8, STREAM)
            same(run(*command(root, 1)), expected)
            same((root / "cache").read_bytes(), expected)
            c.ask(request(u64(STREAM), b"8", None, b"\0new", b"0", None,
                          None, b"next", None, b"tail"), b"OBSERVE", b"a", b"b", b"c", b"d")
    suite.passed("28.restart", "killed before/after rename, resumed page, gap plus suffix and OBSERVE")
