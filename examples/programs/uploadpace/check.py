"""Batch workloads through independent implementations, one engine at a time."""
import argparse
import difflib
import os
from pathlib import Path
import subprocess
import tempfile
import oracle

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]


def run(command, data=b"", timeout=45):
    p = subprocess.run(command, input=data, stdout=subprocess.PIPE, timeout=timeout)
    p.check_returncode()
    return p.stdout


def cases(stage):
    rows = (HERE / "fixtures/bounds.txt").read_text().splitlines()
    results = (HERE / "fixtures/bounds.out").read_text().splitlines()
    yield from zip(rows, [r + "\n" for r in results], strict=True)
    base = "inspect 1 1 0 0 0 0 0"
    yield base + " " * 4096, "error line 0\n"
    yield base + " 0 start 0 " + "z"*25 + " 1", "error name 12\n"
    many = base + "".join(f" 0 start 0 job{i} 1" for i in range(64))
    yield many, "valid 1 1 64 64\n"
    yield many + " 0 start 0 extra 2", "error events 329\n"


    if stage >= 2:
        yield from oracle.workloads(HERE / "fixtures/fifo.txt")


def command(engine, source):
    return [V, "run", source, *FLAGS, "--engine", engine, "--grant", "input", "--grant", "out"]


def compare(tool, actual, samples):
    replies = actual.decode().split(".\n")
    if len(replies) != len(samples) + 1 or replies[-1]:
        raise AssertionError(f"{tool} framing {len(replies)-1} vs {len(samples)}")
    for i, (line, expected) in enumerate(samples):
        if replies[i] != expected:
            diff = difflib.unified_diff(expected.splitlines(), replies[i].splitlines(),
                                        "expected", tool, lineterm="")
            raise AssertionError(f"case {i} {line[:150]}\n" + "\n".join(diff)[:1600])


def verify(engine, stage, work):
    samples = list(cases(stage))
    data = "".join(s + "\n" for s, _ in samples).encode()
    model = work / "rust"
    run(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", model])
    compare("rust", run([model], data), samples)
    compare(engine, run(command(engine, HERE / "main.vva"), data), samples)
    return len(samples)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 3))
    args = parser.parse_args()
    target = ROOT / "target" / "uploadpace"
    target.mkdir(parents=True, exist_ok=True)
    scope = f"{args.engine} + Rust through {args.through}"
    try:
        with tempfile.TemporaryDirectory(dir=target) as temp:
            count = verify(args.engine, args.through, Path(temp))
        print(f"complete {scope}, {count}/{count} workloads")
    except Exception as error:
        print(f"failed {scope}, incomplete due to {error}")
        raise


if __name__ == "__main__":
    main()
