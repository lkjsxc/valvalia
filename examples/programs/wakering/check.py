"""Compare the valvalia and Rust executors with independent schedules."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
WORK = ROOT / "target" / "wakering"
V = os.environ["VALVALIA_COMPILER"]


def run(*cmd):
    return subprocess.run(cmd, cwd=ROOT, check=True, stdout=subprocess.PIPE,
                          timeout=50).stdout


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


def expected(stage):
    answer = (HERE / "rounds.txt").read_bytes()
    if stage >= 2:
        answer += (HERE / "wake.txt").read_bytes()
    if stage >= 3:
        answer += timers()
    return answer


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 4))
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        dest = Path(tmp)
        for path in HERE.glob("*.vva"):
            if path.name != "main.vva":
                (dest / path.with_suffix(".rs").name).write_bytes(path.read_bytes())
        (dest / "witness.rs").write_bytes((HERE / "witness.rs").read_bytes())
        rust = dest / "witness"
        run("rustc", "--edition=2021", dest / "witness.rs", "-o", rust)
        answer = expected(args.through)
        compare("rust", run(rust, str(args.through)), answer)
        compare(args.engine, run(V, "run", HERE / "main.vva", "--engine", args.engine,
                                 "--no-store", "--grant", "out", "--grant", "args", "--", str(args.through)), answer)


if __name__ == "__main__":
    main()
