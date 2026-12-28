"""Cumulative differential checks. Run at the repository root."""
import probes
import threads
from speed import measure
from verify import inspect, counts, intervals, machines
import argparse
import difflib
import os
import random
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
COMPILER = os.environ["VALVALIA_COMPILER"]


def run(command, data="", timeout=45):
    result = subprocess.run(command, input=data, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise AssertionError(f"{command} exited {result.returncode}\n{result.stderr[:1500]}\n{result.stdout[:500]}")
    return result.stdout


def cases():
    yield "spacing", "  fn  001 -8\n\nblock 0\n lit 7 -2147483648\nret 7 0\nend"
    for path in sorted((HERE / "fixtures").glob("*.lp")):
        yield path.stem, path.read_text()
    # Force a second bit-vector word and keep its highest value live
    # across both successors. No original input is a compile-time constant.
    yield "wide", ("fn 2 -3\nblock 0\nin 0 0\nin 1 1\n" + "add 0 0 1\n" * 70 +
                   "br 0 1 2\nblock 1\nret 0 1\nblock 2\nret 1 0\nend")
    rng = random.Random(4288)
    for n in range(16):
        lines = [f"fn {rng.randint(-25, 25)} {rng.randint(-25, 25)}",
                 "block 0", "in 0 0", "in 1 1", "lt 2 0 1", "br 2 1 2"]
        for b in range(1, 4):
            lines.append(f"block {b}")
            for _ in range(6):
                op = rng.choice(["mul", "add", "eq", "div", "sub", "mov", "lit"])
                d, x, y = rng.choices(range(6), k=3)
                if op == "lit":
                    lines.append(f"lit {d} {rng.randrange(-50, 50)}")
                elif op == "mov":
                    lines.append(f"mov {d} {x}")
                else:
                    lines.append(f"{op} {d} {x} {y}")
            lines.append("go 3" if b < 3 else "ret 3 4")
        yield f"seed-{n}", "\n".join(lines + ["end"])
    for i, bad in enumerate([
        "", "fun 2", "fn a 7", "fn 2 1\nend", "fn 0 0\nblock 1",
        "fn 7 -1\nblock 0\nret 1 1", "fn 0 1\nret 0 1",
        *["fn 0 1\nblock 0\n" + line + "\nend" for line in [
            "end", "bad", "in 1 2", "ret 32 0", "go 0", "go 1",
            "br 1 1 512", "lit 0 2147483648", "add 0 1", "lt -1 2 0",
        ]],
    ]):
        yield f"error{i}", bad


def compare(name, expected, actual):
    if actual != expected:
        diff = difflib.unified_diff(expected.splitlines(True), actual.splitlines(True),
                                    "rust", "valvalia", n=2)
        raise AssertionError(f"{name}\n{''.join(diff)[:1200]}")


def mutation(command, oracle, tmp, engine):
    # Copy the real product and replace only the parallel copy scheduler.
    for file in HERE.glob("*.vva"):
        shutil.copy(file, tmp)
    lower = tmp / "lower.vva"
    src = lower.read_text()
    begin = src.index("    while !pending.is_empty()")
    end = src.index("    code\n}", begin)
    lower.write_text(src[:begin] + "    for m in pending { emit(&mut code, m); }\n" + src[end:])
    data = "8\n" + (HERE / "fixtures/swap.lp").read_text()
    expected = run([oracle], data)
    good = run(command, data)
    compare("swap", expected, inspect("swap", 8, expected, good))
    mutant = command.copy()
    mutant[2] = str(tmp / "main.vva")
    bad = run(mutant, data)
    try:
        inspect("swap", 8, expected, bad)
    except AssertionError as e:
        assert str(e) == "swap lower expected 13 7, got 13 13", str(e)
        print(f"PASS {engine} swap correct 13 7, rejected mutant {e}")
    else:
        raise AssertionError("sequential phi copies survived")


def check(engine, stage, tmp, mutate):
    oracle = str(tmp / "oracle")
    run(["rustc", "--edition=2021", str(HERE / "oracle.rs"), "-o", oracle])
    specimens = list(cases())
    data = f"{min(stage, 12)}\n" + "%".join(s for _, s in specimens)
    expected = run([oracle], data)
    command = [COMPILER, "run", str(HERE / "main.vva"), "--engine", engine,
               "--grant", "input", "--grant", "out"]
    if mutate:
        return mutation(command, oracle, tmp, engine)
    actual = run(command, data)
    if stage >= 13:
        threads.parallel(command, specimens, actual, run, compare)
        if engine == "native":
            threads.observe(COMPILER, HERE / "main.vva", tmp, run)
    if stage >= 10:
        actual = machines(actual, expected)
    if stage >= 9:
        actual = intervals(oracle, run, actual, compare)
    for result in [actual, expected]:
        assert result.count("%\n") == len(specimens) and result.endswith("%\n")
    for (name, _), want, got in zip(specimens, expected.split("%\n"), actual.split("%\n")):
        compare(name, want, inspect(name, stage, want, got))
    if stage >= 6:
        counts(oracle, run, actual, ["fold"] if stage == 6 else ["fold", "common", "dead"])
    if stage >= 11:
        measure("rust", 24, oracle)
        measure(engine, 24)
    if stage >= 12:
        probes.check(COMPILER, engine, tmp, run)
    print(f"PASS {engine} through {stage} complete {len(specimens)}/{len(specimens)} cases")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    parser.add_argument("--mutation", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir="target") as path:
        check(args.engine, args.through, Path(path), args.mutation)
