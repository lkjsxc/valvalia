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


def rup(clauses, trace, unsat, n):
    base = [set(c) for c in clauses]
    proof, step = [], set()
    for lit in map(int, trace.split()):
        assert abs(lit) <= n
        if lit:
            step.add(lit)
        else:
            proof.append(step)
            step = set()
    assert not step and (bool(proof) and not proof[-1]) == unsat
    for i, clause in enumerate(proof):
        assert clause or i == len(proof) - 1
        false = set(clause)
        while True:
            for old in base:
                remaining = old - false
                if not remaining:
                    break
                if len(remaining) == 1:
                    neg = -next(iter(remaining))
                    if neg not in false:
                        false.add(neg)
                        break
            else:
                raise AssertionError(("not RUP", i, clause))
            if not remaining:
                break
        base.append(clause)


def verify(answer, n, clauses, truth):
    assert answer != "INVALID PROOF", "valvalia rejected proof"
    answer, stats, trace = answer.split("|")
    rup(clauses, trace, not truth, n)
    conflicts, decisions, skipped, restarts, deleted = map(int, stats.split())
    if n == 12 and len(clauses) == 22 and not truth:
        assert conflicts > 1 and decisions > 0
        assert restarts > 0, stats
    fields = answer.split()
    if truth:
        assert fields[0] == "SAT", (answer, clauses)
        model = list(map(int, fields[1:]))
        assert list(map(abs, model)) == list(range(1, n+1))
        assert satisfies(clauses, set(model)), (model, clauses)
    else:
        assert fields == ["UNSAT"], (answer, clauses)


def sudoku(grid, answer):
    n = int(len(grid)**0.5)
    k = int(n**0.5)
    groups = [range(i*n, (i+1)*n) for i in range(n)]
    groups.extend(range(i, n*n, n) for i in range(n))
    groups.extend([offset + r*n + c for r in range(k) for c in range(k)]
                  for offset in (i*k*n + j*k for i in range(k) for j in range(k)))
    digits = set("123456789"[:n])
    answer, solved = answer.split(" = ")
    solved, trace = solved.split("|", 1)
    solved = solved.strip()
    assert len(solved) == len(grid)
    assert all(a in (b, ".") for a, b in zip(grid, solved))
    assert all({solved[i] for i in group} == digits for group in groups)
    candidates = {}
    clauses = []
    for i, given in enumerate(grid):
        if given != ".":
            continue
        options = digits - {grid[j] for group in groups if i in group for j in group}
        row = []
        for digit in sorted(options):
            var = candidates[i, digit] = len(candidates) + 1
            row.append(var)
        clauses.append(row)
        clauses.extend([-a, -b] for a, b in itertools.combinations(row, 2))
    for group in groups:
        for digit in digits:
            row = [candidates[i, digit] for i in group if (i, digit) in candidates]
            clauses.extend([-a, -b] for a, b in itertools.combinations(row, 2))
    model = set(map(int, answer.split()[1:]))
    assert all((v in model) == (solved[i] == d) for (i, d), v in candidates.items())
    verify(answer + "|" + trace, len(candidates), clauses, True)


def graph(text, answer):
    n, k, *pairs = map(int, text.split()[1:])
    edges = list(zip(pairs[::2], pairs[1::2]))
    truth = any(all(p[a] != p[b] for a, b in edges)
                for p in itertools.product(range(k), repeat=n))
    clauses = []
    for v in range(n):
        row = list(range(v*k+1, (v+1)*k+1))
        clauses.append(row)
        clauses.extend([-a, -b] for a, b in itertools.combinations(row, 2))
    for a, b in edges:
        clauses.extend([-(a*k+c+1), -(b*k+c+1)] for c in range(k))
    if truth:
        model, rest = answer.split(" = ")
        palette, proof = rest.split("|", 1)
        colours = list(map(int, palette.strip()))
        assert len(colours) == n and max(colours) < k
        assert all(colours[a] != colours[b] for a, b in edges)
        literals = set(map(int, model.split()[1:]))
        assert all(v*k+c+1 in literals for v, c in enumerate(colours))
        answer = model + "|" + proof
    verify(answer, n*k, clauses, truth)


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
    if args.through >= 7:
        for options in ("fixed", "negative", "fixed negative"):
            cases.append(f"@{options}\n" + cases[39])
            problems.append(problems[39])
            expected.append(False)
    grids = (HERE / "fixtures/sudoku.txt").read_text().splitlines() if args.through >= 8 else []
    puzzles = ["sudoku " + grid for grid in grids]
    graphs = (HERE / "fixtures/graphs.txt").read_text().splitlines() if args.through >= 9 else []
    answers, elapsed = run(args.engine, cases + puzzles + graphs + bad)
    for p, truth, answer in zip(problems, expected, answers):
        verify(answer, *p, truth)
    assert int(answers[39].split("|")[1].split()[-1]) > 0
    for i, grid in enumerate(grids):
        sudoku(grid, answers[len(cases) + i])
    for i, text in enumerate(graphs):
        graph(text, answers[len(cases) + len(puzzles) + i])
    assert answers[-len(bad):] == ["ERROR"] * len(bad)
    print(f"PASS {args.engine} through {args.through} 40 CNF {sum(expected)} SAT "
          f"5 invalid {len(grids)} sudoku {len(graphs)} graphs {elapsed:.3f}s")


if __name__ == "__main__":
    main()
