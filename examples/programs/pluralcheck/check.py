"""Independent byte-for-byte checks. Run from the repository root."""
import argparse
import os
from pathlib import Path
import subprocess

from mutant import mutation
from oracle import shared, evidence, matrix, report, ranges, representatives
from ownership import ownership
from schedule import schedules, changes, accounting
from speed import profile
from threads import emit, threads

HERE = Path(__file__).resolve().parent
WORK = Path("target/pluralcheck")
WORK.mkdir(parents=True, exist_ok=True)
V = Path(os.environ["VALVALIA_COMPILER"])
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]


def frame(mode, a, b):
    return f"{mode}\n@\nK\t{a}\n@fr\nK\t{b}\n.\n"


def cases(stage):
    yield (HERE / "fixtures/keys.txt").read_text(), "zz Count missing\nzz File missing\nzz Item extra\n"
    yield "keys 0\n@\na\t\n@z\n@Z\nb\tfoo\n.\n", "Z a missing\nZ b extra\nz a missing\n"
    yield frame("keys 1000000000", "x", "y"), ""
    yield frame("keys 1000000001", "", ""), "error request 1 6 maximum\n"
    yield frame("keys -1", "", ""), "error request 1 6 maximum\n"
    for rows, error in [
        ("@fr\n@fr", "request 4 2 duplicate"),
        ("@frx1", "request 3 5 locale"),
        ("@", "request 3 2 locale"),
        ("A\tx", "request 1 1 translation"),
        ("a\tx\na\ty\n@fr", "source 2 1 duplicate"),
        ("@fr\na\t\na\t", "fr 2 1 duplicate"),
        ("@fr\n\tt", "fr 1 1 key"),
        ("@fr\nbad", "fr 1 4 tab"),
        ("@fr\nK\ta\tb", "fr 1 4 printable"),
        ("a9\tx\n@fr", "source 1 2 key"),
        ("@fr\nK\t" + "x" * 513, "fr 1 515 length"),
        ("\n".join("@" + c for c in "abcdefghi"), "request 11 1 locales"),
    ]:
        yield f"keys 0\n@\n{rows}\n.\n", f"error {error}\n"

    if stage >= 3:
        yield frame("tree 0", "[=0||]", "[%6=5|[=1|$a|x]|$$]"), (
            "source K nodes 1\nchoice 0..6 0 0\nfr K nodes 5\nchoice 0..19 6 5\nchoice 6..15 0 1\n")
        yield frame("tree 0", "", "[=1000000000||]"), (
            "source K nodes 0\nfr K nodes 1\nchoice 0..15 0 1000000000\n")
        for template, at, cause in [
            ("|", 0, "stray"), ("x]", 1, "stray"), ("[]", 1, "test"),
            ("[=0]", 3, "first-bar"), ("[=0|x]", 5, "second-bar"),
            ("[=1||", 5, "close"), ("[=0|||]", 5, "close"), ("[=||]", 2, "decimal"),
            ("[%1=0||]", 2, "divisor"), ("[%7=0||]", 2, "divisor"),
            ("[%2=2||]", 4, "residue"), ("[=1000000001||]", 11, "constant"),
            ("[=0x||]", 3, "condition"), ("[ 1||]", 1, "equals"),
            ("[=1|" * 17 + "|]" * 17, 64, "depth"),
        ]:
            yield frame("tree 0", "", template), f"error fr 1 {at+3} {cause}\n"

    if stage >= 4:
        for a, b, n in [
            ("$file then $n$file", "$n $file $file", 0),
            ("$file$file$n", "$n$file$item", 61),
            ("[%3=1|[=4|$a|$b]|$c]", "$a", 4),
            ("[%3=1|[=4|$a|$b]|$c]", "$b", 7),
            ("[%3=1|[=4|$a|$b]|$c]", "$c", 6),
            ("$$$z", "[=1000000000|$z|$no]", 10**9),
        ]:
            yield frame(f"at {n} {n}", a, b), "fr K " + evidence(a, b, n)
        yield frame("at 0 1", "", ""), "error request 1 1 count\n"
        yield frame("at 1 1 fr Bad", "", ""), "error request 1 1 selection\n"
        yield ("at 1 0 fr B\n@\nA\t$x\nB\t$b\n@fr\nB\t$b\n.\n",
               "fr B " + evidence("$b", "$b", 0))

    if stage >= 5:
        yield from matrix("grid")
        for a, b in [
            ("$x", "[=2|$x|[=2|$bad|$x]]"),
            ("$x", "[=2|$x|[=2|$bad|[=65|$y|$x]]]"),
            ("$a$b$a", "$b$a"), ("", "$$"),
        ]:
            yield frame("scan 65", a, b), "fr K " + report(a, b, range(66))
        yield frame("scan 4096", "", ""), "error request 1 1 scan\n"
        yield ("scan 1\n@\nB\t$x\nA\t\n@z\nA\t\n@de\nB\t\nC\t\n.\n",
               "de A missing\nde B " + evidence("$x", "", 0) +
               "de C extra\nz A pass\nz B missing\n")

    if stage >= 6:
        yield from matrix("regrid")
        for a, b, m in ranges():
            yield frame(f"points {m}", a, b), f"fr K {representatives(a, b, m)}\n"
            if m <= 4095:
                yield frame(f"scan {m}", a, b), "fr K " + report(a, b, range(m+1))

    if stage >= 7:
        old, new = "[=2|$item|$file]", "[=61|$late|$file]"
        yield (frame("keep 120", "$file", old)[:-2] + f"+fr\nK\t{new}\n.\n",
               "before file item " + evidence("$file", old, 2) +
               "after file late " + evidence("$file", new, 61))
        yield (frame("keep 1", "$a", "$a")[:-2] + "+fr\nK\t$a\n.\n",
               "before a a pass\nafter a a pass\n")
        yield (frame("keep 1", "$a", "$a")[:-2] + "+it\nK\t$a\n.\n",
               "error request 6 2 revision\n")

    if stage >= 13:
        for mode in ("grid", "regrid"):
            yield (f"{mode} 65\n@\nA\t$x\nB\t$x\n@fr\nC\t[=61|$x$x|$x]\nD\t$x\nE\t$y\n.\n",
                   "A C 61\nA D pass\nA E 0\nB C 61\nB D pass\nB E 0\n")
        release = (HERE / "fixtures/release.txt").read_text()
        want = accounting("Keep $file in $folder and name $file twice",
                          "[=61|$folder $file|$file $file $folder]", 10**9, 2, 16, True)
        yield release, want.replace("fr K\n", "fr Archive\n")
        almost = "[=1|" * 16 + "$a" + "|]" * 16
        yield frame("check 1", almost, ""), "fr K " + report(almost, "", range(2))
        yield frame("check 1", "$a", "$a" * 256), "fr K " + evidence("$a", "$a" * 256, 0)
        yield frame("scan 4095", "$a" * 256, "$a" * 256), "error request 1 1 work\n"
        yield frame("keys 0", "", "é"), "error fr 1 3 printable\n"
        many = "".join(f"K{chr(65+n//26)}{chr(65+n%26)}\ttext\n" for n in range(65))
        yield f"keys 1\n@\n{many}@fr\n.\n", "error source 65 1 keys\n"



def run(cmd, data=b"", timeout=600):
    result = subprocess.run(cmd, input=data, stdout=subprocess.PIPE, timeout=timeout)
    result.check_returncode()
    return result.stdout


def compare(label, got, expected, requests):
    (WORK / label).write_bytes(got)
    if got != expected:
        a, b = got.split(b".\n"), expected.split(b".\n")
        i = next(i for i in range(max(len(a), len(b))) if a[i:i+1] != b[i:i+1])
        raise AssertionError(f"{label} case {i} {requests[i:i+1]!r} got {a[i:i+1]!r}, want {b[i:i+1]!r}")


def check(engine, stage):
    twins = list(shared(stage))
    examples = list(cases(stage))
    if stage >= 10:
        examples.extend(changes())
    if stage >= 8:
        examples.extend((frame(cmd, a, b), expected) for cmd, a, b, expected in schedules(stage))
    examples.extend((frame(cmd, a, b), expected) for cmd, a, b, expected in twins)
    requests, outputs = zip(*examples)
    data = "".join(requests).encode()
    expected = "".join(s + ".\n" for s in outputs).encode()
    (WORK / "input").write_bytes(data)
    (WORK / "expected").write_bytes(expected)
    source = emit(V, FLAGS, HERE, WORK, run) if stage >= 13 else HERE / "main.vva"
    cmd = [V, "run", source, *FLAGS, "--engine", engine,
           "--grant", "input", "--grant", "out"]
    if twins:
        model = WORK / "model"
        run(["rustc", "--edition=2021", "-O", HERE / "model.rs", "-o", model])
        lines = [f"{cmd}\t{a}\t{b}\n" for cmd, a, b, _ in twins]
        answers = "".join(expected + ".\n" for _, _, _, expected in twins).encode()
        compare("rust", run([model], "".join(lines).encode()), answers, lines)
        print(f"Rust matched {len(twins)} replies")
    compare(engine, run(cmd, data), expected, requests)
    if stage >= 6:
        sample = (HERE / "fixtures/exception.txt").read_bytes()
        start = data.index(sample)
        i = data[:start].count(b".\n")
        correct = "".join(s + ".\n" for s in outputs[i:i+2]).encode()
        (WORK / f"original-{engine}").write_bytes(correct)
        mutation(HERE, WORK, engine, cmd, run, correct)
    if stage >= 11:
        profile(engine, HERE, WORK, cmd, model, run, frame)
    if stage >= 12:
        ownership(engine, HERE, WORK, V, FLAGS, run)
    if stage >= 13:
        threads(engine, V, FLAGS, WORK, source, model, run, frame, compare)
    print(f"PASS {engine} through {stage}, complete {len(outputs)}/{len(requests)} replies")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("interpreter", "native"))
    parser.add_argument("--through", type=int, required=True, choices=range(1, 14))
    args = parser.parse_args()
    check(args.engine, args.through)
