"""Check full replies before reporting matched in-program measurements."""
import argparse
from statistics import median
from check import V, HERE, FLAGS, GRANTS, TMP, run
from oracle import expected


# Alternate which path runs first so each occupies both positions equally.
TRIALS = 8


def measure(engine, case):
    sheet = (HERE / "fixtures" / f"{case}.txt").read_text()
    pairs = [(s, expected(s)) for s in (sheet, sheet.replace("scan", "active", 1))]
    if pairs[0][1].split("counts ")[0] != pairs[1][1].split("counts ")[0]:
        raise ValueError("different traces")
    order = [pair for i in range(TRIALS) for pair in (pairs if i % 2 == 0 else pairs[::-1])]
    data = "%\n".join(s for s, _ in order).encode()
    if engine == "rust":
        run(["rustc", "--edition=2024", "-O", HERE / "compare.rs", "-o", TMP / "speed"])
        cmd = [TMP / "speed", "time"]
    else:
        cmd = [V, "run", HERE / "profile.vva", *FLAGS, "--engine", engine,
               *GRANTS, "--grant", "clock"]
    chunks = run(cmd, data).decode().split(".\n")
    if chunks.pop() or len(chunks) != len(order):
        raise ValueError("incomplete run")
    samples = {"scan": [], "active": []}
    for i, (chunk, (source, want)) in enumerate(zip(chunks, order)):
        header, reply = chunk.split("\n", 1)
        if reply != want:
            raise ValueError(f"{engine} {case} trace or counters differ at trial {i//2}")
        unit, number = header.split()
        if unit != "ns" or int(number) <= 0:
            raise ValueError(header)
        samples[source.split()[0]].append(int(number))
    for source, answer in pairs:
        mode = source.split()[0]
        times = samples[mode]
        if len(times) != TRIALS or not times:
            raise ValueError(f"missing {mode} measurements")
        print("samples", mode, *times)
        print(engine, case, mode, int(median(times)), answer.splitlines()[-1])
    n = len(order)
    print(f"complete expected={n} completed={n} results={n} missing=0")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native", "rust"])
    parser.add_argument("case", choices=["holds", "busy", "black"])
    args = parser.parse_args()
    measure(args.engine, args.case)
