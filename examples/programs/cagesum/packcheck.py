"""End-to-end pack, bounded resume and cross-puzzle evidence tests."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from branches import inspect
from catalog import encode
from pack import MAX_FRAME, transfer
from removals import reconstruct
from routes import batches, changed_answer, compare, measure, require, run
from verify import request

FIRST = b"4\t98021\t8\n"
LAST = b"4\t98022\t8\n"
SEEDS = FIRST + encode(f"9\t{s}\t3" for s in range(98001, 98021)) + LAST


def equal(one, two):
    with one.open("rb") as a, two.open("rb") as b:
        while True:
            chunk = a.read(65536)
            compare("pack bytes", chunk, b.read(65536))
            if not chunk:
                break


def cli(directory, build, name, mode, keys, path):
    prior = set(directory.iterdir())
    require(keys.read_bytes() == SEEDS, "initial seed bytes")
    command = [sys.executable, "-B", Path(__file__).resolve().with_name("pack.py"),
               build, name, mode, keys, path]
    result = subprocess.run(command, capture_output=True, cwd=directory, timeout=22*3*900+120)
    require((result.returncode, result.stderr) == (0, b""), (name, mode, result.stderr[:1024]))
    require(set(directory.iterdir()) == prior | {path}, "pack file effects")
    require(result.stdout.count(b"\n") == 1, "profile framing")
    stats = json.loads(result.stdout)
    require(keys.read_bytes() == SEEDS and stats["seed_sha256"] == sha256(SEEDS).hexdigest(),
            "seed digest")
    require(0 < stats["peak_frame_bytes"] <= MAX_FRAME, "record byte cap")
    require(stats["driver_peak_kib"] > 0 and stats["child_peak_kib"] > 0, "profile RSS")
    print("pack", name, mode, stats, flush=True)
    return stats


def fragments(command, first, second):
    def trial(key, old, mode):
        output = BytesIO(old)
        stats = transfer(command, BytesIO(key), output, mode)
        return output.getvalue(), stats

    row, stats = trial(FIRST, first[:23], "resume")
    require(row == first and stats["generated"] == 1, "short matching fragment")
    changed = first.rsplit(b"\t", 1)[0] + b"\t" + second.rsplit(b"\t", 1)[1]
    changed_answer(first, changed)
    invalid = [
        (FIRST, first.replace(b"B1\t1", b"B1\t2", 1), "resume"),
        (LAST, first, "resume"), (b"4\t01\t8\n", first, "resume"),
        (FIRST[:-1], first, "resume"), (FIRST, first + b"\n", "replay"),
        (FIRST, b"", "replay"), (FIRST, first[:-1], "replay"),
        (FIRST, b"bad", "resume"), (FIRST, changed, "replay"),
        (FIRST, b"x" * (MAX_FRAME + 1), "replay"),
    ]
    reasons = ["record key", "record key", "noncanonical seed", "seed framing",
               "pack has extra data", "missing complete record", "missing complete record",
               "invalid fragment", "replay refused", "pack row too long"]
    for (key, raw, mode), expected in zip(invalid, reasons, strict=True):
        output = BytesIO(raw)
        try:
            transfer(command, BytesIO(key), output, mode)
        except AssertionError as error:
            reason = error.args[0]
            if isinstance(reason, tuple):
                reason = reason[0]
            require(reason == expected, ("wrong refusal", error, expected))
            require(output.getvalue() == raw, ("wrote on refusal", error))
        else:
            raise AssertionError(("accepted invalid pack", key, mode))
    return len(invalid)


def prepare(clean, resumed, keys, reference):
    trials, witnesses = Counter(), 0
    sizes, verification, large = [], [], []
    total = sha256()
    with clean.open("rb") as src, resumed.open("xb") as dst:
        for i, key in enumerate(keys.splitlines(), 1):
            row = src.readline(MAX_FRAME + 1)
            head = b"B1\t" + str(i).encode() + b"\t" + key + b"\t"
            require(row.startswith(head) and row.endswith(b"\n") and len(row) <= MAX_FRAME, i)
            total.update(row)
            journal, proof = row[len(head):-1].split(b"\t")
            final = journal.split(b"~", 3)[2]
            require(proof.startswith(b"R1|" + final + b"|unique|"), "proof binding")
            grid = journal.split(b"~", 2)[1].split(b"|")[2].split(b" ")[2]
            verification.append(final + b"\t" + grid + b"\n")
            case, text = final.decode("ascii"), proof.decode("ascii")
            request_key = tuple(map(int, key.split(b"\t")))
            counts, puzzle, last_proof, grids = reconstruct(request_key, journal.decode("ascii"))
            require((puzzle, last_proof) == (case, text), "wrong final acceptance")
            trials.update(counts)
            witnesses += len(grids)
            verified = run(reference + ["verify"], encode(grids))[0]
            compare("packed trial grids", b"true\n" * len(grids), verified)
            claim, _, stats, _, solutions = inspect(case, text)
            require(claim == "unique" and stats["open"] == 0 and
                    solutions == [grid.decode("ascii")], "wrong packed witness")
            if key.startswith(b"9\t"):
                large.append((case, text))
            sizes.append(len(proof))
            if i == 1:
                first = row
            if i <= 21:
                dst.write(row)
            else:
                last = row
        require(not src.read(1) and len(sizes) == 22, "clean pack length")
    require(len(large) == len({case for case, _ in large}) == 20, "distinct 9x9 finals")
    require(sum(trials.values()) == 1652, "pack trial count")
    print("pack trials", dict(trials), "witnesses", witnesses, flush=True)
    return first, last, sizes, b"".join(verification), total.hexdigest(), large


def replay_row(row):
    return b"L\t" + row.split(b"\t", 2)[2]


def check_large(commands, large):
    # Test each final puzzle with its own proof, with its neighbour's
    # proof and with that same wrong body under the correct header.
    tests = []
    for i, (case, proof) in enumerate(large):
        previous, wrong = large[i - 1]
        changed = wrong.replace(previous, case, 1)
        require(changed.startswith(f"R1|{case}|unique|") and changed != proof, "changed body")
        tests.extend(request(case, row, nodes=8) for row in (proof, wrong, changed))
    require(len(tests) == 60, "large pack bindings")
    outputs = batches(commands, encode(tests), rows=5)
    for name, output in outputs.items():
        compare("packed 9x9 proof swaps " + name, b"unique\ninvalid\ninvalid\n" * 20, output)


def check(commands):
    build = commands["rust"][0].parent
    print("pack seeds 98021, 98001..98020, 98022", sha256(SEEDS).hexdigest(), flush=True)
    with TemporaryDirectory() as td:
        directory = Path(td)
        keys = directory / "seeds"
        keys.write_bytes(SEEDS)
        expected = None
        for name, command in commands.items():
            clean = directory / (name + ".clean")
            resumed = directory / (name + ".resumed")
            generated = cli(directory, build, name, "create", keys, clean)
            first, last, sizes, verification, digest, large = prepare(
                clean, resumed, SEEDS, commands["rust"])
            require(generated["generated"] == generated["records"] == 22 and not generated["replayed"] and
                    generated["pack_sha256"] == digest and
                    generated["proof_total_bytes"] == sum(sizes), "generation profile")
            print(name, "proof bytes in order", sizes)
            if expected is None:
                expected = clean
            equal(expected, clean)
            replay = cli(directory, build, name, "resume", keys, resumed)
            require(replay["generated"] == 1 and replay["replayed"] == 21 and replay["records"] == 22 and
                    replay["pack_sha256"] == digest, "resume profile")
            equal(clean, resumed)
            checked = cli(directory, build, name, "replay", keys, resumed)
            require(checked["replayed"] == checked["records"] == 22 and checked["generated"] == 0 and
                    checked["pack_sha256"] == digest, "read-only replay")
            equal(clean, resumed)
            require(fragments(command, first, last) == 10, "pack mutations")
            verified = run(commands["rust"] + ["verify"], verification)[0]
            compare("packed grids " + name, b"true\n" * 22, verified)

        check_large(commands, large)
        # Keep the final proof fixed while changing just the journal.
        # Also change the puzzle binding and swap the final proof alone.
        a, b = replay_row(first), replay_row(last)
        other = a.rsplit(b"\t", 1)[1]
        changed = b.rsplit(b"\t", 1)[0] + b"\t" + other
        different = b.replace(LAST[:-1], FIRST[:-1], 1)
        prefix, proof = a.rsplit(b"\t", 1)
        missing = prefix.rsplit(b"~", 1)[0] + b"\t" + proof
        edit = a.replace(b"/A/R1|", b"/E/R1|", 1)
        require(edit != a and missing != a, "journal mutation")
        probes = a + edit + missing + b + changed + different
        outputs = batches(commands, probes, rows=1, timeout=900)
        for name, output in outputs.items():
            compare("cross-pack " + name, b"ok\nerror\nerror\n" * 2, output)
        journal, proof = b.decode("ascii").rstrip("\n").rsplit("\t", 2)[1:]
        case = journal.split("~", 3)[2]
        wrong = other.decode("ascii").rstrip("\n")
        tests = encode([request(case, proof), request(case, wrong)])
        verdicts = batches(commands, tests)
        for name, output in verdicts.items():
            compare("cross-proof " + name, b"unique\ninvalid\n", output)
        measure(commands, tests, dict.fromkeys(commands, b"unique\ninvalid\n"))
    print("pack complete expected=145 completed=145 create=22 resume=22 replay=22 fragment=1 "
          "invalid=10 bindings=8 large=60")
