"""Check the exact partition seam, sorting inside each arm and framing bounds."""
import subprocess
from check import HERE, STREAM, TIMEOUT, same, seal, snapshot


def paired(suite):
    ir = suite.emit(HERE / "verify.vva", "verify")

    def verify(data, mode, width, reason=None):
        cmd = [*suite.command(ir), "--grant", "args", "--grant", "input",
               "--grant", "out", "--grant", "status", "--grant", f"threads={width}",
               "--", mode, str(STREAM)]
        result = subprocess.run(cmd, input=data, capture_output=True, timeout=TIMEOUT)
        same(result.stderr, b"")
        same(result.returncode, int(reason is not None))
        if reason:
            same(result.stdout.split()[:2], [b"REFUSED", reason])
        else:
            same(result.stdout, data)

    def sample(n):
        return snapshot({b"k%02d" % i: bytes([i]) for i in range(n)}, n, STREAM)
    for width, mode in [(1, "serial"), (1, "pair"), (2, "pair")]:
        for n in [32, 33, 64]:
            verify(sample(n), mode, width)
        verify(sample(65), mode, width, b"count")
        for i in [1, 32, 63]:
            corrupted = sample(64)[:-4].replace(b"k%02d" % i, b"k%02d" % (i - 1))
            verify(seal(corrupted), mode, width, b"order")
    suite.passed("18.pair", "serial and Threads 1/2 exact snapshots, 32/33/64/65 rows and duplicates at both arms and seam")
