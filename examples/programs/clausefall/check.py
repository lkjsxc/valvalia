"""Independent answer, model and proof checks."""
import argparse
import itertools
import os
from pathlib import Path
import random
import subprocess
import time

HERE = Path(__file__).parent
COMPILER = os.environ["VALVALIA_COMPILER"]


def run(engine, cases):
    start = time.monotonic()
    proc = subprocess.run(
        [COMPILER, "run", HERE / "main.vva", "--engine", engine,
         "--grant", "input", "--grant", "out"],
        input="\n%\n".join(cases), text=True, stdout=subprocess.PIPE, check=True)
    answers = proc.stdout.splitlines()
    assert len(answers) == len(cases), (len(answers), len(cases))
    return answers, time.monotonic() - start


def satisfies(clauses, model):
    return all(any(lit in model for lit in clause) for clause in clauses)


def brute(n, clauses):
    return any(satisfies(clauses, set(bits))
               for bits in itertools.product(*[(i, -i) for i in range(1, n+1)]))


def cnf(n, clauses):
    return f"p cnf {n} {len(clauses)}\n" + "".join(
        " ".join(map(str, clause)) + " 0\n" for clause in clauses)


def small():
    yield 0, []
    yield 0, [[]]
    yield 2, [[1, 1], [-1, 1], [-1, 2]]
    yield 1, [[1], [-1]]
    rng = random.Random(422030)
    for _ in range(35):
        n = rng.randrange(2, 9)
        yield n, [[rng.choice((-1, 1)) * i for i in
                   rng.sample(range(1, n+1), min(n, rng.choice((2, 3, 3))))]
                  for _ in range(rng.randrange(n, 6*n))]
    raw = (HERE / "fixtures/pigeon4.cnf").read_text().splitlines()
    yield 12, [list(map(int, c.split())) for c in " ".join(raw[2:]).split(" 0")[:-1]]


def verify(answer, n, clauses, truth):
    answer, stats = answer.split(" | ")
    conflicts, decisions, skipped, restarts, deleted = map(int, stats.split())
    if n == 12:
        assert conflicts > 1 and decisions > 0
        assert restarts > 0 and deleted > 0, stats
    fields = answer.split()
    if truth:
        assert fields[0] == "SAT", (answer, clauses)
        model = list(map(int, fields[1:]))
        assert list(map(abs, model)) == list(range(1, n+1))
        assert satisfies(clauses, set(model)), (model, clauses)
    else:
        assert fields == ["UNSAT"], (answer, clauses)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True)
    args = parser.parse_args()
    problems = list(small())
    expected = [brute(*p) for p in problems]
    cases = [cnf(*p) for p in problems]
    cases[-1] = (HERE / "fixtures/pigeon4.cnf").read_text()
    bad = ["", "p cnf 2 1\n3 0", "p cnf 1 1\n1", "p cnf 0 0\n0", "p cnf 1 1\nx 0"]
    answers, elapsed = run(args.engine, cases + bad)
    for p, truth, answer in zip(problems, expected, answers):
        verify(answer, *p, truth)
    assert answers[len(cases):] == ["ERROR"] * len(bad)
    print(f"PASS {args.engine} through {args.through} 40 CNF {sum(expected)} SAT "
          f"5 invalid {elapsed:.3f}s")


if __name__ == "__main__":
    main()
