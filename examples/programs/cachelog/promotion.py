"""One local role decision after an externally fenced handoff."""
import subprocess

from check import HERE, STREAM, TIMEOUT, bulk, client, replicated, request, run, same, seal, status, u64
from compare import cas, stamped
from receipts import once_frame
from resnapshot import instrument, stop_at
from stalled import directory


def promotion(suite):
    role = [seal(b"CLD\1" + bytes([i]) + u64(STREAM)) for i in (0, 1)]
    source, initial = replicated(suite), replicated(suite)
    raw = request(*cas(1, (0, b"INCR", b"x")))
    second = request(*cas(2, (1, b"INCR", b"x")))
    one, two = b"*1\r\n:1\r\n", b"*1\r\n:2\r\n"
    image = stamped({b"x": b"1"}, 1, [(b"x", 1)], raw, one)
    with suite.server(source) as port, client(port) as writer:
        writer.ask(one, b"FENCE", b"1", raw)
        with suite.follow(initial, port) as rp, client(rp) as f:
            f.get(b"x", b"1")
    old = directory(initial)
    same(old["identity"], role[1])
    clean = suite.emit(HERE / "promote.vva", "promote")
    cut = instrument(suite, "promote.vva", "identity")

    def copy(state):
        root = suite.fresh()
        for path, data in state.items():
            (root / path).write_bytes(data)
        return root

    def cmd(root, ir=clean, cursor=1, prior=1):
        return [*suite.command(ir), "--grant", f"root={root}", "--grant", "args",
                "--grant", "out", "--grant", "status", "--", str(STREAM), str(cursor), str(prior)]

    def refused(command, reason):
        p = subprocess.run(command, capture_output=True, timeout=TIMEOUT)
        same((p.returncode, p.stdout.split()[:2]), (1, [b"REFUSED", reason]))

    refused(cmd(initial, cursor=2), b"cursor")
    same(directory(initial), old)
    for side in ["before", "after"]:
        root = copy(old)
        stop_at(suite, cmd(root, cut), root, side)
        state = directory(root)
        same((state["identity"], state["snapshot"], state["replica"]),
             (role[int(side == "before")], image, old["replica"]))
        same(run(*cmd(root)), b"promoted\n" if side == "before" else b"already\n")
        same(run(*cmd(root)), b"already\n")
        with suite.server(root) as port, client(port) as c:
            c.ask(bulk(b"2"), b"GENERATION")
            c.ask(b"-ERR generation\r\n", b"FENCE", b"1", second)
            c.ask(one, b"FENCE", b"2", raw)
            status(c, 1, 1)
            for _ in range(2):
                c.ask(two, b"FENCE", b"2", second)
            status(c, 1, 2)
            refused(cmd(root), b"lock")
        before = directory(root)
        same(before["tail"], once_frame(2, second, two))
        same(run(*cmd(root)), b"already\n")
        refused(cmd(root, prior=3), b"different-promotion")
        same(directory(root), before)
        with suite.server(root) as port, client(port) as c:
            c.ask(two, b"FENCE", b"3", second)
            c.get(b"x", b"2")
            status(c, 1, 2)
    suite.passed("39.interrupt", "both identity rename cuts, stale fence, lock, retry and second writer open")

    # Separate persistence model. At each unsynced rename either name can
    # survive. Earlier successful directory syncs fix the prefix.
    ordered = ["promotion", "generation", "snapshot", "identity"]
    for n in range(5):
        files = dict(old)
        files.update({k: state[k] for k in ordered[:n]})
        root = copy(files)
        same(run(*cmd(root)), b"already\n" if n == 4 else b"promoted\n")
        same((root / "identity").read_bytes(), role[0])
        same((root / "snapshot").read_bytes(), image)
        with suite.server(root) as port, client(port) as c:
            c.ask(one, b"FENCE", b"2", raw)
            status(c, 1, 1)
    suite.passed("39.model", "five synced prefixes reopen at the same stream, receipt and generation")
