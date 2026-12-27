"""Exercise the real entry against full draw sequences and two scratch edits."""

import argparse
import itertools
import os
from pathlib import Path
import subprocess
import tempfile
from dataclasses import dataclass

HERE = Path("examples/programs/offercheck")
COMPILER = os.environ["VALVALIA_COMPILER"]


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def run(engine, data, width=1, source=HERE):
    cmd = [COMPILER, "run", str(source / "main.vva"), "--engine", engine,
           "--grant", "input", "--grant", "out", "--grant", f"threads={width}"]
    process = subprocess.run(cmd, input=data, capture_output=True, check=False)
    require(process.returncode == 0, (cmd, process.stderr, process.stdout))
    return process.stdout.decode()


@dataclass
class Counts:
    denominator: int
    failures: int
    by_worker: dict

    def totals(self):
        return [sum(row) for row in self.by_worker.values()]

    def mass(self):
        return sum(self.totals()) + self.failures

    def lines(self, side):
        yield f"table {side} {self.denominator} {self.failures}"
        for worker, row in self.by_worker.items():
            yield " ".join(map(str, ["worker", worker, sum(row), *row]))


def subsets(labels):
    for size in range(1, len(labels) + 1):
        yield from itertools.combinations(labels, size)


def oracle(line):
    header, workers, labels, left, right, *states = [
        section.split() for section in line.split("|")
    ]
    draws, selected, _, start = header
    budget = int(draws)

    # Enumerate every full sequence, including rows after a first acceptance.
    # In fixed mode the machine, including its start state, is irrelevant.
    def count(rows, accepted=None):
        hits = {name: [0] * budget for name in workers}
        failures = 0
        for sequence in itertools.product(rows, repeat=budget):
            state = int(start)
            for i, row in enumerate(sequence):
                if row == "-":
                    if accepted is None:
                        state = int(states[state][0])
                    continue
                label, worker = row.split(":")
                if accepted is None:
                    action = states[state][1 + labels.index(label)]
                    if action.startswith("D"):
                        state = int(action[1:])
                        continue
                elif label not in accepted:
                    continue
                hits[worker][i] += 1
                break
            else:
                failures += 1
        result = Counts(len(rows) ** budget, failures, hits)
        require(result.mass() == result.denominator, result)
        return result

    a, b = count(left), count(right)
    lines = [*a.lines("L"), *b.lines("R"), f"equal {str(a == b).lower()}"]
    candidates = []
    for choice in subsets(labels):
        counts = count(left if selected == "L" else right, choice)
        if len(set(counts.totals())) > 1:
            candidates.append((choice, counts))
    if candidates:
        choice, counts = candidates[0]
        lines.append(" ".join(["subset", selected, *choice]))
        lines.extend(counts.lines("S"))
    else:
        lines.append(f"none {selected}")
    return "\n".join([*lines, ".", ""])


def cases():
    for file in ("demo.txt", "adaptive.txt", "cases.txt"):
        yield from (HERE / file).read_text().splitlines()
    # Include decline-all as well as every nonempty subset, with nonlexical
    # declaration order and different frequencies on the two sides.
    labels = ["z", "b", "a", "c"]
    for chosen in [(), *subsets(labels)]:
        actions = " ".join("A0" if name in chosen else "D0" for name in labels)
        yield ("3 R 1 0 | X Y | z b a c | z:X b:Y a:Y c:X - | "
               f"z:Y b:X a:Y c:X z:X | 0 {actions}")
    demo = (HERE / "demo.txt").read_text().strip()
    yield demo.replace("2 R", "2 L")
    yield demo.replace("fast:", "temp:").replace("slow:", "fast:").replace("temp:", "slow:")


def compare_reports(actual, expected):
    # Exact records pin worker order, each attempt, totals, failures, the
    # denominator and the chosen subset. Check printed mass independently.
    parts = actual.split("\n.\n")
    require(parts[-1] == "" and len(parts) == len(expected) + 1, actual)
    for i, (body, want) in enumerate(zip(parts, expected)):
        record = body + "\n.\n"
        require(record == want, (i, record, want))
        for block in body.split("table ")[1:]:
            header, *lines = block.splitlines()
            _, denominator, failures = header.split()
            successes = 0
            for line in lines:
                if line.startswith("worker "):
                    _, _, total, *turns = line.split()
                    require(int(total) == sum(map(int, turns)), line)
                    successes += int(total)
            require(successes + int(failures) == int(denominator), block)


def change(path, old, new):
    source = path.read_text()
    require(source.count(old) == 1, old)
    path.write_text(source.replace(old, new))


def scratch(engine, demo, baseline):
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target") as folder:
        root = Path(folder)
        for path in HERE.glob("*.vva"):
            (root / path.name).write_bytes(path.read_bytes())

        counter = root / "count.vva"
        change(counter, "prefixes.checked_mul(suffix)", "prefixes.checked_mul(1)")
        wrong = run(engine, demo, source=root)
        predicted = baseline.replace("13 8 5", "6 1 5").replace("26 16 10", "12 2 10")
        require(wrong == predicted and wrong != baseline, wrong)
        left = wrong.split("table R")[0].splitlines()
        totals = [int(line.split()[2]) for line in left[1:]]
        _, _, denominator, failures = left[0].split()
        mass = sum(totals) + int(failures)
        require(totals == [6, 6, 6] and mass == 43 and denominator == "64", wrong)
        print(f"{engine} wrong multiplier: {totals}, failures={failures}, mass={mass}/{denominator}")

        counter.write_bytes((HERE / counter.name).read_bytes())
        dispatch = root / "dispatch.vva"
        change(dispatch, "pending.decline(decision.next)", "Outcome::Retry(decision.next)")
        cmd = [COMPILER, "check", str(root / "main.vva")]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        diagnostic = proc.stderr + proc.stdout
        reason = "E_OBLIGATION cannot drop pending: live must-consume obligation"
        require(proc.returncode != 0 and reason in diagnostic and "dispatch.vva:" in diagnostic,
                diagnostic)
        print(diagnostic.splitlines()[0])


def maximum():
    # Independent closed form. Every sequence on L accepts on the first
    # draw, and every sequence on R fails. No product of 16**6 in Python.
    rows = " ".join(["x:A", "x:B", "x:C", "x:D"] * 4)
    misses = " ".join(["-"] * 16)
    line = f"6 R 1 0 | A B C D | x | {rows} | {misses} | 0 A0"
    hits = {w: [4 * 16**5, 0, 0, 0, 0, 0] for w in "ABCD"}
    left = Counts(16**6, 0, hits)
    right = Counts(16**6, 16**6, {w: [0] * 6 for w in "ABCD"})
    report = [*left.lines("L"), *right.lines("R"), "equal false", "none R", ".", ""]
    return line, "\n".join(report)


def check(engine):
    good = list(cases())
    bad = [s.split(" ", 1) for s in (HERE / "invalid.txt").read_text().splitlines()]
    require((len(good), len(bad)) == (28, 32), "fixture inventory changed")
    limit, maximum_report = maximum()
    expected = [oracle(s) for s in good] + [maximum_report]
    expected += [f"error {code}\n.\n" for code, _ in bad]
    demo = (HERE / "demo.txt").read_bytes()
    baseline = expected[0]
    require(baseline.startswith("table L 64 25\nworker A 13 8 5\nworker B 13 8 5\n"
                                "worker C 13 8 5\ntable R 64 25\nworker A 26 16 10\n"
                                "worker B 13 8 5\nworker C 0 0 0\n"), baseline)
    require("subset R fast\n" in baseline, baseline)
    batch = "\n".join(good + [limit] + [line for _, line in bad]) + "\n"
    total = len(expected) + 3
    completed = 0
    try:
        compare_reports(run(engine, batch.encode()), expected)
        completed += len(expected)
        compare_reports(run(engine, demo, width=2), [baseline])
        completed += 1
        scratch(engine, demo, baseline)
        completed += 2
    except Exception as exc:
        print(f"{engine} expected={total} completed={completed} passed={completed} failed: {exc}")
        raise
    print(f"{engine} expected={total} completed={completed} passed={completed} complete "
          f"({len(good)} products, maximum, {len(bad)} invalid, width 2, two scratch controls)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    check(parser.parse_args().engine)
