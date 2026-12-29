"""Oracle and differential runner. Run from the repository root."""
import argparse
from oracle import answer
from mutation import mutation
from speed import benchmark
from mistakes import ownership
from parallel import threaded
import os
from itertools import product
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
WORK = Path("target/ordermatch")
V = Path(os.environ["VALVALIA_COMPILER"])
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def decoded(line):
    header, *records = line.split("|")
    out = "".join(f"symbol {s}\n" for s in header.split()[1])
    for record in records:
        n, op, s, i, *rest = record.split()
        side = rest.pop(0) if op == "N" else "-"
        p, q = map(int, rest or (0, 0))
        out += f"cmd {int(n)} {op} {s} {i} {side} {p} {q}\n"
    return out


def fixture(name):
    return (HERE / "fixtures" / (name + ".txt")).read_text().splitlines()


def exhaustive():
    variants = list(product("BS", (1, 2), (1, 2)))
    for orders in product(variants, repeat=3):
        line = "5 X 1 4 0 0"
        for n, (side, p, q) in enumerate(orders, 1):
            line += f"|{n} N X {'ABC'[n-1]} {side} {p} {q}"
        for suffix in ("", "|4 C X A", f"|4 U X A {orders[0][1]} 2"):
            yield line + suffix


def cases(stage):
    if stage >= 10:
        for line in fixture("moves"):
            clean = line.replace(" 11|", " 0|", 1)
            fixed = "|".join(r for r in clean.split("|") if not r.startswith("M "))
            expected = answer(fixed)
            yield line, answer(line)
            yield clean, expected
            yield fixed, expected
            yield "7 " + fixed.split(" ", 1)[1], expected
        for span, dest, why in [(2,1,"boundary"),(1,0,"unchanged"),(1,2,"destination")]:
            yield f"10 X 2 {span} 0 0|1 N X A S 4 1|M X {dest}|2 C X A", f"error 2 {why}\n"
    if stage >= 9:
        clean, = fixture("accept")
        for selector in [0, *range(4, 11), *range(12, 17)]:
            line = clean.replace(" 0|", f" {selector}|", 1)
            yield line, answer(line)
    if stage >= 8:
        for line in fixture("batches"):
            expected = answer(line)
            yield line, expected
            yield "7" + line[1:], expected
            header, body = line.split(" ", 1)
            for slots in (1, 2, 3, 4):
                fields = body.split(" ", 4)
                fields[1] = str(slots)
                fields[3] = str(1 - int(fields[3]))
                yield header + " " + " ".join(fields), expected
    if stage >= 7:
        for line in fixture("accounts"):
            yield line, answer(line)
    if stage >= 6:
        for line in fixture("receipts"):
            yield line, answer(line)
    if stage >= 5:
        histories = [("7" + line[1:]) if stage >= 7 else line for line in exhaustive()]
        assert len(set(histories)) == 1536
        for line in histories + fixture("why"):
            yield line, answer(line)
    if stage >= 4:
        for line in fixture("change"):
            yield line, answer(line)
    if stage >= 3:
        for line in fixture("trades"):
            yield line, answer(line)
    if stage >= 2:
        for line in fixture("queues"):
            yield line, answer(line)
    for line in fixture("feed"):
        yield line, decoded(line)
    header = "1 X 1 8 0 0"
    for line, why in [
        ("", "syntax"), ("1 XX 1 8 0 0", "symbols"), ("1 XYZWQ 1 8 0 0", "symbols"),
        ("1 X 0 8 0 0", "range"), ("1 X 1 129 0 0", "range"), ("x"*4097, "length"),
        ("x\x00", "ascii"),
    ]:
        yield line, f"error 0 {why}\n"
    for record, why in [
        ("1 N X A B 0 1", "range"), ("1 N X A S 10001 2", "range"),
        ("1 N X A B 1 1001", "range"), ("1 N X A B -1 5", "range"),
        ("1 N X A B 2 0", "range"), ("1 N X A B 1 9" + "0"*100, "range"),
        ("1 C Y A", "symbol"), ("1 U X a 4 6", "letter"), ("1 U X A 1", "syntax"),
        ("1 N X A D 1 1", "side"), ("1 K X B", "syntax"), ("3 C X A", "sequence"),
    ]:
        yield header + "|" + record, f"error 1 {why}\n"
    yield header + "|1 C X A|2 U X A 4 x", "error 2 range\n"
    full = header + "".join(f"|{i} C X A" for i in range(1, 129))
    yield full, decoded(full)
    yield full + "|129 C X A", "error 129 count\n"


def run(argv, data=b"", timeout=850):
    return subprocess.run(argv, input=data, stdout=subprocess.PIPE, check=True,
                          timeout=timeout).stdout


def compare(label, actual, expected):
    (WORK / label).write_bytes(actual)
    if actual != expected:
        a = actual.split(b".\n")
        b = expected.split(b".\n")
        i = next(i for i in range(max(len(a), len(b))) if a[i:i+1] != b[i:i+1])
        raise AssertionError(f"{label} history {i+1}, got {str(a[i:i+1])[:900]}, "
                             f"expected {str(b[i:i+1])[:900]}")


def check(engine, stage):
    WORK.mkdir(parents=True, exist_ok=True)
    tests = list(cases(stage))
    data = "".join(line + "\n" for line, _ in tests).encode()
    expected = "".join(answer + ".\n" for _, answer in tests).encode()
    (WORK / "feed").write_bytes(data)
    (WORK / "expected").write_bytes(expected)
    model = WORK / "model"
    run(["rustc", "-O", "--edition=2021", HERE / "model.rs", "-o", model])
    compare("rust", run([model], data), expected)
    cmd = [V, "run", HERE / "main.vva", *FLAGS, "--engine", engine, *GRANTS]
    compare(engine, run(cmd, data), expected)
    if stage >= 4:
        mutation(cmd, run, WORK, fixture('change')[:2], answer, stage >= 13)
    if stage >= 11:
        benchmark(cmd, model, run, engine, WORK)
    if stage >= 12:
        ownership(V, FLAGS, engine, WORK)
    if stage >= 13:
        threaded(cmd, model, engine, run, compare, fixture, FLAGS, WORK)
    print(f"complete {engine} through {stage}, {len(tests)}/{len(tests)} histories "
          f"matched Python and Rust, {len(expected)} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    args = parser.parse_args()
    check(args.engine, args.through)
