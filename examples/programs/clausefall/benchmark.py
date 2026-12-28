"""Time each case through the ordinary compiler run entry, with validation."""
import argparse
import check
import speed


def fixtures(seed):
    n, php = speed.pigeons(7)
    yield "pigeon8", check.cnf(n, php), (n, php, False)
    n, clauses = speed.random3(seed)
    yield f"random150-{seed}", check.cnf(n, clauses), (n, clauses, None)
    grid = (check.HERE / "fixtures/sudoku.txt").read_text().splitlines()[-1]
    yield "sudoku", "sudoku " + grid, grid


def validate(record, result):
    if isinstance(record, str):
        check.sudoku(record, result)
    else:
        n, clauses, expected = record
        if expected is None:
            # Either verdict has to carry independently checked evidence.
            expected = result.startswith("SAT ")
        check.verify(result, n, clauses, expected)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("engine", choices=("native", "interpreter"))
    p.add_argument("--seed", type=int, default=422105)
    args = p.parse_args()
    for name, text, record in fixtures(args.seed):
        results, elapsed = check.run(args.engine, [text])
        validate(record, results[0])
        info = results[0].split("|")
        print(f"PASS {name} {args.engine} {elapsed:.3f}s "
              f"{info[0].split()[0]} counts {info[1].strip()}", flush=True)


if __name__ == "__main__":
    main()
