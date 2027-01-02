"""Manual audits, independent counts and one-clue minimality evidence."""
from collections import Counter
from hashlib import sha256

from branches import DUAL, HARD, cap, inspect
from cases import DEMO, OPEN, fixed
from catalog import encode
from explain import HIDDEN, IMPOSSIBLE
from removals import compatible
from routes import batches, changed_answer, compare, measure, require, run

MINIMAL = "4 8 .1............3. 6:0,1,5 3:2,6 7:3,7 6:4,8 7:9,13 10:10,14,15,11 1:12"
EXTRA = MINIMAL.replace(".1.", "31.", 1)
ORIGINAL = "3124421323411432"
ALTERNATIVES = {1: "3214412323411432", 14: "3124421324311342"}


def command(credits, puzzle):
    return f"M\t{credits}\t{puzzle}"


def audit(credits, puzzle, report):
    return f"A\t{credits}\t{puzzle}\t{report}"


def controls():
    puzzle = cap(OPEN, 0)
    text = f"M1~8~0/0/0/0/0/0~unknown~R1|{puzzle}|incomplete|O"
    return [(command(8, puzzle), text), (audit(8, puzzle, text), "ok"),
            (audit(8, puzzle, text.replace("unknown", "minimal")), "error")]


def cases():
    return [(8, HARD), (8, DUAL), (8, MINIMAL), (1, MINIMAL), (0, MINIMAL), (8, EXTRA),
            (1, fixed()[1]), (8, HIDDEN), (8, IMPOSSIBLE), (8, cap(OPEN, 0)),
            (8, cap(OPEN, 1)), (8, cap(OPEN, 9)), (8, DEMO), (3, "0" + MINIMAL)]


def enumerate_claim(answers, clues, claim, witnesses):
    possible = {s for s in answers if all(a == "." or a == b for a, b in zip(clues, s, strict=True))}
    require(set(witnesses) <= possible, "witness absent from the complete 4x4 population")
    if claim != "incomplete":
        actual = "none" if not possible else "unique" if len(possible) == 1 else "multiple"
        require(actual == claim, ("enumerated class", actual, claim))


def inspect_report(credits, puzzle, text):
    version, bound, score, label, root, *tests = text.split("~")
    require(version == "M1" and bound == str(credits) and len(text) <= 4000000, "score framing")
    claim, _, counts, _, solutions = inspect(puzzle, root)
    width, _, grid, cages = puzzle.split(" ", 3)
    answers = compatible(cages) if int(width) == 4 else None
    if answers is not None:
        enumerate_claim(answers, grid, claim, solutions)
    cells = [i for i, d in enumerate(grid) if d != "."] if claim == "unique" else []
    require(len(tests) == len(cells), "all single deletions must be tested")
    evidence = [puzzle + "\t" + g for g in solutions]
    tags, pairs = Counter(), {}
    for i, trial in zip(cells, tests):
        index, tag, proof = trial.split("/", 2)
        require(index == str(i), "trial order")
        erased = grid[:i] + "." + grid[i+1:]
        case = f"{int(width)} {credits} {erased} {cages}"
        result, _, _, _, grids = inspect(case, proof)
        require((result, tag) in (("unique", "R"), ("multiple", "N"), ("incomplete", "U")),
                "minimality evidence")
        if answers is not None:
            enumerate_claim(answers, erased, result, grids)
        if tag == "R":
            require(grids == solutions, "redundant witness")
        if tag == "N":
            require(len(set(grids)) == 2 and any(g[i] != grid[i] for g in grids), "necessary pairs")
            pairs[i] = set(grids)
        tags[tag] += 1
        evidence.extend(case + "\t" + g for g in grids)
    expected = ("unknown" if claim == "incomplete" else "inapplicable" if claim != "unique"
                else "redundant" if tags["R"] else "unknown" if tags["U"] else "minimal")
    require(expected == label, (expected, label))
    numbers = [counts[k] for k in ("N", "C", "H", "depth", "fanout")] + [tags["N"]]
    require(score == "/".join(map(str, numbers)), (score, numbers))
    if puzzle in (HARD, MINIMAL):
        print("hand audit", 94906 if puzzle == HARD else 97001, "credits", credits,
              "score", score, "label", label, "trials", dict(tags),
              "alternatives", {i: sorted(grids) for i, grids in pairs.items()})
    if puzzle == HARD:
        require(numbers == [13, 7, 0, 1, 2, 0] and label == "minimal", "branch hand audit")
    if puzzle == MINIMAL:
        require(numbers[:5] == [10, 4, 0, 0, 0] and solutions == [ORIGINAL], "seed hand audit")
        if credits == 8:
            require(pairs == {i: {ORIGINAL, other} for i, other in ALTERNATIVES.items()},
                    "required clues")
        else:
            require(tags == {"U": 2} and label == "unknown", "unknown removals")
    if puzzle == EXTRA:
        require(tags["R"] >= 1 and label == "redundant", "superfluous given")
    if puzzle == HIDDEN:
        require(counts["H"] >= 2, "hidden singles")
    return evidence, tags


def altered(records):
    text = records[(8, MINIMAL)]
    fields = text.split("~")
    numbers = fields[2].split("/")
    changes = []
    for k in range(6):
        modified = numbers.copy()
        modified[k] = str(int(modified[k]) + 1)
        changes.append(text.replace(fields[2], "/".join(modified), 1))
    changes += [text.replace("minimal", "unknown"), "~".join(fields[:-1]), text + "~",
                text.replace("/N/", "/R/", 1), text.replace("W/", "W/1", 1),
                records[(8, HARD)], text.replace("M1~8", "M1~7")]
    return [audit(8, MINIMAL, bad) for bad in changes] + [
        audit(1, MINIMAL, records[(1, MINIMAL)].replace("unknown", "minimal"))
    ]


def check(commands):
    inputs = cases()
    invalid = ["M\t8", command(9, HARD), command(-1, MINIMAL), command(3, "bad"),
               command(8, MINIMAL + " ")]
    queries = [command(*key) for key in inputs] + invalid
    outputs = batches(commands, encode(queries), rows=2)
    for name in ("native", "interpreter"):
        compare("metrics " + name, outputs["rust"], outputs[name])
    lines = outputs["native"].decode("ascii").splitlines()
    require(len(lines) == 19 and lines[14:] == ["error"] * 5, "metric framing")
    records = dict(zip(inputs, lines))
    witnesses, counts = [], Counter()
    for key, text in records.items():
        grids, tags = inspect_report(*key, text)
        witnesses.extend(grids)
        counts.update(tags)
    checked = run(commands["rust"] + ["verify"], encode(witnesses))[0]
    compare("necessary witnesses", b"true\n" * len(witnesses), checked)
    good = [audit(*key, text) for key, text in records.items()]
    bad = altered(records)
    require(len(good) == len(bad) == 14 and len(set(bad)) == 14, "audit count")
    verdicts = batches(commands, encode(good + bad), rows=2)
    for name, output in verdicts.items():
        compare("metric changes " + name, b"ok\n" * 14 + b"error\n" * 14, output)
    changed_answer(encode([lines[2]]), encode([bad[0].rsplit("\t", 1)[1]]))
    sample = encode([queries[0], queries[2]])
    measure(commands, sample, dict.fromkeys(commands, encode([lines[0], lines[2]])))
    print("difficulty summaries", dict(counts), "witnesses", len(witnesses),
          "report sha256", sha256(outputs["native"]).hexdigest())
    print("difficulty complete expected=47 completed=47 records=14 syntax=5 audits=14 edits=14")
