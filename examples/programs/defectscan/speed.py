"""Matched end-to-end process times. Each run must match the pixel oracle."""
import time
from metrics import counters

from oracle import replies


def workloads():
    yield "solid", ["#" * 64] * 96
    yield "checker", [("#." if y % 2 else ".#") * 32 for y in range(96)]
    yield "scratches", ["#" * 64 if y in (28, 62, 94) else "#..." * 16 for y in range(96)]


def encode(rows, cuts, mode=""):
    layout = ",".join(map(str, cuts)) or "-"
    return ("\n".join([f"64 4 {layout}{mode}", *rows, "end", ""])).encode()


def timed(command, data, want, call, same):
    start = time.perf_counter_ns()
    got = call(command, data)
    elapsed = (time.perf_counter_ns() - start) * 1e-6
    same("timed output", got, want)
    return elapsed


def measure(check, call, same):
    for name, roll in workloads():
        expected = "".join(replies(roll, 4)).encode()
        for cuts in ([], [16, 32, 48]):
            data = encode(roll, cuts)
            rust = timed([check.scoped, "--serial"], data, expected, call, same)
            ms = timed(check.command, data, expected, call, same)
            print(f"time {check.engine} {name} {len(cuts)+1} {ms:.3f} rust {rust:.3f}", flush=True)
            stats = counters(roll, cuts)
            trace = replies(roll, 4)
            trace[-1:-1] = stats
            check.expect("instrumented " + name, encode(roll, cuts, " stats"),
                         "".join(trace).encode())
            print("measure", name, len(cuts)+1, " / ".join(s.strip() for s in stats), flush=True)
            check.count += 1


def reduced(check, here, call, same):
    expected = "".join(f"group {y} {x} 1 {y} {x} {y+1} {x+1} 4\n"
                       for y in range(96) for x in range(64) if (x+y) % 2).encode()
    command = check.compile(here / "fixtures/reduced.vva", "reduced", grants=["--grant", "out"])
    elapsed = timed(command, b"", expected, call, same)
    print(f"reduced {check.engine} {elapsed:.3f} ms, 3072 groups")
    check.count += 1
