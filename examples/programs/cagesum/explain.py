"""Forced steps, terminal reasons and damaged preconditions."""
from collections import Counter
from hashlib import sha256

from cases import OPEN, SOLVED
from catalog import cases, encode
from check import check as classifier_catalog
from routes import batches, changed_answer, compare, measure, require, run

HIDDEN = OPEN.replace("." * 16, ".....1....1.....")
ONE = OPEN.replace("." * 16, SOLVED[:-1] + ".")
SINGLES = "4 1 ................ " + " ".join(f"{d}:{i}" for i, d in enumerate(SOLVED))
IMPOSSIBLE = OPEN.replace("10:0,1,2,3", "7:0,1 7:2,3")
EXTRA = [HIDDEN, ONE, SINGLES, IMPOSSIBLE]


def controls():
    return [
        ("T\t" + OPEN, "B/0/15"),
        ("T\t" + ONE, f"N/81/15/1/1/1/1/1 W/{SOLVED}"),
        ("T\t" + IMPOSSIBLE, "X/81/0/1"),
        ("T\t" + OPEN.replace("..", "11", 1), "G/81/1/1/14/9/14/14"),
        ("T\t" + OPEN.replace("10:0,1,2,3", "1:0,1 7:2,3"), "Z/81/0/0/15/1/0/0"),
        ("T\tbad", "error"),
    ]


def changed(trace, index):
    # Use a well-formed in-range replacement in a real placement.
    steps = trace.split()
    fields = steps[1].split("/")
    require(len(fields) == 8 and fields[0] == "C", fields)
    fields[index] = str(int(fields[index]) + 1)
    steps[1] = "/".join(fields)
    return " ".join(steps)


def check(commands):
    complete = []
    classifier_catalog(commands, complete)
    require(complete == [279, 30], "classifier replay")
    records, valid = cases()["ordinary"]
    puzzles = EXTRA + records
    data = encode("T\t" + p for p in puzzles)
    outputs = batches(commands, data)
    for name in ("native", "interpreter"):
        compare("trace " + name, outputs["rust"], outputs[name])
    traces = outputs["native"].decode("ascii").splitlines()
    require(len(traces) == len(puzzles) == 283, "trace population")
    valid += len(EXTRA)
    require(traces[valid:] == ["error"] * 22, "trace syntax errors")
    require(traces[0] == "H/81/3/1/15/10/15/15/0 H/3/12/1/15/10/15/15/3 B/0/14", traces[0])
    require(traces[1] == controls()[1][1] and traces[3] == controls()[2][1], traces[:4])
    require(traces[2].startswith("C/81/0/1/15/1/1/1 C/0/1/2/14/2/2/2 "), traces[2])
    reasons = Counter(item[0] for row in traces[:valid] for item in row.split())
    require(set(reasons) == set("NCHGZXBW"), reasons)
    witnesses = []
    claims = []
    for puzzle, trace in zip(puzzles[:valid], traces):
        end = trace.split()[-1]
        if end.startswith("W/"):
            witnesses.append(puzzle + "\t" + end[2:])
        claims.append(puzzle + "\t" + trace)
    for index in (7, 5, 1):  # candidate bits, target and predecessor
        mutant = changed(traces[2], index)
        claims.append(SINGLES + "\t" + mutant)
        changed_answer(encode([traces[2]]), encode([mutant]))
    reports = encode(claims)
    results = run(commands["rust"] + ["trace"], reports)[0]
    compare("Rust trace replay", b"true\n" * valid + b"false\n" * 3, results)
    ok = run(commands["rust"] + ["verify"], encode(witnesses))[0]
    compare("Rust trace witnesses", b"true\n" * len(witnesses), ok)
    sample = encode("T\t" + p for p in puzzles[:5])
    expected = encode(traces[:5])
    measure(commands, sample, dict.fromkeys(commands, expected))
    print("Rust trace input", sha256(reports).hexdigest(), "reasons", dict(reasons),
          "grids", len(witnesses))
    print("propagation complete expected=592 completed=592 classifier=309 traces=283 replay=261 edits=3")
