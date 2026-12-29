"""Cumulative comparisons. The test data is a batch of independent lines."""
import argparse
import os
from pathlib import Path
import subprocess
import shutil
import tempfile
import time

from oracle import matrix, mark, prefixes, mark_stop

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]
STAGES = 13


def execute(cmd, data="", timeout=900):
    result = subprocess.run(cmd, input=data, capture_output=True, text=True,
                            cwd=ROOT, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"{cmd} exited {result.returncode}\n{result.stderr}\n{result.stdout[:400]}")
    return result.stdout


def compare(label, actual, cases):
    lines = actual.splitlines()
    if len(lines) != len(cases):
        raise AssertionError(f"{label} returned {len(lines)} lines, expected {len(cases)}")
    for (query, wanted), got in zip(cases, lines):
        if got != wanted:
            raise AssertionError(f"{label} {query}\nexpected {wanted}\nreceived {got}")


def fixture(name):
    lines = (HERE / (name + ".txt")).read_text().splitlines()
    expected = (HERE / (name + ".out")).read_text().splitlines()
    return list(zip(lines, expected, strict=True))


def batch(cases):
    return "".join(query + "\n" for query, _ in cases)


def census(engine, work):
    cases = matrix("plain")
    for file in ["model.vva", "memo.vva", "search.vva"]:
        shutil.copy(HERE / file, work)
    shutil.copy(HERE / "tests" / "matrix.vva", work)
    result = execute([V, "run", work / "matrix.vva", *FLAGS, "--engine", engine,
                      "--grant", "out"])
    compare("matrix", result, cases)
    return len(cases)


def mutation(cmd, work):
    source = work / "wrong"
    source.mkdir()
    for module in HERE.glob("*.vva"):
        shutil.copy(module, source)
    path = source / "search.vva"
    old = path.read_text()
    condition = "if left == size {"
    assert old.count(condition) == 1
    path.write_text(old.replace(condition, "if false {"))
    test = fixture("exact")
    wrong = cmd.copy()
    wrong[2] = source / "main.vva"
    output = execute(wrong, batch(test))
    try:
        compare("mutant", output, test)
    except AssertionError:
        # Only the two-piece case can change. A diagnostic is never a kill.
        compare("mutation signature", output,
                [test[0], (test[1][0], "best 12 2 2 2")])
        print("exact-fit mutant rejected", output.splitlines())
        return
    raise AssertionError("exact-fit mutant survived")


def check(engine, stage, work, all_prefixes):
    cases = fixture("stock")
    rust = work / "witness"
    execute(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", rust])
    compare("Rust", execute([rust], batch(cases)), cases)
    if stage >= 2:
        cases.extend(fixture("cut"))
    if stage >= 3:
        cases.extend(fixture("replay"))
    if stage >= 4:
        cases.extend(fixture("search"))
        cases.extend(fixture("exact"))
    if stage >= 5:
        cases.extend(fixture("memo"))
    if stage >= 6:
        cases.extend(fixture("clamp"))
    if stage >= 7:
        cases.extend(fixture("audit"))
    if stage >= 8:
        cases.extend(fixture("stop"))
        cases.extend(prefixes(all_prefixes))
    if stage >= 9:
        cases.extend(fixture("serial"))
    if stage >= 10:
        cases.extend(fixture("finish"))
    if stage >= 11:
        speed = fixture("speed")
        cases.extend(speed)
        samples = execute([rust], batch(speed)).splitlines()
        compare("Rust metrics", "\n".join(s.rsplit(" ns ", 1)[0] for s in samples), speed)
        jobs = matrix("plain")
        compare("Rust scoped", execute([rust], batch(jobs)), jobs)
    if stage >= 13:
        import parallel_check
        threaded = fixture("threads") + fixture("waves") + parallel_check.examples()
        cases.extend(threaded)
        cases.extend(fixture("history"))
    cmd = [V, "run", HERE / "main.vva", *FLAGS, "--engine", engine, *GRANTS]
    output = execute(cmd, batch(cases))
    compare(engine, output, cases)
    if stage >= 7:
        for (query, _), result in zip(cases, output.splitlines()):
            if result.startswith("list ") and query.split()[0] in ("plan", "replay", "work"):
                mark(query, result)
            if query.startswith(("stop ", "resume ")) and " | " in result:
                mark_stop(query, result)
            if query.startswith("waves ") and " | list " in result:
                mark(query, result.rsplit(" | ", 1)[1])
    count = len(cases)
    if stage >= 4:
        mutation(cmd, work)
        count += census(engine, work)
    if stage >= 12:
        import twins
        count += twins.check(work, execute, V, FLAGS, engine)
    if stage >= 13:
        count += parallel_check.check(engine, work, fixture("finish") + threaded,
                                      V, FLAGS, GRANTS, execute, compare, batch)
    return count


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("engine", choices=["interpreter", "native"])
    p.add_argument("--through", type=int, choices=range(1, STAGES + 1), default=STAGES)
    p.add_argument("--prefixes", action="store_true", help="all 2768 winning prefixes")
    args = p.parse_args()
    target = ROOT / "target"
    target.mkdir(exist_ok=True)
    start = time.monotonic()
    try:
        with tempfile.TemporaryDirectory(dir=target) as d:
            count = check(args.engine, args.through, Path(d), args.prefixes)
    except Exception as e:
        print(f"{args.engine} expected={args.through} stages completed=0 batches failed {e}")
        raise
    print(f"{args.engine} expected={args.through} stages completed={args.through} "
          f"results={count} complete {time.monotonic() - start:.3f}s")
