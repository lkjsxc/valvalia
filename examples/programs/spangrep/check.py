"""Independent span and line selection checks. Run from the repository root."""
import argparse
import hashlib
import itertools
import shutil
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
BUILD = Path("target/spangrep")
COMPILER = os.environ["VALVALIA_COMPILER"]


def invoke(args, data=b"", codes=(0,)):
    run = subprocess.run(args, input=data, capture_output=True, timeout=45,
                         env=dict(os.environ, LC_ALL="C"))
    if run.returncode not in codes:
        raise AssertionError((args, run.returncode, run.stderr[:2500], run.stdout[-300:]))
    return run


def emit(source, name):
    digest = hashlib.sha256(Path(COMPILER).read_bytes())
    for path in sorted(source.glob("*.vva")):
        digest.update(path.name.encode())
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    ir = BUILD / f"{name}-{digest.hexdigest()}.vvair"
    if not ir.exists():
        invoke([COMPILER, "ir", source / "main.vva", "-o", ir])
    return ir


def execute(ir, engine, data, width=1):
    return invoke([COMPILER, "run", ir, "--engine", engine, "--grant", "input",
                   "--grant", "out", "--grant", f"threads={width}"], data).stdout


def grep(pattern, log):
    def records(flags):
        result = invoke(["grep", flags, "-e", pattern], log, (0, 1))
        if result.returncode == 1 and result.stdout:
            raise AssertionError("grep wrote data on no selection")
        return result.stdout.split(b"\n")[:-1]

    spans = []
    for row in records("-aEnbo"):
        number, start, data = row.split(b":", 2)
        spans.append((int(number), int(start), int(start) + len(data), data))
    selected = [int(row.split(b":", 1)[0]) for row in records("-aEn")]
    return spans, selected


def report(pattern, log):
    spans, selected = grep(pattern, log)
    rows = []
    for line in selected:
        rows.append(b"S:%d\n" % line)
        for number, start, end, data in spans:
            if number == line:
                rows.append(b"M:%d:%d:%d:%s\n" % (line, start, end, data))
    rows.append(b"C:%d\n" % len(selected))
    return b"".join(rows)


def compare(case, actual, expected):
    if actual != expected:
        i = next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b),
                 min(len(actual), len(expected)))
        part = slice(max(0, i - 50), i + 90)
        raise AssertionError((case, i, actual[part], expected[part]))


def fixtures(stage):
    log = (HERE / "demo.log").read_bytes()
    for p in (b"aa", b"[a-z][0-9]", b".:", b"[^ab]", b"[-a]", b"[]a]",
              rb"\.", rb"\[a\]", rb"\\", b"no such string", b""):
        yield p, log, report(p, log)
    for data in (b"", b"\n", b"a\na", b"a\n\n", b"\r\na\x00b"):
        yield b".", data, report(b".", data)
    for p, error in [(b"x[z-a]", b"range:3"), (b"ab[", b"bracket:2"),
                     (b"ab\\", b"escape:2"), (b"[a-b-c]", b"class:4"),
                     (b"a\t", b"printable:1"), (b"a" * 257, b"pattern:256")]:
        yield p, b"ignored\n", b"E:" + error + b"\n"

    if stage < 2:
        return
    corpus = b"".join(bytes(row) + b"\n" for n in range(5)
                      for row in itertools.product(b"ab", repeat=n))
    patterns = (HERE / "patterns.txt").read_bytes().splitlines()
    assert len(patterns) >= 20 and corpus.count(b"\n") == 31
    for p in patterns:
        yield p, corpus, report(p, corpus)
    for p in [b"(" * 16 + b"a" + b")" * 16, b"a" * 256,
              b"(a{16,16}){16,16}", b"^a+$", b"((a*)*)*$"]:
        log = b"aa\n" + b"a" * 256 + b"\n"
        yield p, log, report(p, log)
    # 1792 + 240 + 15 consuming states plus the final accept.
    limit = b"((aaaaaaa){16,16}){16,16}(aaaaaaaaaaaaaaa){16,16}a{15,15}"
    yield limit, b"a\n", b"C:0\n"
    yield limit + b"a", b"", b"E:states:%d\n" % len(limit)
    for p, error in [(b"(" * 17 + b"a" + b")" * 17, b"depth:16"),
                     (b"(a", b"group:0"), (b"a)", b"close:1"),
                     (b"a$z", b"anchor:1"), (b"a**", b"atom:2"),
                     (b"a{4,2}", b"order:4"), (b"a{1,17}", b"bound:4"),
                     (b"a{1,}", b"number:4"), (b"a{2}", b"comma:3"),
                     (b"a{1,2", b"brace:5"), (rb"\1", b"escape:0"),
                     (b"[[:digit:]]", b"class:1"),
                     (b"((a{16,16}){16,16}){16,16}", b"states:19")]:
        yield p, b"ignored\n", b"E:" + error + b"\n"


def mutation(engine, ir):
    source = BUILD / "first-end"
    source.mkdir(exist_ok=True)
    for path in HERE.glob("*.vva"):
        shutil.copyfile(path, source / path.name)
    matcher = source / "matching.vva"
    good = matcher.read_text()
    assert good.count("best = Some(pos);") == 1
    matcher.write_text(good.replace("best = Some(pos);", "return Some(pos);"))
    bad = emit(source, "mutant")
    p, log = b"a|aa", b"aa\n"
    data = b"find\n" + p + b"\n" + log
    want = report(p, log)
    actual = execute(ir, engine, data)
    compare("correct", actual, want)
    wrong = execute(bad, engine, data)
    try:
        compare("first end", wrong, want)
    except AssertionError:
        compare("exact mutant", wrong, b"S:1\nM:1:0:1:a\nM:1:1:2:a\nC:1\n")
        print(f"longest PASS {actual!r} first end rejected {wrong!r}")
        return
    raise AssertionError("first-end mutation escaped")


def brands(engine):
    control = BUILD / "control"
    control.mkdir(exist_ok=True)
    shutil.copyfile(HERE / "linker.vva", control / "linker.vva")
    twin = (HERE / "brand.vva").read_text()
    path = control / "main.vva"
    path.write_text(twin)
    ir = emit(control, "same")
    invoke([COMPILER, "run", ir, "--engine", engine])
    assert twin.count("}, local);") == 1
    path.write_text(twin.replace("}, local);", "}, foreign);"))
    refusal = invoke([COMPILER, "check", path], codes=(1,)).stderr
    if b"main.vva:14:5: E_BRAND foreign arena handle" not in refusal:
        raise AssertionError(refusal)
    print("same builder PASS, foreign rejected", refusal.splitlines()[0].decode())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 3))
    args = parser.parse_args()
    BUILD.mkdir(exist_ok=True, parents=True)
    cases = list(fixtures(args.through))
    total, done = len(cases) + 1 + (4 if args.through >= 2 else 0), 0
    try:
        print(invoke(["grep", "--version"]).stdout.splitlines()[0].decode())
        ir = emit(HERE, "main")
        data = b"cases\n"
        wanted = b""
        for p, log, answer in cases:
            data += b"%d\n%s\n%s" % (len(log), p, log)
            wanted += answer
        compare("cases", execute(ir, args.engine, data + b"\n"), wanted)
        done += len(cases)
        demo = (HERE / "demo.log").read_bytes()
        compare("find", execute(ir, args.engine, b"find\naa\n" + demo), report(b"aa", demo))
        done += 1
        if args.through >= 2:
            mutation(args.engine, ir)
            done += 2
            brands(args.engine)
            done += 2
    finally:
        status = "complete" if done == total else "failed (see exception)"
        print(f"{args.engine} stage={args.through} expected={total} completed={done} "
              f"results={done} {status}")


if __name__ == "__main__":
    main()
