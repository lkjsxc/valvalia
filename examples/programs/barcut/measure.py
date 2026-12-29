"""Time the serial search only. Check every trial including the warmup."""
from pathlib import Path
from statistics import median
import argparse
import shutil
import tempfile

from check import V, FLAGS, GRANTS, HERE, ROOT, execute, fixture, batch, compare


def trial(cmd, cases, repeats):
    text = execute(cmd, batch(cases) * (repeats + 1))
    split = [line.rsplit(" ns ", 1) for line in text.splitlines()]
    compare("trial", "\n".join(pair[0] for pair in split), cases * (repeats + 1))
    ticks = [int(ns) for _, ns in split][len(cases):]
    return [int(median(ticks[k::len(cases)])) for k in range(len(cases))]


def earlier(work):
    folder = work / "old"
    folder.mkdir()
    for path in HERE.glob("*.vva"):
        shutil.copy(path, folder)
    memo = folder / "memo.vva"
    text = memo.read_text()
    begin = text.index("    let mut i = 0usize;", text.index("fn bucket("))
    end = text.index("    hash\n}", begin)
    memo.write_text(text[:begin] + """    for length in key.left {
        hash = (hash * 31 + length) % BUCKETS;
    }
""" + text[end:])
    return folder / "main.vva"


def compare_times(work, engine, repeats):
    cases = fixture("speed")
    rust = work / "reference"
    execute(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", rust])
    args = [*FLAGS, "--engine", engine, "--entry", "measure", *GRANTS, "--grant", "clock"]
    rust_ticks = trial([rust], cases, repeats)
    before = trial([V, "run", earlier(work), *args], cases, repeats)
    after = trial([V, "run", HERE / "main.vva", *args], cases, repeats)
    print("job policy rust_ns previous_ns current_ns")
    for i, (query, _) in enumerate(cases):
        print(["repeat", "near", "impossible"][i//4], query.split()[-2],
              rust_ticks[i], before[i], after[i])
    n = len(cases) * 3 * (1 + repeats)
    print(f"{engine} expected={n} completed={n} results={len(cases)} complete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()
    target = ROOT / "target"
    target.mkdir(exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=target) as t:
            compare_times(Path(t), args.engine, args.repeat)
    except Exception as exc:
        print(f"expected=12 timed cases completed=0 batches failed {exc}")
        raise
