"""Compare every first freeze time with a bounded multi-source BFS."""

import argparse
import os
import subprocess
from collections import deque
from pathlib import Path

HERE = Path(__file__).resolve().parent


def oracle(data):
    header, *rows = data.splitlines()
    height, width, ticks = map(int, header.split())
    assert 1 <= height <= 16 and 1 <= width <= 16 and 0 <= ticks <= 20
    assert len(rows) == height and all(len(row) == width for row in rows)
    initial = {"#": -2, ".": -1, "F": 0}
    times = [[initial[cell] for cell in row] for row in rows]
    queue = deque((y, x) for y, row in enumerate(rows)
                  for x, cell in enumerate(row) if cell == "F")
    while queue:
        y, x = queue.popleft()
        if times[y][x] == ticks:
            continue
        for r, c in ((y-1, x), (y+1, x), (y, x-1), (y, x+1)):
            if 0 <= r < height and 0 <= c < width and times[r][c] == -1:
                times[r][c] = times[y][x] + 1
                queue.append((r, c))
    return "".join(" ".join(map(str, row)) + "\n" for row in times)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=["interpreter", "native"])
    engine = parser.parse_args().engine
    compiler = os.environ.get("VALVALIA_COMPILER", "valvalia")
    command = [compiler, "run", HERE / "main.vva", "--engine", engine,
               "--grant", "input", "--grant", "out"]
    cases = sorted((HERE / "cases").glob("*.in"))
    passed = 0
    if not cases:
        raise SystemExit("failed: no fixtures")
    for case in cases:
        data = case.read_text()
        expected = oracle(data)
        for threads in (1, 2):
            result = subprocess.run(command + ["--grant", f"threads={threads}"],
                                    input=data, text=True, stdout=subprocess.PIPE)
            if result.returncode or result.stdout != expected:
                raise SystemExit(
                    f"{engine} failed after {passed}/{2*len(cases)} runs: "
                    f"{case.name} threads={threads} exit={result.returncode}\n"
                    f"expected {expected!r}\nreceived {result.stdout!r}")
            passed += 1
    print(f"{engine} complete: {len(cases)} cases, threads=1,2, "
          f"{passed}/{2*len(cases)} runs passed")


if __name__ == "__main__":
    main()
