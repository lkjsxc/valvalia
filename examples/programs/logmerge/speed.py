"""Compare a full sort and bounded heap with an identical publication oracle."""
import argparse
import platform
import sys
from time import perf_counter_ns

from check import V, FLAGS, GRANTS, HERE, TARGET, run
from oracle import replay, script


def workloads(size=80):
    for stalled in (False, True):
        steps = []
        for i in range(size):
            columns = []
            for job in range(4):
                value = f"{i} I j{job}\n".encode()
                if not stalled or job != 3:
                    value += f"@ {i+1}\n".encode()
                columns.append(value)
            steps.append(tuple(columns))
        steps.append((None,)*4)
        for k in (1, 8):
            expected = replay(steps, k)
            transfers = []
            peak = int(replay(steps, k, stats=True, transfers=transfers).split(b"peaks ")[1].split()[2])
            for mode in ("sort", "heap"):
                name = ("stalled" if stalled else "frequent", k, mode)
                yield name, script(steps, mode+"-work", k), expected, peak, sum(transfers) if mode == "heap" else 0


def timed(command, data, expected, peak, expected_offers):
    start = perf_counter_ns()
    output = run(command, data, limit=180)
    elapsed = (perf_counter_ns()-start)/1e6
    body, tail = output.rsplit(b"work ", 1)
    counters, end = tail.split(b"\n", 1)
    assert body + end == expected
    comparisons, offered, returned, copied, queued = map(int, counters.split())
    payload = sum(len(bytes.fromhex(line.split()[3].decode()))
                  for line in body.splitlines() if line[:1].isdigit())
    rows = sum(line[:1].isdigit() for line in body.splitlines())
    assert comparisons > 0 and copied == payload and queued == peak
    assert offered == expected_offers
    assert offered - returned == (rows if expected_offers else 0)
    return round(elapsed, 3), counters.decode()


def measure(command, engine, size=80):
    results = []
    for name, data, expected, peak, expected_offers in workloads(size):
        ms, counters = timed(command, data, expected, peak, expected_offers)
        print(engine, *name, ms, counters, flush=True)
        results.append(counters)
    assert len(results) == 8
    print(engine, "speed 8/8 complete", flush=True)
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["native", "interpreter", "rust"])
    parser.add_argument("--size", type=int, default=80)
    parser.add_argument("--ir", type=str)
    args = parser.parse_args()
    print(platform.node(), args.engine, "rows per job", args.size, flush=True)
    TARGET.mkdir(exist_ok=True, parents=True)
    if args.engine == "rust":
        exe = TARGET / "rust-speed"
        run(["rustc", "--edition=2021", "-O", HERE/"witness.rs", "-o", exe])
        command = [exe]
    else:
        ir = args.ir or TARGET/"speed.vvair"
        if not args.ir:
            run([V, "ir", HERE/"main.vva", *FLAGS, "-o", ir])
        if args.engine == "native":
            exe = TARGET / "speed"
            run([V, "build", ir, *FLAGS, *GRANTS, "-o", exe])
            command = [exe]
        else:
            command = [V, "run", ir, *FLAGS, *GRANTS, "--engine", "interpreter"]
    measure(command, args.engine, args.size)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"speed failed: {exc}", file=sys.stderr)
        raise
