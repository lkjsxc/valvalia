"""Independent answer, model and proof checks."""
import argparse
import itertools
import os
from pathlib import Path
import random
import subprocess
import time
import speed

HERE = Path(__file__).parent
COMPILER = os.environ["VALVALIA_COMPILER"]


def run(engine, cases, parallel=False):
    grants = ["--grant", "threads=4"] if parallel else []
    start = time.monotonic()
    proc = subprocess.run(
        [COMPILER, "run", HERE / "main.vva", "--engine", engine,
         "--grant", "input", "--grant", "out", *grants],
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
    proof, step = [], set()
    for lit in map(int, trace.split()):
        assert abs(lit) <= n
        if lit:
            step.add(lit)
        else:
            proof.append(step)
            step = set()
    assert not step and (bool(proof) and not proof[-1]) == unsat
    # Independent mutable watch lists. An assignment is local to one
    # attempted inference. Watches can persist across attempts.
    from collections import defaultdict
    watches = defaultdict(list)
    units = []
    empty = False

    def insert(clause):
        nonlocal empty
        row = sorted(set(clause))
        if not row:
            empty = True
        elif len(row) == 1:
            units.append(row[0])
        else:
            for x in row[:2]:
                watches[x].append(row)

    def conflict(assume):
        if empty:
            return True
        queue = units + [-x for x in assume]
        true = set()
        for lit in queue:
            if -lit in true:
                return True
            if lit in true:
                continue
            true.add(lit)
            source = watches[-lit]
            j = 0
            while j < len(source):
                row = source[j]
                if row[0] == -lit:
                    row[0], row[1] = row[1], row[0]
                assert row[1] == -lit
                if row[0] not in true:
                    for k in range(2, len(row)):
                        if -row[k] not in true:
                            row[1], row[k] = row[k], row[1]
                            watches[row[1]].append(row)
                            source[j] = source[-1]
                            source.pop()
                            break
                    else:
                        if -row[0] in true:
                            return True
                        queue.append(row[0])
                        j += 1
                    continue
                j += 1
        return False

    for clause in clauses:
        insert(clause)
    for i, clause in enumerate(proof):
        assert clause or i == len(proof) - 1
        assert conflict(clause), ("not RUP", i, clause)
        insert(clause)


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


def mistakes(engine):
    directory = HERE / "mistakes"
    for name, diagnostic in {
        "arena": "4:5: E_BORROW",
        "model": "4:5: E_BORROW",
        "policy": "3:5: E_BORROW",
        "thread": "7:41: E_BORROW",
        "watches": "5:18: E_BORROW",
    }.items():
        bad = directory / f"{name}.vva"
        proc = subprocess.run([COMPILER, "check", bad], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True)
        assert proc.returncode == 1 and f"{name}.vva:{diagnostic}" in proc.stdout, proc
        grants = ["--grant", "threads=2"] if name == "thread" else []
        subprocess.run([COMPILER, "run", directory / f"{name}_ok.vva",
                        "--engine", engine, *grants], check=True)
        print(f"PASS {name} rejected at {diagnostic} and twin ran on {engine}", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True)
    args = parser.parse_args()
    if args.through >= 12:
        mistakes(args.engine)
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
    large = []
    if args.through >= 11:
        large = [(*speed.pigeons(7), False), (*speed.incomplete(), True),
                 (*speed.random3(422105), True)]
    records = cases + puzzles + graphs + [cnf(n, c) for n, c, _ in large]

    def validate(answers, parallel):
        for p, truth, answer in zip(problems, expected, answers):
            verify(answer, *p, truth)
        if not parallel:
            assert int(answers[39].split("|")[1].split()[-1]) > 0
        for i, grid in enumerate(grids):
            sudoku(grid, answers[len(cases) + i])
        for i, text in enumerate(graphs):
            graph(text, answers[len(cases) + len(puzzles) + i])
        for i, (n, clauses, truth) in enumerate(large):
            verify(answers[len(records) - len(large) + i], n, clauses, truth)
        assert answers[-len(bad):] == ["ERROR"] * len(bad)

    batch = records + bad
    answers, elapsed = run(args.engine, batch)
    validate(answers, False)
    if args.through >= 13:
        def portfolio(text):
            if text.startswith("@"):
                return "@portfolio " + text[1:]
            return "@portfolio\n" + text

        raced, duration = run(args.engine, list(map(portfolio, batch)), parallel=True)
        validate(raced, True)
        assert [a.split()[0] for a in answers] == [a.split()[0] for a in raced]
        # Confirm that the portfolio does choose a different search on
        # this conflict-heavy input, even if scheduling is sequential.
        assert raced[39] != answers[39]
        print(f"PASS {args.engine} portfolio {len(raced)} records {duration:.3f}s", flush=True)
    print(f"PASS {args.engine} through {args.through} 40 CNF {sum(expected)} SAT "
          f"5 invalid {len(grids)} sudoku {len(graphs)} graphs {len(large)} large {elapsed:.3f}s")


if __name__ == "__main__":
    main()
