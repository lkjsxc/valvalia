"""Differential check of prebuilt programs. See README.md for build commands."""
from collections import Counter
from hashlib import sha256
import sys

from cases import DEMO, SEEDS, SOLVED, fixed
from catalog import ANSWER, CATALOG, cases, catalog, encode, input_bytes
from routes import batches, changed_answer, compare, measure, require, routes, run
from work import replay


def normalize(row, is_solver):
    fields = row.split(" ")
    kind = fields[0]
    answers = fields[2:] if is_solver else fields[1:]
    if kind == "exhausted":
        require(is_solver and len(answers) <= 1, row)
    else:
        require(len(answers) == {"error": 0, "none": 0, "unique": 1, "multiple": 2}[kind], row)
    require(len(answers) == len(set(answers)), row)
    return (kind if kind != "unique" else kind + " " + answers[0]), answers


def without_limit(record):
    width, _, body = record.split(" ", 2)
    return width, body


def check_batch(commands, records, expected, baseline=None):
    data = input_bytes("ordinary" if baseline is None else "budget", records)
    outputs = batches(commands, data)
    compare("engine parity", outputs["native"], outputs["interpreter"])
    compare("work and ordered witnesses", encode(expected), outputs["native"])
    if baseline is None:
        changed_answer(outputs["interpreter"], encode(["none 0", *expected[1:]]))

    reference = outputs["rust"].decode("ascii").splitlines()
    require(len(reference) == len(records), "Rust record count")
    compare("Rust framing", encode(reference), outputs["rust"])
    checks = []
    kinds = Counter()
    for i, (case, engine, rust) in enumerate(zip(records, expected, reference), 1):
        result, witnesses = normalize(engine, True)
        oracle, alternatives = normalize(rust, False)
        kinds[engine.split()[0]] += 1
        if baseline is not None:
            require(rust == baseline[without_limit(case)], (i, case, rust))
        if result == "exhausted":
            require(baseline is not None and
                    (not witnesses or oracle in ("multiple", "unique " + witnesses[0])),
                    (i, engine, rust))
        else:
            require(result == oracle, (i, case, engine, rust))
        for grid in witnesses + alternatives:
            checks.append(case + "\t" + grid)
    # Both engines were compared byte for byte, including both witnesses.
    checks.append(fixed()[0] + "\t" + "4" + SOLVED[1:])
    verified = run(commands["rust"] + ["verify"], encode(checks))[0]
    compare("independent grid checks", b"true\n" * (len(checks) - 1) + b"false\n", verified)
    print("completed", len(reference), dict(kinds), "valid grids", len(checks) - 1,
          "invalid grid rejected", flush=True)
    reports = [case + "\t" + answer for case, answer in zip(records, expected)]
    # Change one real given on the four-given example. Keep the answer fixed.
    bad_given = DEMO.replace("...5", "...6", 1)
    require(DEMO != bad_given, "given mutation")
    reports += [bad_given + "\tunique 166 " + ANSWER, DEMO + "\tnone 166"]
    result = run(commands["rust"] + ["result"], encode(reports))[0]
    compare("given and result", b"true\n" * len(records) + b"false\n" * 2, result)
    print("Rust checked all reports and refused changed given and result")
    return outputs


def check(commands, progress):
    inputs = cases()
    digest = sha256(catalog(inputs)).hexdigest()
    require(digest == CATALOG, digest)
    print("catalog", digest, "seeds", SEEDS)
    ordinary, count = inputs["ordinary"]
    limits, _ = inputs["budget"]
    require((len(ordinary), count, len(limits)) == (279, 257, 30), "case population")
    valid = ordinary[:count]
    expected = [replay(case) for case in valid] + ["error"] * (len(ordinary) - count)
    outputs = check_batch(commands, ordinary, expected)
    progress.append(len(ordinary))
    baseline = dict(zip(map(without_limit, valid), outputs["rust"].decode().splitlines()))
    require(expected[valid.index(DEMO)] == "unique 166 " + ANSWER, "worked example")
    limited = [replay(case) for case in limits]
    require(limited[-2:] == ["exhausted 165 " + ANSWER, "unique 166 " + ANSWER], "boundary")
    print("unique.txt", limited[-2:])
    check_batch(commands, limits, limited, baseline)
    progress.append(len(limits))
    changed = DEMO.replace("...5", "...6", 1)
    require(replay(changed) == "none 2", "changed given should eliminate the witness")
    controls = batches(commands, encode([changed]))
    for route, observed in controls.items():
        compare("changed given", b"none\n" if route == "rust" else b"none 2\n", observed)
    print("changed given rejected the prior solution on all routes")
    samples = {name: b"".join(output.splitlines(True)[:11]) for name, output in outputs.items()}
    measure(commands, encode(valid[:11]), samples, repeats=5)
    print("complete expected=309 completed=309 ordinary=279 budget=30 routes=3 reason=matched")


if __name__ == "__main__":
    completed = []
    try:
        check(routes(sys.argv[1]), completed)
    except Exception as error:
        print(f"failed expected=309 completed={sum(completed)} reason", str(error)[:320])
        raise
