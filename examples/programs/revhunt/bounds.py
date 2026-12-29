"""Separate process for each whole-batch refusal or boundary."""
from pathlib import Path


def cases(large):
    graph = b"R T:R|graph"
    answer = b"graph 0=R() 1=T(0 )\n"
    if large:
        yield "batch-at-limit", b" " * 1048576, b"error 0 length\n"
        yield "oversize", graph.ljust(1048577), b"error 0 bytes\n"
        return
    yield "utf8", graph + b"\n\x80", b"error 0 encoding\n"
    yield "line-at-limit", graph.ljust(16384) + b"\r\n", answer
    yield "many", b"\n" * 2048, b"error 0 separator\n" * 2048
    yield "excess", b"\n" * 2049, b"error 0 requests\n"
    # A chain where every name occupies the full allowed width. Even
    # ignoring labels, the 465 choices each print 31 cause names.
    names = [str(i).zfill(24) for i in range(32)]
    chain = names[0] + "".join(f" {n}:{p}" for p, n in zip(names, names[1:]))
    yield "output", (chain + "|rank\n").encode(), b"error 1 output\n"


def check(engine, run, compiler, flags, grants, work, rust, part):
    ir = work / "limits.vvair"
    run([compiler, "ir", Path(__file__).with_name("main.vva"), *flags, "-o", ir])
    cmd = [compiler, "run", ir, *flags, "--engine", engine, *grants, "--grant", "threads=1"]
    tests = []
    if part in ("all", "bounds", "batch"):
        tests.extend(cases(True))
    if part in ("all", "bounds", "records"):
        tests.extend(cases(False))
    for i, (label, data, expected) in enumerate(tests, 1):
        (work / "limit.in").write_bytes(data)
        (work / "limit.expected").write_bytes(expected)
        for argv in [[rust], cmd]:
            got = run(argv, data, timeout=120)
            if got != expected:
                raise ValueError(f"{label} {argv[0]} expected {expected[:80]} got {got[:80]}")
        print(f"{label} {i}/{len(tests)} matched", flush=True)
    return len(tests)
