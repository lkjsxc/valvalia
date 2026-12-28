import subprocess
from check import HERE, STREAM, TIMEOUT, bulk, replicated, same, seal, snapshot, u64
from stalled import directory


def durable(image):
    return seal(b"CLF\1" + len(image).to_bytes(4, "big") + b"\0" + image)


def preflight(suite):
    root = replicated(suite)
    (root / "replica").write_bytes(durable(snapshot({b"a": b"old"}, 7, STREAM)))
    (root / "identity").write_bytes(seal(b"CLD\1\1" + u64(STREAM)))
    before = directory(root)
    ir = suite.emit(HERE / "candidate.vva", "candidate")
    cmd = [*suite.command(ir), "--grant", "input", "--grant", "out", "--grant", "status",
           "--grant", f"root={root}"]
    valid = bulk(snapshot({b"a": b"next"}, 8, STREAM))
    for data, reason in [(valid[:-1], b"truncated"), (valid + b"!", b"resp"),
                         (bulk(snapshot({}, 9, STREAM+1)), b"stream"),
                         (bulk(snapshot({}, 7, STREAM)), b"rollback"),
                         (bulk(snapshot({}, 9, STREAM)[:-1]+b"!"), b"snapshot-checksum"),
                         (valid, None)]:
        res = subprocess.run(cmd, input=data, capture_output=True, timeout=TIMEOUT)
        expected = b"7 REFUSED " + reason + b" 0 0\n" if reason else b"7 8\n"
        same((res.returncode, res.stdout, res.stderr), (int(bool(reason)), expected, b""))
        same(directory(root), before)
    suite.passed("34.errors", "RESP and checkpoint conversion preserves old durable cut on every branch")
