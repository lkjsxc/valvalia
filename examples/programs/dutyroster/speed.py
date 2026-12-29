"""Time a complete stream after compilation, checking the bytes of each run."""
import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import subprocess

from check import HERE, ROOT, GRANTS, compare, execute
import oracle


def workload(mode):
    # 32 adjacent 45-minute shifts each day. Keep the exceptions separate
    # from the base rows and reconstruct the mapping at each query.
    inputs = ["zone Fixed 0"]
    answers = []
    people = {}
    original = {}
    for i in range(32):
        h, m = divmod(45 * i, 60)
        person = f"Op{i}"
        people[i + 1] = person
        inputs.append(f"series {i+1} T{i//8} {person} Fixed 0 {h:02}:{m:02} 45 earlier daily 14")
        for day in range(14):
            original[i + 1, day] = oracle.resolve(day * 1440 + i * 45, 0, [], False)
    inputs.append(f"measure {mode}")
    moves = {}
    expanded = examined = staged = payload = 0

    def rebuild(exceptions):
        live = {}
        for key, utc in original.items():
            start = exceptions.get(key, utc)
            live[key] = (start, start + 45)
        return live

    def query(lo, hi):
        nonlocal expanded, examined
        live = rebuild(moves)
        if mode == "fresh":
            expanded += len(original)
            examined += len(live)
        else:
            examined += sum(lo - 45 < a < hi for a, _ in live.values())
        return {k: v for k, v in live.items() if v[0] < hi and v[1] > lo}

    for i in range(24):
        day = i % 14
        lo, hi = day * 1440, (day + 1) * 1440
        if i % 6 == 0:
            # Edits for two different teams lose the first 15 minutes.
            inputs += [f"batch {lo} {hi}", f"move 1 {day} {day} 00:15 earlier",
                       f"move 9 {day} {day} 06:15 earlier", "end"]
            trial = rebuild({**moves, (1, day): lo + 15, (9, day): lo + 375})
            before = query(lo, hi)
            gap = next((a, b) for a, b, keys in oracle.spans(trial, lo, hi) if not keys)
            answers.append(f"reject gap {gap[0]} {gap[1]}")
            staged += 2
            payload += 4 * (32 + 48 + 27 + 40) + 2 * 42
            payload += (len(before) + 2) * 32 + len(original) * (75 + 32)
        elif i % 3 == 1:
            inputs.append(f"move 4 {day} {day} 02:20 earlier")
            moves[4, day] = oracle.resolve(lo + 140, 0, [], False)
            answers.append(f"changed 4.{day}")
        elif i % 6 == 5:
            inputs.append(f"restore 4 {day}")
            moves.pop((4, day), None)
            answers.append(f"changed 4.{day}")
        inputs.append(f"show {lo} {hi}")
        answers += oracle.show(query(lo, hi), people, lo, hi)
    inputs.append("counts")
    answers.append(f"counts {expanded} {examined} {staged} {payload}")
    return oracle.lines(inputs), oracle.lines(answers)


def time_run(cmd, data, answer, name):
    start = perf_counter()
    result = subprocess.run(cmd, input=data, capture_output=True, timeout=600)
    seconds = perf_counter() - start
    if result.returncode or result.stderr:
        raise SystemExit(f"{cmd} failed {result.returncode} {result.stderr.decode()}")
    compare(name, result.stdout, answer)
    print(name, f"{seconds:.6f}s", result.stdout.splitlines()[-1].decode(), flush=True)


def benchmark(engine, tmp, compiler, flags, rust):
    ir = Path(tmp) / "roster.vvair"
    execute([compiler, "ir", HERE / "main.vva", *flags, "-o", ir])
    if engine == "native":
        image = Path(tmp) / "roster"
        execute([compiler, "build", ir, *flags, *GRANTS, "--grant", "threads=1", "-o", image])
        command = [image]
    else:
        command = [compiler, "run", ir, *flags, "--engine", engine, *GRANTS, "--grant", "threads=1"]
    for mode in ("fresh", "index"):
        data, expected = workload(mode)
        time_run([rust], data, expected, f"rust {mode}")
        time_run(command, data, expected, f"{engine} {mode}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    args = parser.parse_args()
    compiler = Path(os.environ["VALVALIA_COMPILER"]).resolve()
    flags = ["--no-store", "--library-dir", compiler.parent / "library"]
    with TemporaryDirectory(dir=ROOT / "target") as tmp:
        rust = Path(tmp) / "rust"
        execute(["rustc", "--edition=2021", "-O", "-Adead_code", HERE / "compare.rs", "-o", rust])
        benchmark(args.engine, tmp, compiler, flags, rust)


if __name__ == "__main__":
    main()
