"""Cumulative byte comparisons. Run from the repository root."""
import argparse
import shutil
import oracle
from pathlib import Path
import os
import re
import struct
import subprocess
import time

HERE = Path(__file__).resolve().parent
WORK = Path("target/clonescan")
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]


def word(n):
    return struct.pack("<I", n)


def frame(raw):
    return word(len(raw)) + raw


def request(mode, a=b"", b=b"", minimum=1, extra=b""):
    return bytes([mode]) + word(minimum) + frame(a) + frame(b) + extra


def tokens(source):
    pattern = rb"//[^\r\n]*|[ \r\t\n]+|[a-zA-Z_]\w*|\d+|[()+*=,;{}-]|."
    for m in re.finditer(pattern, source):
        v = m[0]
        if v.isspace() or v.startswith(b"//"):
            continue
        if v in (b"let", b"if", b"return"):
            kind = "keyword"
        elif v.isdigit():
            kind = "number"
        elif v[:1].isalpha() or v.startswith(b"_"):
            kind = "name"
        else:
            assert v in b"()+-*=,;{}"
            kind = "punct"
        yield (kind, v.decode(), m.start(), m.end())


MUTATION = [(b"a + b", b"x + x", 3), (b"a + b", b"x + y", 3)]
EXAMPLES = MUTATION + [
    (b"", b"", 1), (b"a", b"", 1), (b"+++", b"++++", 1),
    (b"p a b", b"q x y", 2), (b"p + a p", b"q + y z", 3),
    (b"let v=01; // a\nreturn v", b"let x = 01;return x", 2),
    (b"a a b b a", b"a b b a b", 2), (b"01", b"1", 1),
    (b"+", b"-", 2), (b"abc + d", b"abc+d", 3),
]


def find(a, b, n):
    return oracle.intervals(list(tokens(a)), list(tokens(b)), n)


def evidence(a, b, n):
    return oracle.evidence(list(tokens(a)), list(tokens(b)), find(a, b, n))


def plan(slots, layout, budget):
    return word(slots) + word(layout) + word(budget)


def cases(stage):
    yield request(1), "files 0 0 1\n"
    yield request(1, b"abc\n", b"123", 11), "files 4 3 11\n"
    yield request(1, minimum=0), "error minimum request 1\n"
    yield request(1, b"x\xff"), "error ascii left 1\n"
    yield request(1, b"", b"//\x80"), "error ascii right 2\n"
    yield request(1, b" " * 16384), "files 16384 0 1\n"
    yield request(1, b"", b" " * 16385), "error bytes right 16384\n"
    yield request(1, b"abc")[:11], "error short left 2\n"
    yield request(1, b"", b"abc")[:-1], "error short right 2\n"
    yield b"\1", "error short request 1\n"
    yield request(1, extra=b"?"), "error trailing request 13\n"
    yield request(255), "error mode request 0\n"
    if stage < 2:
        return
    a = b"\tlet _9=01;//$\x00\r\nif(if0){return _9+40-1*X,2;}//eof"
    b = b"//\r22letA\t//%\nx"
    yield request(2, a, b), "".join(
        f"{side} {i} {j} {k} {s}\n" for side, data in [("left", a), ("right", b)]
        for k, s, i, j in tokens(data))
    for bad in [b"/", b"/ /", b"/\t/", b"/\n/"]:
        yield request(2, b"xy" + bad), "error slash left 2\n"
    yield request(2, b"", b"x\x00"), "error character right 1\n"
    yield request(2, b"//!\n@"), "error character left 4\n"
    yield request(2, b"+" * 1025), "error tokens left 1024\n"
    if stage < 3:
        return
    for a, b, i, j, n, result in [
        (b"a+b", b"x+x", 0, 0, 3, "conflict 2 2 2"),
        (b"a+a", b"x+y", 0, 0, 3, "conflict 2 2 2"),
        (b"p+a+b+a", b"x+y+x", 2, 0, 5, "accept a=x b=y"),
        (b"a b a", b"x x", 1, 0, 2, "conflict 1 2 1"),
        (b"if", b"z", 0, 0, 1, "conflict 0 0 0"),
        (b"if", b"let", 0, 0, 1, "conflict 0 0 0"),
        (b"+01", b"+1", 0, 0, 2, "conflict 1 1 1"),
        (b"x 01", b"x 01", 0, 0, 2, "accept x=x"),
        (b"a", b"", 0, 0, 1, "error range proposal 4"),
    ]:
        yield request(3, a, b, n, word(i) + word(j)), result + "\n"
    if stage < 4:
        return
    for a, b, n in EXAMPLES:
        yield request(4, a, b, n), oracle.positions(find(a, b, n))
    yield request(4, b"a", b"x", 1, word(1)), "error exhausted work 1\n"
    yield request(4, b"a", b"+", 1, word(2)), "complete 0\n"
    yield request(4, b"+" * 257, b"-" * 256), "error limit pairs 65536\n"
    if stage < 5:
        return
    for a, b, n in [MUTATION[1], EXAMPLES[7], EXAMPLES[-1]]:
        text = evidence(a, b, n)
        yield request(5, a, b, n), text
        yield request(15, a, b, n, text.encode()), f"verified {len(find(a, b, n))}\n"
    for body, reason, pos in [
        (b"match 0 3 0 3 0 5 0 5 3 a=x\n", "bindings", 0),
        (b"match 0 3 0 3 0 5 0 5 3 a=x b=x\n", "binding", 0),
        (b"match 0 3 0 3 0 4 0 5 3 a=x b=y\n", "span", 0),
        (b"match 0 2 0 2 0 3 0 3 2 a=x\n", "right", 0),
        (b"match 1 3 1 3 2 5 2 5 2 b=y\n", "left", 0),
        (b"complete 0\n", "incomplete", 11),
    ]:
        yield request(15, b"a + b", b"x + y", 1, body), f"error {reason} report {pos}\n"
    row = b"match 0 1 0 1 0 1 0 1 1 a=x\n"
    yield request(15, b"a", b"x", 1, row*2), f"error order report {len(row)}\n"
    if stage < 6:
        return
    for a, b, n in [*MUTATION, (b"a+1", b"1+x", 3), EXAMPLES[4], EXAMPLES[7]]:
        for mode in (6, 16):
            yield request(mode, a, b, n), evidence(a, b, n)
    a, b = b"let aa=010+x+x;", b"v+x=010+y+x=010"
    yield request(26, a, b, 3), oracle.buckets(list(tokens(a)), list(tokens(b)), 3)
    if stage < 7:
        return
    for row in [*MUTATION, EXAMPLES[6], EXAMPLES[8], (b"a+a", b"x+y+x", 1)]:
        yield request(7, *row), evidence(*row)
    for a, b in [(b"a b a + b", b"x + y + y"), (b"if x 01 x", b"if y 1 y")]:
        yield request(17, a, b), oracle.audit(list(tokens(a)), list(tokens(b)))
    if stage < 8:
        return
    for slots, layout, budget, row in [
        (1, 0, 1, (b"a+b+c+d+e+f", b"z+y+x+w+v+u", 11)),
        (2, 0, 2, EXAMPLES[7]), (3, 1, 3, EXAMPLES[4]),
        (4, 0, 1, MUTATION[1]), (4, 1, 30, EXAMPLES[2]),
    ]:
        yield request(8, *row, plan(slots, layout, budget)), evidence(*row)
    yield request(8, extra=plan(5, 0, 1)), "error slots plan 0\n"
    yield request(8, extra=plan(2, 2, 1)), "error layout plan 4\n"
    yield request(8, extra=plan(2, 1, 0)), "error budget plan 8\n"
    if stage < 9:
        return
    one = (b"a+b", b"x+y", 3)
    yield request(9, *one, plan(1, 0, 1)), (
        "page 0 1 1 0 0 open 0 0 0 0 0\n"
        "page 0 2 1 0 0 compare 0 0 0 0 0\n"
        "page 0 3 1 0 0 compare 0 0 0 1 1\n"
        "page 0 4 1 0 0 compare 0 0 0 2 1\n"
        "page 0 5 1 0 0 close 0 0 0 3 1\n"
        "page 0 6 1 1 1 done 1 0 0 0 0\n"
        "total 6 1 3 4 1\n" + evidence(*one))
    yield request(9, *one, plan(1, 0, 200)), (
        "page 0 1 6 1 1 done 1 0 0 0 3\ntotal 6 1 3 0 0\n" + evidence(*one))
    yield request(9, *one, plan(1, 0, 5)+word(5)), "error exhausted work 5\n"
    yield request(9, b"++", b"-", 1, plan(1, 0, 1)), (
        "page 0 1 1 0 0 lookup 1 0 0 0 0\n"
        "page 0 2 1 0 0 done 2 0 0 0 0\ntotal 2 0 0 0 0\ncomplete 0\n")
    yield request(9, b"a+1", b"1+x", 3, plan(1, 0, 3)), (
        "page 0 1 3 0 0 close 0 0 0 0 1\n"
        "page 0 2 1 1 0 done 1 0 0 0 0\ntotal 4 1 1 1 1\ncomplete 0\n")
    # A minimum of two is reached in mid-run. Neither edge has been closed.
    yield request(9, b"a+1", b"x+1", 2, plan(1, 0, 4)), (
        "page 0 1 4 0 0 compare 0 0 0 2 2\n"
        "page 0 2 4 1 1 compare 1 0 1 0 1\n"
        "page 0 3 3 1 0 done 2 0 0 0 3\ntotal 11 2 6 2 1\n"
        + evidence(b"a+1", b"x+1", 2))
    if stage < 10:
        return
    old = (b"a+b", b"x+y", 3)
    def session(script, budget=6):
        return request(10, *old, plan(1, 0, budget) + script)

    yield session(b"HSAAFS"), (
        "held 0 1 6\nstate 0 0 0 0\naccepted 1 1 3 1 0 1\npass 1 1 3 1 0 1\n"
        + evidence(*old) + "state 6 1 0 1\n")
    yield session(b"HASL"+frame(b"a+a")+b"ASF"), (
        "held 0 1 6\naccepted 1 1 3 1 0 1\nstate 6 1 0 1\nreuse 2 1 3 2\n"
        "stale 1 1 3 1 0 1\nstate 0 0 0 0\ncomplete 0\n")
    yield session(b"HASR"+frame(b"x-x")+b"ASF", 4), (
        "held 0 1 4\naccepted 1 1 3 1 0 1\nstate 4 0 1 0\nrebuild 1 2 3 2\n"
        "stale 1 1 3 1 0 1\nstate 0 0 0 0\ncomplete 0\n")
    yield session(b"HM"+word(2)+b"M"+word(3)+b"AF"), (
        "held 0 1 6\nrebuild 1 1 2 2\nrebuild 1 1 3 3\nstale 1 1 3 1 0 1\n"
        + evidence(*old))
    yield session(b"HAASHAF", 3), (
        "held 0 1 3\naccepted 1 1 3 1 0 1\npass 1 1 3 1 0 1\nstate 3 0 1 0\n"
        "held 0 2 3\naccepted 1 1 3 1 0 2\n" + evidence(*old))
    yield session(b"A"), "error empty session 12\n"
    yield session(b"M"+word(0)), "error minimum session 13\n"
    yield session(b"L"+frame(b"a/")), "error slash left 1\n"
    if stage < 11:
        return
    # Use the ordinary scanner too. The clock entry has its own output below.
    for _, row in workloads():
        yield request(7, *row), evidence(*row)
    # Stage 12 runs separate ownership cases with passing twins.
    if stage < 13:
        return
    for mapping, reason in [
        (b"a=x a=y", "binding"), (b"b=y a=x", "binding"),
        (b"a=y b=x", "binding"), (b"a=x b=y z=w", "bindings"),
    ]:
        line = b"match 0 3 0 3 0 5 0 5 3 "+mapping+b"\ncomplete 1\n"
        yield request(15, *MUTATION[1], line), f"error {reason} report 0\n"
    yield request(15, extra=b"\xff"), "error encoding report 0\n"
    yield request(15, extra=b"x"*65537), "error output report 65536\n"
    yield request(15, extra=b"complete 00\n"), "error number report 0\n"
    yield request(15, extra=b"complete 0"), "error count report 0\n"
    yield request(15, extra=b"complete 0\n"), "verified 0\n"
    for row in [(b"p+a p", b"q+y z", 2), (b"z+v", b"z+v", 1)]:
        text = evidence(*row)
        yield request(15, *row, text.encode()), f"verified {len(find(*row))}\n"


def run(command, data=b"", timeout=2400):
    result = subprocess.run(command, input=data, stdout=subprocess.PIPE, timeout=timeout)
    result.check_returncode()
    return result.stdout


def compare(actual, expected, label):
    if actual != expected:
        i = next((k for k, (x, y) in enumerate(zip(actual, expected)) if x != y),
                 min(len(actual), len(expected)))
        raise AssertionError(f"{label} byte {i} got {actual[i:i+150]!r} expected {expected[i:i+150]!r}")


def command(engine, source=HERE / "main.vva"):
    return [V, "run", source, *FLAGS, "--engine", engine, "--grant", "input", "--grant", "out"]


def mutation(engine):
    scratch = WORK / "mutant"
    scratch.mkdir(exist_ok=True)
    for source in HERE.glob("*.vva"):
        shutil.copyfile(source, scratch / source.name)
    path = scratch / "names.vva"
    original = path.read_text()
    guard = "if self.pairs.iter().any(|p| p.1 == y)"
    assert original.count(guard) == 1
    path.write_text(original.replace(guard, "if false"))
    data = b"".join(frame(request(4, *row)) for row in MUTATION)
    expected = "".join(oracle.positions(find(*row)) + ".\n" for row in MUTATION).encode()
    wrong = run(command(engine, scratch / "main.vva"), data)
    assert expected == b"complete 0\n.\nhit 0 0 3\ncomplete 1\n.\n"
    compare(wrong, b"hit 0 0 3\ncomplete 1\n.\n" * 2, "mutant")
    print("reverse guard removed", engine, "oracle", expected, "mutant", wrong)


def workloads():
    for line in (HERE / "fixtures/speed.tsv").read_bytes().splitlines():
        name, n, a, b = line.split(b"\t")
        yield name.decode(), (a, b, int(n))


def profile(engine):
    binary = WORK / "model"
    run(["rustc", "--edition", "2021", "-O", HERE / "model.rs", "-o", binary])
    ordinary = [*EXAMPLES, *(row for _, row in workloads())]
    compare(run([binary], b"".join(frame(request(5, *r)) for r in ordinary)),
            "".join(evidence(*r)+".\n" for r in ordinary).encode(), "scoped Rust")

    entries = [(name, mode, row) for name, row in workloads() for mode in [11, 21, 31]]
    data = b"".join(frame(request(mode, *row)) for _, mode, row in entries)
    expected = []
    for _, mode, (a, b, n) in entries:
        metrics = oracle.metrics(list(tokens(a)), list(tokens(b)), n, mode)
        body = evidence(a, b, n).encode()
        expected.append(((*metrics, len(body)), body))

    def checked(cmd, label):
        parts = run(cmd, data).split(b".\n")
        assert parts.pop() == b"" and len(parts) == len(entries)
        times = []
        for raw, (metrics, body) in zip(parts, expected):
            header, got = raw.split(b"\n", 1)
            tag, *fields = header.split()
            assert tag == b"sample" and len(fields) == 6, header
            compare(got, body, label)
            assert tuple(map(int, fields[:-1])) == metrics, (label, header, metrics)
            times.append(int(fields[-1]))
        return times

    rust = checked([binary], "Rust")
    times = checked(command(engine, HERE / "profile.vva") + ["--grant", "clock"], engine)
    print("workload variant pairs comparisons resumes peak bytes engine_ns rust_ns")
    for (name, mode, _), (metrics, _), ns, rs in zip(entries, expected, times, rust):
        print(name, mode, *metrics, ns, rs)


def parallel_cases():
    # Keep the serial proposal path and ordinary serial search in the same
    # batch. A single missed candidate changes the detailed coverage rows.
    for slots, layout, budget, row in [
        (1, 0, 1, MUTATION[0]), (2, 1, 1, MUTATION[1]),
        (2, 0, 4, (b"a+1", b"x+1", 2)),
        (3, 0, 4, (b"a + b", b"x + y", 2)),
        (4, 1, 3, (b"p+a p", b"q+y z", 2)),
        (4, 0, 1, (b"a", b"x", 1)), (3, 1, 1, EXAMPLES[2]),
        (2, 0, 1, (b"+1", b"1+", 2)),
    ]:
        a, b, n = row
        expected = oracle.coverage(list(tokens(a)), list(tokens(b)), n, True)
        settings = plan(slots, layout, budget)
        yield request(8, *row, settings), evidence(*row)
        yield request(43, *row, settings+word(0)), expected
        for reverse in (0, 1):
            yield request(33, *row, settings+word(reverse)), expected
    for mode in (13, 23):
        for order in (0, 1):
            args = plan(2, 1, 1) + word(order)
            yield request(mode, b"a+", b"x+", 2, args+word(4)), "error exhausted work 4\n"
            yield request(mode, b"ok", b"z /", 1, args), "error slash right 2\n"
            yield request(mode, b"a", b"x", 1, args), "coverage 1 1 1 4\n" + evidence(b"a", b"x", 1)
    traced = (
        "page 0 1 3 0 0 compare 0 0 0 1 1\n"
        "page 1 1 0 0 0 done 1 0 0 0 0\n"
        "page 0 2 3 1 1 done 2 0 0 0 2\n"
        "page 1 2 0 0 0 done 1 0 0 0 0\n"
        "coverage 1 1 3 6\n" + evidence(*MUTATION[1]))
    for mode in (53, 63):
        yield request(mode, *MUTATION[1], plan(2, 1, 3) + word(1)), traced
    yield request(13, extra=plan(2, 0, 1)+word(2)), "error delivery plan 12\n"


    # Both producers have an open pair after four units. Holding the
    # second group preserves both states without retaining either file.
    for mode in (20, 30):
        def group(script):
            extra = plan(2, 1, 4) + word(1) + script
            return request(mode, b"a+1", b"x+1", 2, extra)

        held = "held group 1 1 2 1 1 2\n"
        accepted = "accepted group 1 1 2 1 1 2\n"
        pending = "state 8 0 2 0\n"
        late = "stale group 1 1 2 1 1 2\nstate 0 0 0 0\n"
        result = "coverage 2 2 6 11\n" + evidence(b"a+1", b"x+1", 2)
        yield group(b"HAASHAASF"), (
            held + accepted + "pass group 1 1 2 1 1 2\n" + pending
            + "held group 1 1 2 1 2 2\naccepted group 1 1 2 1 2 2\n"
            "pass group 1 1 2 1 2 2\nstate 11 2 0 1\n" + result)
        yield group(b"HASL"+frame(b"a-1")+b"ASF"), (
            held + accepted + pending + "reuse 2 1 2 2\n" + late
            + "coverage 2 0 0 2\ncomplete 0\n")
        yield group(b"HAHR"+frame(b"")+b"ASF"), (
            held + accepted + "held group 1 1 2 1 2 2\nrebuild 1 2 2 2\n"
            "stale group 1 1 2 1 2 2\nstate 0 0 0 0\ncoverage 2 0 0 2\ncomplete 0\n")
        yield group(b"HM"+word(1)+b"M"+word(2)+b"ASF"), (
            held + "rebuild 1 1 1 2\nrebuild 1 1 2 3\n" + late + result)
        yield group(b"A"), "error empty session 16\n"


def emit():
    ir = WORK / "main.vvair"
    ir.unlink(missing_ok=True)
    run([V, "ir", HERE / "main.vva", *FLAGS, "-o", ir])
    bodies = ir.read_text().split("\nfn ")
    for path in ["task::spawn", "slice::visit_chunks"]:
        assert any(path in fn.splitlines()[0] and re.search(r"(?m)^@\S+ par$", fn)
                   for fn in bodies), path
    return ir


def sample(ir, width):
    # Files avoid pipe backpressure while sampling /proc. Use a large
    # batch of identical, independently checked requests.
    binary = WORK / f"workers-{width}"
    run([V, "build", ir, *FLAGS, "--grant", "input", "--grant", "out",
         "--grant", f"threads={width}", "-o", binary])
    source = b"+" * 12
    tokens_ = list(tokens(source))
    copies = 240
    data = frame(request(13, source, source, 3, plan(4, 1, 2000)+word(1)))
    expected = oracle.coverage(tokens_, tokens_, 3, False).encode() + b".\n"
    feed, output = WORK / "load", WORK / "result"
    feed.write_bytes(data * copies)
    peak = 0
    with feed.open("rb") as inp, output.open("wb") as out:
        with subprocess.Popen([binary], stdin=inp, stdout=out) as proc:
            try:
                deadline = time.monotonic() + 20
                while proc.poll() is None:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(binary)
                    try:
                        # A directory walk can mix departed and new tasks.
                        # Read the kernel's thread count in one status snapshot.
                        status = Path(f"/proc/{proc.pid}/status").read_bytes()
                        nr = re.search(rb"(?m)^Threads:\s+(\d+)$", status)
                        if nr:
                            peak = max(peak, int(nr[1]))
                    except (FileNotFoundError, ProcessLookupError):
                        break
                    time.sleep(0.0002)
            finally:
                if proc.poll() is None:
                    proc.kill()
            assert proc.wait() == 0
    compare(output.read_bytes(), expected * copies, f"sample {width}")
    print(f"slots=4 grant={width} sampled_peak={peak} replies={copies}")
    assert peak >= 1, "no live process sampled"


def parallel(engine, ir):
    rows = list(parallel_cases())
    data = b"".join(frame(r) for r, _ in rows)
    expected = "".join(s + ".\n" for _, s in rows).encode()
    (WORK / "parallel-expected.txt").write_bytes(expected)
    for width in (1, 2, 4):
        cmd = command(engine, ir) + ["--grant", f"threads={width}"]
        compare(run(cmd, data), expected, f"{engine} threads={width}")
        if engine == "native":
            sample(ir, width)
        print(f"paired {engine} grant={width} complete {len(rows)}/{len(rows)} replies")


def alphabet():
    # Euler tour of the directed graph whose edges are all 27 triples.
    from itertools import product
    symbols = (b"a", b"b", b"+")
    unused = {pair: list(symbols) for pair in product(symbols, repeat=2)}
    stack = [(b"a", b"a")]
    walk = []
    while stack:
        edge = stack[-1]
        if unused[edge]:
            stack.append((edge[1], unused[edge].pop()))
        else:
            walk.append(stack.pop())
    sequence = [walk[-1][0], *(p[1] for p in reversed(walk))]
    for n in range(1, 4):
        assert {tuple(sequence[i:i+n]) for i in range(len(sequence)-n+1)} == set(product(symbols, repeat=n))
    raw = b" ".join(sequence)
    a = list(tokens(raw))
    return request(17, raw, raw), oracle.audit(a, a)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 14))
    parser.add_argument("--exhaustive", action="store_true")
    parser.add_argument("--alphabet", action="store_true")
    parser.add_argument("--mutation", action="store_true")
    args = parser.parse_args()
    WORK.mkdir(exist_ok=True, parents=True)
    rows = list(cases(args.through))
    if args.alphabet:
        rows.append(alphabet())
    if args.exhaustive:
        rows.extend((request(5, *row), evidence(*row)) for row in oracle.short())
    data = b"".join(frame(r) for r, _ in rows) + b"\0"
    expected = "".join(s + ".\n" for _, s in rows) + f"error short batch {len(data)}\n.\n"
    (WORK / "expected.txt").write_text(expected)
    (WORK / "batch").write_bytes(data)
    if args.through >= 13:
        ir = emit()
        compare(run(command(args.engine, ir), data), expected.encode(), args.engine)
        parallel(args.engine, ir)
    else:
        compare(run(command(args.engine), data), expected.encode(), args.engine)
    if args.through >= 11:
        profile(args.engine)
    if args.through >= 12:
        import ownership
        ownership.check(WORK, V, FLAGS, args.engine)
    if args.mutation:
        mutation(args.engine)
    print(f"PASS {args.engine} through {args.through} complete {len(rows)+1}/{len(rows)+1} replies")


if __name__ == "__main__":
    main()
