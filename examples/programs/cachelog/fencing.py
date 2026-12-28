"""A dropped process releases its file lock. The next opener advances generation."""
import itertools
import select
import signal
import subprocess

from check import TIMEOUT, bulk, client, read_resp, replicated, request, same, seal, status, u64
from receipts import once_frame


def fencing(suite):
    root = replicated(suite)
    raw = request(b"ONCE", b"first", b"1", b"INCR", b"x")
    with subprocess.Popen(suite.service_command(root), stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as proc:
        try:
            if not select.select([proc.stdout], [], [], TIMEOUT)[0]:
                raise TimeoutError("start writer")
            with client(int(proc.stdout.readline())) as c:
                c.ask(bulk(b"1"), b"GENERATION")
                lock = (root / "lock").stat().st_ino
                suite.refused(root, "lock")
                c.ask(b":1\r\n", b"FENCE", b"1", raw)
                same((root / "generation").read_bytes(), seal(u64(1)))
                proc.kill()
                same(proc.wait(TIMEOUT), -signal.SIGKILL)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(TIMEOUT)
    ops = [request(b"ONCE", who, b"1", b"INCR", b"x") for who in [b"a", b"b"]]
    allowed = []
    for order in itertools.permutations(range(2)):
        replies = [None, None]
        data = once_frame(1, raw, b":1\r\n")
        for n, i in enumerate(order, 2):
            replies[i] = b":%d\r\n" % n
            data += once_frame(n, ops[i], replies[i])
        allowed.append((replies, data))
    with suite.server(root) as port, client(port) as a, client(port) as b:
        same((root / "lock").stat().st_ino, lock)
        a.ask(bulk(b"2"), b"GENERATION")
        a.ask(b"-ERR generation\r\n", b"FENCE", b"1", raw)
        b.ask(b"-ERR generation\r\n", b"FENCE", b"1", ops[1])
        b.ask(b":1\r\n", b"FENCE", b"2", raw)
        status(a, 0, 1)
        for c, op in zip((a, b), ops):
            c.send(b"FENCE", b"2", op)
        result = ([read_resp(c.reader) for c in (a, b)], (root / "tail").read_bytes())
        same(result in allowed, True)
        a.get(b"x", b"3")
        status(b, 0, 3)
    with suite.server(root) as port, client(port) as c:
        c.ask(bulk(b"3"), b"GENERATION")
        c.get(b"x", b"3")
    (root / "generation").write_bytes(seal(u64(0)))
    suite.refused(root, "generation")
    (root / "generation").write_bytes(seal(u64(2**64-1)))
    suite.refused(root, "generation-limit")
    suite.passed("19.fence", "lock contention, process death, stale retries, both allowed orders and generation limit")
