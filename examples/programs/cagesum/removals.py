"""Reconstruct each removal from the source and the previous accepted prefix."""
from collections import Counter
from functools import cache
from hashlib import sha256
from itertools import permutations

from branches import inspect
from catalog import encode
from generation import source, unpack
from routes import batches, changed_answer, compare, measure, require, run


def command(n, seed, cap):
    return f"J\t{n}\t{seed}\t{cap}"


def population():
    return [(n, first + k, (8, 1, 3)[k % 3])
            for n, first, count in ((4, 97001, 32), (9, 97101, 12)) for k in range(count)]


@cache
def small_grids():
    # Build pairs of rows satisfying both boxes, then join any two
    # such bands that complete all four columns.
    rows = ["".join(p) for p in permutations("1234")]
    bands = [a + b for a in rows for b in rows if len(set(a[:2] + b[:2])) == 4]
    grids = [a + b for a in bands for b in bands
             if all(len(set((a + b)[i::4])) == 4 for i in range(4))]
    require(len(grids) == len(set(grids)) == 288, "complete 4x4 grid population")
    return tuple(grids)


def compatible(cages):
    def fits(grid, cage):
        total, cells = cage.split(":")
        values = [int(grid[int(i)]) for i in cells.split(",")]
        return len(values) == len(set(values)) and sum(values) == int(total)

    return [grid for grid in small_grids() if all(fits(grid, c) for c in cages.split())]


def small_trial(answers, trial, tag, solution):
    matches = [g for g in answers if all(a == "." or a == b for a, b in zip(trial, g))]
    require(solution in matches, "trial excludes original solution")
    kind = "unique" if len(matches) == 1 else "multiple"
    if tag != "E":
        require(tag == ("A" if kind == "unique" else "R"), ("4x4 enumeration", kind, tag))
    return kind


def reconstruct(key, text):
    version, initial, final, *entries = text.split("~")
    require(version == "J1" and len(text) <= 2000000 and initial == source(*key), "seed binding")
    n, _, limit, solution, cages, order = unpack(initial)
    require(len(entries) == len(order) == n*n, "journal length")
    grid = list(solution)
    answers = compatible(cages) if n == 4 else None
    exhausted = Counter()
    counts = Counter()
    witnesses = []
    last = None

    def puzzle():
        return f"{n} {limit} {''.join(grid)} {cages}"

    for i, entry in zip(order, entries):
        cell, tag, proof = entry.split("/", 2)
        require(cell == str(i) and grid[i] == solution[i], "order or double delete")
        grid[i] = "."
        trial = puzzle()
        claim, _, stats, _, grids = inspect(trial, proof)
        require((tag, claim) in (("A", "unique"), ("R", "multiple"), ("E", "incomplete")),
                ("wrong decision", i, tag, claim))
        if answers is not None:
            kind = small_trial(answers, grid, tag, solution)
            if tag == "E":
                exhausted[kind] += 1
        if tag == "A":
            require(grids == [solution] and stats["open"] == 0, "unproved deletion")
            last = proof
        else:
            grid[i] = solution[i]
        counts[tag] += 1
        witnesses.extend(trial + "\t" + grid_text for grid_text in grids)
    require(final == puzzle() and grid.count(".") == counts["A"], "retained cells")
    if key == (4, 97001, 0):
        require(exhausted == {"unique": 16}, "zero credits cannot certify any single hole")
    if key == (4, 97001, 1):
        require(exhausted == {"multiple": 2}, "unproved refusals must stay exhausted")
    return counts, final, last, witnesses


def controls():
    key = (4, 97001, 0)
    initial = source(*key)
    _, _, _, grid, cages, order = unpack(initial)
    entries = ["J1", initial, initial.split("|")[2]]
    for cell in order:
        trial = grid[:cell] + "." + grid[cell+1:]
        entries.append(f"{cell}/E/R1|4 0 {trial} {cages}|incomplete|O")
    return [(command(*key), "~".join(entries)), (command(4, 97001, 9), "error")]


def counterfeits(text, exhausted):
    fields = text.split("~")
    require("/A/" in text and "/R/" in text and "/E/" in exhausted, "decision coverage")
    a, b = fields[3:5]
    changed = fields.copy()
    changed[2] = fields[1].split("|")[2]
    return [
        "~".join(fields[:-1]), text + "~" + a, "~".join(changed),
        "~".join([*fields[:3], b, a, *fields[5:]]),
        text.replace("/A/", "/E/", 1), text.replace("/R/", "/A/", 1),
        text.replace("W/", "W/0", 1), exhausted.replace("/E/", "/A/", 1),
    ]


def check(commands):
    keys = population()
    require(len(keys) == 44 and len(set(keys)) == 44, "journal seeds")
    print("removal seeds 4x4 97001..97032 9x9 97101..97112 cyclic limits 8,1,3")
    extra = [(4, 97001, 1), (4, 97001, 0)]
    requests = [command(*key) for key in keys + extra]
    invalid = [command(4, 1, 9), command(7, 0, 8), "J\t4\t0", "J\t9\t-1\t2", "J\t4\t0\t2 "]
    outputs = batches(commands, encode(requests + invalid), rows=1, timeout=900)
    for name in ("native", "interpreter"):
        compare("journal " + name, outputs["rust"], outputs[name])
    lines = outputs["native"].decode("ascii").splitlines()
    require(len(lines) == 51 and lines[46:] == ["error"] * 5, "journal framing")
    require(lines[45] == controls()[0][1], "zero credit")
    all_trials, witnesses, final_proofs, reports = Counter(), [], [], []
    for k, (key, row) in enumerate(zip(keys + extra, lines)):
        counts, final, last, grids = reconstruct(key, row)
        print("journal", *key, "accepted", counts["A"], "refused", counts["R"],
              "exhausted", counts["E"], "bytes", len(row), "sha256", sha256(row.encode("ascii")).hexdigest())
        if k < len(keys):
            all_trials.update(counts)
            require(last is not None, ("missing final proof", key))
            final_proofs.append(("P\t" + final, last))
        witnesses.extend(grids)
        reports.append(requests[k][2:] + "\t" + row)
    require(sum(all_trials.values()) == 1484 and set(all_trials) == set("ARE"), all_trials)
    checked = run(commands["rust"] + ["verify"], encode(witnesses))[0]
    compare("journal witness validity", b"true\n" * len(witnesses), checked)
    bad = counterfeits(lines[0], lines[44])
    wrong = [requests[0][2:] + "\t" + row for row in bad[:-1]]
    wrong += [requests[44][2:] + "\t" + bad[-1], requests[1][2:] + "\t" + lines[0]]
    audit = run(commands["rust"] + ["journal"], encode(reports + wrong), timeout=900)[0]
    compare("independent cage covers", b"true\n" * 46 + b"false\n" * len(wrong), audit)
    queries, answers = zip(*final_proofs)
    finals = batches(commands, encode(queries), rows=4)
    for name, output in finals.items():
        compare("last acceptance " + name, encode(answers), output)
    changed_answer(encode([lines[0]]), encode([bad[4]]))
    measure(commands, encode([requests[0]]), dict.fromkeys(commands, encode([lines[0]])))
    print("4x4 enumeration", len(small_grids()), "grids, 512 main trials and 32 cap controls")
    print("decisions", dict(all_trials), "witnesses", len(witnesses), "refused edits", len(wrong),
          "journal sha256", sha256(outputs["native"]).hexdigest())
    print("removals complete expected=95 completed=95 seeds=44 trials=1484 edges=7 finals=44")
