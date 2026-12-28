"""Collect each pair of independent logs in both submission orders."""
from replay import verify

def workload(here):
    prefix = (here/"fixtures/paired.log").read_bytes().removesuffix(b"19\n")
    # Cross the 16-frame join boundary with live state and history.
    log = bytearray(prefix + b"18 80 24 9 4\n")
    for i in range(18):
        log += f"12 9 {i%9} 3\n13 9 1 {65+i}\n".encode()
        log += f"14 3 0 2 1\n12 3 1 1\n13 3 2 {97+i}\n".encode()
        log += f"22 {i%2}\n".encode()
    return bytes(log + b"19\n")

def compare(here, work, cmd, run):
    log = workload(here)
    second = log.replace(b"30 9\n", b"30 3\n")
    expected = run([work/"reference"], log)
    assert expected.count(b"F\n") == 24
    both = log + second
    actual = run(cmd + ["--entry", "threaded", "--grant", "threads=2"], both)
    verify(both, actual)
    assert actual == expected * 2
    print("paired complete 2 orders x 24 frames")
