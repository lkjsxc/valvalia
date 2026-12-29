"""One process per row. Interpretation includes checking the emitted IR."""
from pathlib import Path
from time import perf_counter
import os
import subprocess

from oracle import Graph


def workload(shape, n=128):
    lines = ["root doc 1", "root cache 2"]
    lines.extend(f"object {k} {k} Node" for k in range(1, n + 1))
    if shape == "chain":
        lines.extend(f"edge {k} {k} next {k+1}" for k in range(1, n))
    else:
        lines.extend(f"map {k} 1 2 {k}" for k in range(3, n + 1))
    return "\n".join(lines)


def scenario(shape, strategy):
    text = workload(shape)
    g = Graph(text)
    expected = ""
    for omit in [(), ("doc",), ("cache",), ("doc", "cache")]:
        text += "\n?" + strategy + " " + " ".join(omit)
        d = g.answer(omit)
        rounds, scan, wait = g.costs(d)
        visits = scan if strategy == "scan" else wait
        size = sum(g.objects[k][0] for k in d)
        reasons = sum(int(row.split()[1]) for row, args in g.reasons(d, omit).values() if args)
        expected += f"measure {rounds} {visits} {len(d)} {size} {sum(d.values())} {reasons}\n"
    return text, expected + ".\n"


def benchmark(command, label):
    for shape in ["chain", "wide"]:
        for strategy in ["scan", "wait"]:
            data, expected = scenario(shape, strategy)
            start = perf_counter()
            result = subprocess.run(command, input=data.encode(), capture_output=True, timeout=45)
            duration = perf_counter() - start
            if result.returncode or result.stderr or result.stdout != expected.encode():
                raise AssertionError((command, result.returncode, result.stderr[:500],
                                      result.stdout[:500], expected))
            costs = " ".join("/".join(line.split()[1:3]) for line in expected.splitlines()[:-1])
            print(f"{label} {shape} {strategy} {duration:.6f}s {costs}", flush=True)


def command(engine, ir, grants):
    compiler = Path(os.environ["VALVALIA_COMPILER"])
    if engine == "native":
        exe = ir.with_suffix(".elf")
        subprocess.run([compiler, "build", ir, "--no-store", *grants, "-o", exe],
                       check=True, timeout=45)
        return [exe]
    return [compiler, "run", ir, "--no-store", "--engine", engine, *grants]


if __name__ == "__main__":
    import sys
    benchmark(command(sys.argv[1], Path(sys.argv[2]), ["--grant", "input", "--grant", "out"]),
              sys.argv[1])
    print("complete 4/4 workloads")
