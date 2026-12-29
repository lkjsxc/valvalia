"""Check the same complete results as check.py before reporting times."""
import argparse
from check import V, HERE, FLAGS, GRANTS, TMP, run, compare
from oracle import expected


def measure(engine, case):
    sheet = (HERE / "fixtures" / f"{case}.txt").read_text()
    pairs = [(s, expected(s)) for s in (sheet, sheet.replace("scan", "active", 1))]
    if pairs[0][1].split("counts ")[0] != pairs[1][1].split("counts ")[0]:
        raise ValueError("different traces")
    data = "%\n".join(s for s, _ in pairs).encode()
    if engine == "rust":
        run(["rustc", "--edition=2024", "-O", HERE / "compare.rs", "-o", TMP / "speed"])
        cmd = [TMP / "speed", "time"]
    else:
        cmd = [V, "run", HERE / "profile.vva", *FLAGS, "--engine", engine,
               *GRANTS, "--grant", "clock"]
    chunks = run(cmd, data).decode().split(".\n")
    if chunks.pop() or len(chunks) != len(pairs):
        raise ValueError("incomplete run")
    samples = []
    for chunk, pair in zip(chunks, pairs):
        header, reply = chunk.split("\n", 1)
        compare(engine, [pair], (reply + ".\n").encode())
        unit, number = header.split()
        if unit != "ns" or int(number) <= 0:
            raise ValueError(header)
        samples.append((pair[0].split()[0], number, reply.splitlines()[-1]))
    for sample in samples:
        print(engine, case, *sample)
    print("complete expected=2 completed=2 results=2 missing=0")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native", "rust"])
    parser.add_argument("case", choices=["holds", "busy", "black"])
    args = parser.parse_args()
    measure(args.engine, args.case)
