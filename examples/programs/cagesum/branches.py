"""Preorder coverage, cap boundaries and counterfeits for the bounded search."""
from collections import Counter
from hashlib import sha256

from cases import DEMO, OPEN, SOLVED, fixed, malformed, small
from catalog import encode
from explain import EXTRA
from routes import batches, changed_answer, compare, measure, require, run

# Original 4x4 fixture from seed 94906. Both examples have a genuine split
# at the root. Replacing every digit d by 5-d reverses the successful child.
HARD = "4 512 ................ 5:13,1 3:8,6 6:5,14 5:0,10 4:15,2 8:3,4,9 9:7,12,11"
DUAL = "4 512 ................ 5:13,1 7:8,6 4:5,14 5:0,10 6:15,2 7:3,4,9 6:7,12,11"


def cap(case, limit):
    n, _, fields = case.split(" ", 2)
    return f"{n} {limit} {fields}"


def puzzles():
    cases = [HARD, DUAL] + fixed() + list(small()) + [DEMO] + EXTRA
    cases = list(dict.fromkeys(cases))  # two edge cases already occur in small()
    cases += [cap(OPEN, i) for i in range(13)]
    cases += [cap(DUAL, i) for i in range(7)]
    require(len(cases) == 257 and len(set(cases)) == 257, "proof inputs")
    return cases


def controls():
    first = "B/0/15 D/1 O D/2 O D/3 O D/4 O"
    triples = [(cap(OPEN, 0), "incomplete", "O"), (cap(OPEN, 1), "incomplete", first),
               (fixed()[1], "unique", "W/" + SOLVED), (fixed()[2], "none", "G/81/1/1/14/9/14/14")]
    records = [("P\t" + p, f"R1|{p}|{claim}|{text}") for p, claim, text in triples]
    return records + [("P\tbad", "error")]


def split(case, record):
    version, bound, claim, text = record.split("|")
    require(version == "R1" and bound == case, "puzzle binding")
    return claim, text.split(" ")


def inspect(case, record):
    # Structural accounting only. Rust checks each forced step, recomputes each
    # candidate set and checks every required child against the parent grid.
    claim, words = split(case, record)
    metrics = Counter()
    spans, grids = [], []
    pos = 0

    def take():
        nonlocal pos
        token = words[pos]
        pos += 1
        return token

    def walk(depth):
        word = take()
        if word == "O":
            metrics["open"] += 1
            return
        metrics["nodes"] += 1
        metrics["depth"] = max(depth, metrics["depth"])
        while word[0] in "NCH":
            metrics[word[0]] += 1
            word = take()
        if word.startswith("W/"):
            grids.append(word[2:])
        elif word.startswith("B/"):
            bits = int(word.split("/")[2])
            require(0 < bits < 512 and bits.bit_count() >= 2, word)
            metrics["fanout"] = max(bits.bit_count(), metrics["fanout"])
            for d in range(1, 10):
                if bits >> (d - 1) & 1:
                    start = pos
                    require(take() == f"D/{d}", ("branch order", pos))
                    walk(depth + 1)
                    spans.append((start, pos))
        else:
            require(word[0] in "GZX", word)
            metrics["failed"] += 1

    walk(0)
    require(pos == len(words), "unconsumed tokens")
    require(len(grids) == len(set(grids)) <= 2, "witness distinctness")
    require(metrics["nodes"] <= min(512, int(case.split()[1])), "credit")
    expected = ("multiple" if len(grids) == 2 else "incomplete" if metrics["open"]
                else "unique" if grids else "none")
    require(claim == expected, (expected, claim))
    return claim, words, metrics, spans, grids


def counterfeits(records):
    original = records[HARD]
    claim, words, _, spans, grids = inspect(HARD, original)
    require(claim == "unique" and grids == [SOLVED] and words[0] == "B/2/5", "unique branch")
    stem = original.rsplit("|", 1)[0] + "|"
    start, stop = next((a, b) for a, b in spans if "W/" + SOLVED not in words[a:b])
    missing = stem + " ".join(words[:start] + words[stop:])
    require("W/" + SOLVED in missing, "missing child kept the witness")
    changed = words.copy()
    k = next(j for j, w in enumerate(words) if w[0] in "ZX")
    fields = words[k].split("/")
    fields[-1] = str(int(fields[-1]) % 4 + 1)
    changed[k] = "/".join(fields)
    bad = stem + " ".join(changed)
    partial = next((case, proof) for case, proof in records.items()
                   if "|incomplete|" in proof and "W/" in proof)
    p, unfinished = partial
    early = cap(OPEN, 0)
    return [
        (HARD, missing), (HARD, bad), (HARD, original[:-1]),
        (p, unfinished.replace("|incomplete|", "|unique|")),
        (early, records[early].replace("|incomplete|", "|none|")),
        (HARD, records[DUAL]),
    ]


def check(commands):
    valid = puzzles()
    inputs = valid + malformed()
    outputs = batches(commands, encode("P\t" + p for p in inputs))
    for name in ("interpreter", "native"):
        compare("preorder " + name, outputs["rust"], outputs[name])
    lines = outputs["native"].decode("ascii").splitlines()
    require(len(lines) == len(inputs) == 279 and lines[len(valid):] == ["error"] * 22,
            "proof framing or malformed record")
    records = dict(zip(valid, lines))
    oracle = run(commands["rust"], encode(valid))[0].decode("ascii").splitlines()
    require(len(oracle) == len(valid), "unbounded Rust count")
    kinds = Counter()
    expected, reports, answers = [], [], []
    totals = Counter()
    for (case, proof), result in zip(records.items(), oracle):
        claim, _, stats, spans, grids = inspect(case, proof)
        kinds[claim] += 1
        totals.update(stats)
        totals["children"] += len(spans)
        require(claim == "incomplete" or result.split()[0] == claim, (case, result, claim))
        if claim == "unique":
            require(result == "unique " + grids[0], "alternative unique grid")
        answers.extend(case + "\t" + grid for grid in grids + result.split()[1:])
        reports.append(case + "\t" + proof)
        expected.append(claim)
    require(set(kinds) == {"unique", "multiple", "none", "incomplete"}, kinds)
    mutants = counterfeits(records)
    for case, text in mutants:
        reports.append(case + "\t" + text)
        expected.append("invalid")
    changed_answer(encode([records[HARD]]), encode([mutants[0][1]]))
    stream = encode(reports)
    replay = run(commands["rust"] + ["proof"], stream)[0]
    compare("independent preorder replay", encode(expected), replay)
    checks = run(commands["rust"] + ["verify"], encode(answers))[0]
    compare("independent witness validation", b"true\n" * len(answers), checks)
    sample = [HARD, DUAL, OPEN, cap(OPEN, 0), cap(OPEN, 1)]
    measure(commands, encode("P\t" + p for p in sample),
            dict.fromkeys(commands, encode(records[p] for p in sample)))
    print("proof seed 94906", "classes", dict(kinds), "nodes", totals["nodes"],
          "children", totals["children"], "witness checks", len(answers),
          "replay sha256", sha256(stream).hexdigest())
    print("proof complete expected=279 completed=279 valid=257 malformed=22 counterfeits=6")
