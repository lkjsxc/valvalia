"""Only the identity switches. Old evidence is still perfectly decodable."""
import subprocess
from check import HERE, OK, STREAM, TIMEOUT, bulk, replicated, request, same, seal, u64
from compare import cas, stamped
from preflight import durable
from receipts import packet
from stalled import directory


def authority(suite):
    root = replicated(suite)
    (root / "lock").touch()
    reply = b"*1\r\n" + OK

    def image(n):
        raw = request(*cas(n, (n-1, b"SET", b"x", b"v")))
        return stamped({b"x": b"v"}, n, [(b"x", n)], raw, reply), packet(raw, reply)

    current, evidence = image(1)
    next_image, later = image(2)
    (root / "replica").write_bytes(durable(current))
    follower = seal(b"CLD\1\1" + u64(STREAM))
    for name, data, answer in [("candidate", next_image, b"1 2\n"),
                               ("confirm", later, u64(1) + evidence)]:
        ir = suite.emit(HERE / (name + ".vva"), "role-" + name)
        cmd = [*suite.command(ir), "--grant", f"root={root}", "--grant", "input",
               "--grant", "out", "--grant", "status"]
        for binding, reason in [(follower, None), (follower[:-1], b"identity 0"),
                                (seal(b"CLD\1\1" + u64(STREAM+1)), b"identity-stream 5"),
                                (seal(b"CLD\1\0" + u64(STREAM)), b"identity 0")]:
            (root / "identity").write_bytes(binding)
            before = directory(root)
            res = subprocess.run(cmd, input=bulk(data), capture_output=True, timeout=TIMEOUT)
            expected = b"REFUSED " + reason + b" 0\n" if reason else answer
            same((res.returncode, res.stdout, res.stderr), (int(bool(reason)), expected, b""))
            same(directory(root), before)
    suite.passed("40.role", "preview and confirmation reject truncated, foreign and promoted identities")
