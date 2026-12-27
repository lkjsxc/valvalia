import subprocess
from atomic import group
from check import HERE, TIMEOUT, bulk, request, run, same
from receipts import packet


def paused(suite):
    ir = suite.emit(HERE / "drain.vva", "drain")
    cmd = [*suite.command(ir), "--grant", "input", "--grant", "status", "--grant", "out"]
    ops = [(b"SET", b"x", b"\0"), (b"SET", b"y", b""), (b"DEL", b"x"), (b"INCR", b"z")]
    replies = [b"+OK", b"+OK", b":1", b":1"]
    for n in [1, 2, 4]:
        reply = b"*%d\r\n" % n + b"".join(line+b"\r\n" for line in replies[:n])
        data = packet(request(*group(1, *ops[:n])), reply)
        expected = b"".join(bulk(op[1]) + bulk(op[2] if len(op) == 3 else b"")
                            + bulk(data if i == n else None) for i, op in enumerate(ops[:n], 1))
        same(run(*cmd, data=data), expected)
    result = subprocess.run(cmd, input=data[:-1], capture_output=True, timeout=TIMEOUT)
    same((result.returncode, result.stdout.split()[:2]), (1, [b"REFUSED", b"truncated"]))
    suite.passed("33.iterator", "one through four mutations, no ticket before final value, truncated reply")
