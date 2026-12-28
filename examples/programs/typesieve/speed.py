"""Generate two whole programs with independently known types."""
import sys
import tempfile
from pathlib import Path
from check import TARGET, command, compare, witness


def workloads(groups=200, depth=100, arms=400):
    # Sibling chains cap the recursive parser stack while exercising many
    # nested environments. Every level uses the preceding definition.
    chain = "let x = 1 in " + "let x = x in " * (depth - 1) + "x"
    yield "bindings", "infer\n(" + ",".join([chain] * groups) + ")", (
        "(" + ", ".join(["Int"] * groups) + ")\n")
    branches = " | ".join(f"{n} -> {n}" for n in range(arms - 1))
    yield "match", "infer\nmatch 0 with " + branches + " | _ -> 0 end", "Int\n"


def measure(engine, rust, program):
    for name, text, answer in workloads():
        model = compare(rust, text, answer, "rust " + name, 90)
        trial = compare(program, text, answer, engine + " " + name, 2400)
        print(f"{name} {engine}/rust {trial/model:.2f}", flush=True)
    print(f"complete {engine} 2/2 timings")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=TARGET) as directory:
        rust = witness(Path(directory))
        for engine in sys.argv[1:]:
            measure(engine, rust, command(engine))
