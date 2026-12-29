"""Compare all 585 short traces in batches, including the empty prefix."""
from itertools import product
import sys

from check import ROOT, V, WORK, FLAGS, grants, compare, run
from oracle import Trace


def exhaustive(engine):
    WORK.mkdir(parents=True, exist_ok=True)
    rust = WORK / "reference"
    run(["rustc", "--edition=2021", ROOT / "reference.rs", "-o", rust])
    ir = WORK / "exhaustive.vvair"
    run([V, "ir", ROOT / "main.vva", *FLAGS, "-o", ir])
    events = list(product(range(2), "RW", range(2)))
    traces = [Trace(s) for n in range(4) for s in product(events, repeat=n)]
    assert len(traces) == 585
    done = 0
    for at in range(0, len(traces), 39):
        group = traces[at:at+39]
        data = "".join(t.source() + "\n" for t in group).encode()
        expected = "".join(t.answer(i) for i, t in enumerate(group, 1)).encode()
        (WORK / f"short-{at}.out").write_bytes(expected)
        compare(f"Rust at {at}", run([rust], data), expected)
        cmd = [V, "run", ir, *FLAGS, "--engine", engine, *grants(1)]
        compare(f"{engine} at {at}", run(cmd, data), expected)
        done += len(group)
        print(engine, done, flush=True)
    print(f"complete {engine} Rust and Python {done}/585")


if __name__ == "__main__":
    exhaustive(sys.argv[1])
