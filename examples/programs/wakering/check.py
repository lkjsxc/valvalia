"""Compare the valvalia and Rust executors with independent schedules."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

from oracle import simulate
from timing import measure
from ownership import verify

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
WORK = ROOT / "target" / "wakering"
V = os.environ["VALVALIA_COMPILER"]


def run(*cmd):
    return subprocess.run(cmd, cwd=ROOT, check=True, stdout=subprocess.PIPE,
                          timeout=150).stdout


def compare(name, actual, expected):
    if actual != expected:
        a, b = actual.splitlines(keepends=True), expected.splitlines(keepends=True)
        i = next((i for i, pair in enumerate(zip(a, b)) if pair[0] != pair[1]), min(len(a), len(b)))
        raise SystemExit(f"{name} line {i+1}: got {a[i:i+1]!r}, expected {b[i:i+1]!r}")
    print(f"{name} matched {len(actual.splitlines())} lines", flush=True)


def timers():
    deadlines = [(i * 37 + 11) % 23 for i in range(200)]
    trace = [f"{i} poll {i}\n" for i in range(200)]
    for t, i in sorted((t, i) for i, t in enumerate(deadlines)):
        trace.append(f"{i} poll {i}\n{i} fire {t}\n")
    trace.extend(f"{i} result {t}\n" for i, t in enumerate(deadlines))
    return "".join(trace).encode()


def channels():
    # Ordered list of actions. Each successful write enables one read.
    trace = ["0 poll 0\n0 empty 0\n"]
    for i in range(1, 6):
        op = "put" if i == 1 else "blocked"
        trace.append(f"{i} poll {i}\n{i} {op} {10+i}\n")
    for i in range(1, 4):
        trace.append(f"0 poll 0\n0 get {10+i}\n")
        op = "refused" if i == 3 else "put"
        trace.append(f"{i+1} poll {i+1}\n{i+1} {op} {11+i}\n")
    trace.append("0 poll 0\n0 end 3\n5 poll 5\n5 refused 15\n")
    for i, result in enumerate([3, 11, 12, 13, 0, 0]):
        trace.append(f"{i} result {result}\n")
    return ("".join(trace) + "peak 1\n").encode()


def expected(stage):
    answer = (HERE / "rounds.txt").read_bytes()
    if stage >= 2:
        answer += (HERE / "wake.txt").read_bytes()
    if stage >= 3:
        answer += timers()
    if stage >= 4:
        answer += channels()
    if stage >= 5:
        answer += (HERE / "join.txt").read_bytes()
    if stage >= 6:
        answer += (HERE / "race.txt").read_bytes()
    if stage >= 7:
        answer += (HERE / "retry.txt").read_bytes()
    if stage >= 8:
        answer += (HERE / "cleanup.txt").read_bytes()
    if stage >= 9:
        answer += (HERE / "manual.txt").read_bytes()
    return answer


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 13))
    parser.add_argument("--mutant", action="store_true")
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    if args.mutant and args.through != 6:
        parser.error("run the negative control through 6")
    WORK.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        dest = Path(tmp)
        for path in HERE.glob("*.vva"):
            if path.name not in {"main.vva", "straight.vva"}:
                (dest / path.with_suffix(".rs").name).write_bytes(path.read_bytes())
        (dest / "witness.rs").write_bytes((HERE / "witness.rs").read_bytes())
        rust = dest / "witness"
        run("rustc", "--edition=2021", "-O", dest / "witness.rs", "-o", rust)
        answer = expected(args.through)
        compare("rust", run(rust, str(args.through)), answer)
        root = HERE
        if args.mutant:
            root = dest
            for path in HERE.glob("*.vva"):
                source = path.read_text()
                if path.name == "select.vva":
                    line = "cx.withdraw(self.port, cx.current);"
                    assert source.count(line) == 1
                    source = source.replace(line, "")
                (dest / path.name).write_text(source)
        base = [V, "run", root / "main.vva", "--engine", args.engine,
                "--no-store", "--grant", "out", "--grant", "args", "--grant"]
        compare(args.engine, run(*base, f"files={dest}", "--", str(args.through)), answer)
        if args.through >= 10:
            for name in ["tiny.txt", "busy.txt"]:
                answer = simulate(HERE / name)
                compare("rust " + name, run(rust, "service", HERE / name), answer)
                actual = run(*base, f"files={HERE}", "--", "service", name)
                compare(args.engine + " " + name, actual, answer)
                print(actual.splitlines()[-1].decode(), flush=True)
        if args.through >= 11:
            measure(V, root / "main.vva", dest, rust, args.engine, args.full, run)
        if args.through >= 12:
            verify(V, dest, args.engine, run)


if __name__ == "__main__":
    main()
