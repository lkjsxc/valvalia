"""Recompute all four series directly from the latest versions of the eight jobs."""
from pathlib import Path
import os

HERE = Path(__file__).resolve().parent


def answers():
    out = ""
    for layout in ("shared", "disjoint"):
        versions = [1]*8
        totals = []
        for i in range(16):
            versions[i%8] += 1
            total = 0
            for job, version in enumerate(versions):
                file = int(job == 7) if layout == "shared" else job
                for n in range(1, 65):
                    total += (file*64+n)*(31+(n+3*job+version)%5)
            totals.append(total)
        for mode, rows in [("rebuild", 16*8*64), ("update", 16*64)]:
            out += f"{layout} {mode} {rows} 1042 " + " ".join(map(str, totals)) + "\n"
    return out


def verify(root, engine, run, compare):
    expected = root / "speed.expected"
    expected.write_text(answers())
    v = Path(os.environ["VALVALIA_COMPILER"])
    rust = root / "speed"
    run(["rustc", "--edition=2021", "-O", HERE / "speed.rs", "-o", rust])
    for label, argv in [("rust", [rust]), (engine, [
            v, "run", HERE / "bench.vva", "--no-store", "--library-dir", v.parent / "library",
            "--engine", engine, "--grant", "clock", "--grant", "out"])]:
        results = run(argv, timeout=360).decode().splitlines()
        compare(expected, "".join(s.rsplit(" ", 1)[0] + "\n" for s in results).encode())
        for result in results:
            layout, method, rows, peak, *_, ns = result.split()
            assert int(ns) > 0
            print(label, layout, method, rows, "rows", peak, "bytes", ns, "ns", flush=True)
