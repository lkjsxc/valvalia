"""Process-level comparisons on identical scripts. The parent owns the clock."""
from pathlib import Path
from time import perf_counter

from oracle import Position, divide, report

FIX = Path(__file__).resolve().parent / "fixtures"


def cases():
    initial = (FIX / "geometry").read_text().splitlines()[0]
    yield "opening", "count 3\n", divide(Position.parse(initial), 3)
    positions = (FIX / "endgames").read_text().splitlines()
    for cold in [True, False]:
        script, answers = "", ""
        for i in range(10 if cold else 10 + len(positions)):
            if cold or i == 0:
                script += "table 257\n"
                answers += "table 257\n"
            fen = positions[i % len(positions)]
            b = Position.parse(fen)
            script += f"position {fen}\ncached 3\n"
            answers += f"{fen}\n{report(b, 3)}\n"
            if not cold and i >= len(positions):
                script += "stats\n"
                answers += "nodes 1 cutoffs 0 hits 1 collisions 0\n"
        yield "cold" if cold else "warm", script, answers


def measure(run, verify, cmd, rust, engine):
    count = 0
    for label, script, expected in cases():
        timings = []
        for name, program in [("Rust", [rust]), (engine, cmd)]:
            start = perf_counter()
            got = run(program, script)
            timings.append(perf_counter() - start)
            verify(name, expected, got)
        count += len(expected.splitlines())
        print(f"{label} Rust={timings[0]:.6f}s {engine}={timings[1]:.6f}s "
              f"ratio={timings[1]/timings[0]:.2f}", flush=True)
    return count
