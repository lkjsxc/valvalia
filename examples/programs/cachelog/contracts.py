import subprocess
from check import HERE, TIMEOUT, replicated, run, same
from overlap import history, oracle, reject


def contracts(suite):
    same(run(*suite.command(HERE / "backlog_test.vva"), "--grant", "out"), b"\0\1")
    error = reject(suite, "backlog_test.vva", "backlog_test.vva", "pending(4usize, 4usize)",
                   "pending(5usize, 4usize)", "E_CONTRACT")
    if "precondition" not in error:
        raise AssertionError(error)
    suite.passed("37.pre", error)
    root = replicated(suite)
    ref = history(root, "reference", 1, 4, set())
    left = history(root, "left", 1, 4, set())
    right = history(root, "right", 1, 3, set())
    grants = ["--grant", f"root={root}", "--grant", "out", "--grant", "status",
              "--grant", "threads=1"]
    ir = suite.emit(HERE / "audit.vva", "queue")
    same(run(*suite.command(ir), *grants), oracle(ref, left) + oracle(ref, right))
    mutant = suite.variant("replay-backlog", "backlog.vva", "    available - applied\n",
                           "    available - applied + 1usize\n", entry="audit.vva")
    result = subprocess.run([*suite.command(mutant), *grants], capture_output=True, timeout=TIMEOUT)
    if not result.returncode or b"backlog.vva:3: R0010 postcondition failed" not in result.stderr:
        raise AssertionError((result.returncode, result.stderr))
    history(root, "left", 1, 5, set())
    result = subprocess.run([*suite.command(ir), *grants], capture_output=True, timeout=TIMEOUT)
    same((result.returncode, result.stdout, result.stderr), (1, b"REFUSED ahead 0 0\n", b""))
    suite.passed("37.post", "recounted replay traps on the ensures clause, ordinary ahead input refused")
