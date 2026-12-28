"""Batch subsequence trials so each replay starts with fresh roots and versions."""
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).resolve().parent


def candidates(operations):
    for length in range(1, len(operations) + 1):
        yield from combinations(operations, length)


def test_subsets(variants, run, compiler, scratch, witness, engine):
    # Each lane starts at a seed line. A seed also clears the snapshot list.
    logs = [f"seed {i}\n" + "".join(cmd + "\n" for cmd in ops)
            for i, ops in enumerate(variants)]
    expected = run([witness], "".join(logs).encode()).splitlines()
    logs.insert(len(logs)//2, "---\n")
    actual = run([compiler, "run", scratch / "workers.vva", "--engine", engine,
                  "--grant", "input", "--grant", "out", "--grant", "threads=2"],
                 "".join(logs).encode()).splitlines()
    assert len(expected) == len(actual) == sum(1 + len(v) for v in variants)
    offset = 0
    failures = []
    for i, ops in enumerate(variants):
        assert actual[offset] == expected[offset] == f"seed {i}".encode()
        start = offset + 1
        offset = start + len(ops)
        differences = [(a, b) for a, b in zip(expected[start:offset], actual[start:offset])
                       if a != b]
        if differences:
            assert differences == [(b"hits", b"hits 7")]
            failures.append(ops)
    return failures


def planted(run, compiler, scratch, witness, engine, target):
    commands = (HERE / "fixtures/planted.log").read_text().splitlines()
    variants = list(candidates(commands))
    failures = test_subsets(variants, run, compiler, scratch, witness, engine)
    assert tuple(commands) in failures
    shortest = minimize(commands, set(failures).__contains__)
    assert len(shortest) == len(failures[0])
    data = "".join(line + "\n" for line in shortest).encode()
    assert data == (HERE / "fixtures/touch.log").read_bytes()
    (target / f"ropespan-minimal-{engine}.log").write_bytes(data)
    print(f"{engine} planted mismatch {len(commands)} -> {len(shortest)} commands, "
          f"{len(variants)} nonempty subsequences, {len(failures)} failures")
    return len(variants)


def minimize(operations, fails):
    """Delete blocks, then individual operations until no deletion preserves failure."""
    best = tuple(operations)
    width = max(1, len(best) // 2)
    while width:
        pos = 0
        while pos < len(best):
            trial = best[:pos] + best[pos+width:]
            if trial and fails(trial):
                best = trial
                pos = 0
            else:
                pos += width
        width //= 2
    return best


def save_failure(commands, run, compiler, witness, engine, target):
    """Preserve the original before attempting to shorten an unexpected wrong reply."""
    artifact = target / f"ropespan-failure-{engine}.log"
    artifact.write_text("".join(x + "\n" for x in commands))
    print(f"replay input saved to {artifact}", flush=True)

    def fails(trial):
        data = "".join(cmd + "\n" for cmd in trial).encode()
        expected = run([witness], data)
        actual = run([compiler, "run", HERE / "main.vva", "--engine", engine,
                      "--grant", "input", "--grant", "out"], data)
        return actual != expected

    # A lane-only disagreement may not reproduce on the ordinary entry.
    if fails(commands):
        shorter = minimize(commands, fails)
        artifact.with_suffix(".min.log").write_text("".join(x + "\n" for x in shorter))
