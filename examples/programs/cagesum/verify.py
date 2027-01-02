"""Independent reader comparisons on submitted proof bytes."""
from collections import Counter
from hashlib import sha256

from branches import DUAL, HARD, cap, controls as proofs, counterfeits, inspect, puzzles
from cases import DEMO, OPEN, fixed
from catalog import encode
from explain import EXTRA
from routes import batches, changed_answer, compare, measure, require, run


def request(puzzle, proof, size=2000000, nodes=512, depth=81):
    return f"K\t{size}\t{nodes}\t{depth}\t{puzzle}\t{proof}"


def controls():
    tests = []
    for command, record in proofs()[:-1]:
        case = command[2:]
        claim = record.split("|")[2]
        tests.append((request(case, record), claim))
        tests.append((request(case, record[:-1]), "invalid"))
    return tests + [("K\tbad", "invalid")]


def selection():
    # Include cap boundaries, negative leaves, all propagation rules, an
    # exhaustive branching proof and a full 9x9 before sampling more cases.
    examples = [HARD, DUAL, OPEN, DEMO] + EXTRA + fixed()
    examples += [cap(OPEN, i) for i in range(13)]
    examples += [cap(DUAL, i) for i in range(7)]
    examples += puzzles()[::2] + puzzles()[1::2]
    selected = list(dict.fromkeys(examples))[:120]
    require(len(selected) == 120, "reader sample size")
    return selected


def damage(proof, index):
    # Change exactly one byte of an event. Preserve the complete header
    # and all other events, including the producer's claimed outcome.
    prefix, body = proof.rsplit("|", 1)
    positions = [i for i, c in enumerate(body) if c != " "]
    if index % 3 == 0 and any(c.isdigit() for c in body):
        positions = [i for i in positions if body[i].isdigit()]
    i = positions[(37 * index + 3) % len(positions)]
    c = body[i]
    replacement = str((int(c) + 1) % 10) if c.isdigit() else ":" if c == "/" else "?"
    changed = prefix + "|" + body[:i] + replacement + body[i+1:]
    require(len(changed) == len(proof) and sum(a != b for a, b in zip(proof, changed)) == 1,
            "nonlocal mutation")
    return changed


def guards(records):
    sample = records[HARD]
    digit = records[fixed()[1]]
    unopened = cap(OPEN, 0)
    credit = cap(OPEN, 1)
    size = len(sample)
    return [
        (request(HARD, sample, size, 3, 1), "unique"),
        (request(HARD, sample, size - 1), "limit"),
        (request(HARD, sample, nodes=2), "limit"),
        (request(HARD, sample, depth=0), "limit"),
        (request(fixed()[1], digit, len(digit), 1, 0), "unique"),
        (request(fixed()[1], digit, nodes=0), "limit"),
        (request(unopened, records[unopened], nodes=0, depth=0), "incomplete"),
        (request(credit, records[credit], nodes=1, depth=0), "limit"),
        (request(credit, records[credit], nodes=1, depth=1), "incomplete"),
        (request(HARD, records[DUAL]), "invalid"),
        (request(HARD, sample + " O"), "invalid"),
        (request(HARD, sample.replace("D/1 ", "D/3 ", 1)), "invalid"),
        (request(HARD, sample.replace("B/2/5", "B/2/1", 1)), "invalid"),
        (request(HARD, sample.replace("|unique|", "|none|")), "invalid"),
        (request(HARD, sample.replace("R1|", "R2|")), "invalid"),
        (request(HARD, sample.replace(" D/1 ", "  D/1 ", 1)), "invalid"),
        (request(HARD, sample + "\t"), "invalid"),
        ("K\t0\t0\t0\tbad\t", "invalid"),
        ("K\t12\t-1\t1\tbad\tX", "invalid"),
        ("K\t1234567890\t1\t1\tbad\tX", "invalid"),
    ] + [(request(case, bad), "invalid") for case, bad in counterfeits(records)]


def framing(records):
    # Distinguish a bad edge label from a refusal at the child. Check UTF-8
    # once before interpreting the body, even when zero nodes can be read.
    sample = records[HARD]
    depth = request(HARD, sample, depth=0).encode("ascii")
    nodes = request(HARD, sample, nodes=0).encode("ascii")
    rows = [depth, depth.replace(b"D/1 ", b"D/10 ", 1), nodes,
            nodes[:-1] + b"\xff", nodes[:-1] + b"\xc3\xa9"]
    return b"".join(row + b"\n" for row in rows), b"limit\ninvalid\nlimit\ninvalid\nlimit\n"


def check(commands):
    cases = selection()
    produced = batches(commands, encode("P\t" + case for case in cases))
    for name in ("interpreter", "native"):
        compare("record generation " + name, produced["rust"], produced[name])
    records = dict(zip(cases, produced["native"].decode("ascii").splitlines()))
    require(len(records) == 120, "reader record count")
    valid, edited, witnesses = [], [], []
    for k, (case, text) in enumerate(records.items()):
        claim, _, stats, _, grids = inspect(case, text)
        if case == OPEN:
            require(len(set(grids)) == 2 and stats["open"] == 9 and claim == "multiple", "open pair")
        valid.append((request(case, text), claim))
        edited.append((request(case, damage(text, k)), "invalid"))
        witnesses.extend(case + "\t" + grid for grid in grids)
    checked = run(commands["rust"] + ["verify"], encode(witnesses))[0]
    compare("independent proof witnesses", b"true\n" * len(witnesses), checked)
    verdicts = Counter(v for _, v in valid)
    require(set(verdicts) == {"unique", "multiple", "none", "incomplete"}, verdicts)
    tests = valid + edited + guards(records)
    require(len(tests) == 266, "verification population")
    requests, expected = zip(*tests)
    outputs = batches(commands, encode(requests), rows=24)
    for name, out in outputs.items():
        compare("verification " + name, encode(expected), out)
    raw, expected_bytes = framing(records)
    for name, out in batches(commands, raw).items():
        compare("limit precedence " + name, expected_bytes, out)
    changed_answer(outputs["native"], outputs["native"].replace(b"invalid\n", b"none\n", 1))
    sample, answer = zip(*[tests[x] for x in (0, 2, 120, 241, 245)])
    measure(commands, encode(sample), dict.fromkeys(commands, encode(answer)))
    print("verified", dict(verdicts), "witnesses", len(witnesses),
          "proof sha256", sha256(produced["native"]).hexdigest())
    print("reader complete expected=391 completed=391 produced=120 valid=120 edits=120 guards=26 framing=5")
    large_bindings(commands)


def large_case(seed):
    """Each connected cage contains one hole. Its sum determines that digit."""
    from masks import sample
    _, digits, order = sample(9, seed)
    grid = "".join(map(str, digits))
    clues = list(grid)
    cages = []
    for row in range(9):
        # Alternate horizontal and vertical runs between seeds.
        line = [9*row+i if seed % 2 else 9*i+row for i in range(9)]
        start = 0
        for length in (2, 2, 2, 3):
            cells = line[start:start+length]
            start += length
            hole = min(cells, key=order.index)
            clues[hole] = "."
            total = sum(digits[i] for i in cells)
            cages.append(f"{total}:" + ",".join(map(str, cells)))
    return "9 1 " + "".join(clues) + " " + " ".join(cages), grid


def large_bindings(commands):
    # These extra controls exercise all 81 cells on fresh grids. Rewriting
    # the binding after a swap forces the checker to inspect the proof body.
    cases, grids = zip(*(large_case(seed) for seed in range(99001, 99021)))
    require(len(set(grids)) == len(set(cases)) == 20, "distinct 9x9 boards")
    print("large proof generation 9x9 seeds 99001..99020")
    data = encode("P\t" + case for case in cases)
    require(sha256(data).hexdigest() ==
            "d1eec98b33463100d591270a91e83d78cd029b8809a340f80f5a8ed2d86619ec",
            "large puzzle stream")
    generated = batches(commands, data, rows=5)
    for name, output in generated.items():
        compare("large proofs " + name, generated["rust"], output)
    proofs = generated["rust"].decode("ascii").splitlines()
    require(len(proofs) == 20, "large proof count")
    queries, expected, witnesses = [], [], []
    for i, (case, grid, proof) in enumerate(zip(cases, grids, proofs, strict=True)):
        claim, _, stats, _, solutions = inspect(case, proof)
        require(claim == "unique" and stats["nodes"] == 1 and
                stats["N"] + stats["C"] == 36 and solutions == [grid], ("large proof", i))
        witnesses.append(case + "\t" + grid)
        other = proofs[i-1]
        forged = other.replace(cases[i-1], case, 1)
        require(forged.startswith(f"R1|{case}|unique|") and forged != proof, "body swap")
        queries.extend(request(case, text, nodes=1, depth=0) for text in (proof, other, forged))
        expected.extend(["unique", "invalid", "invalid"])
    compare("large witness grids", b"true\n" * 20,
            run(commands["rust"] + ["verify"], encode(witnesses))[0])
    print("large proof bytes in seed order", list(map(len, proofs)))
    print("large proof replay plus header and body swaps")
    for name, output in batches(commands, encode(queries), rows=9).items():
        compare("large proof replay " + name, encode(expected), output)
    print("supplemental bindings complete expected=80 completed=80 produced=20 verified=20 "
          "swapped=20 rebound=20")
