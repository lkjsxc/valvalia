"""Independent wire and decision checks. Invoke from the repository root."""
import argparse
import os
from pathlib import Path
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
FIX = HERE / "fixtures"
CC = Path(os.environ["VALVALIA_COMPILER"]).resolve()
COMMON = ["--no-store", "--library-dir", CC.parent / "library"]
TESTS = []


def stage(test):
    TESTS.append(test)
    return test


def capture(cmd, text=""):
    p = sp.run(cmd, input=text, text=True, capture_output=True, timeout=18)
    if p.returncode:
        raise RuntimeError(f"{cmd} exited {p.returncode}: {p.stderr[:2000]} {p.stdout[-200:]}")
    return p.stdout


def compare(actual, expected):
    if actual != expected:
        a, b = actual.splitlines(), expected.splitlines()
        i = next((j for j, pair in enumerate(zip(a, b)) if pair[0] != pair[1]), min(len(a), len(b)))
        raise AssertionError(f"row {i+1}: {a[i:i+2]!r} expected {b[i:i+2]!r}")


class Checks:
    def __init__(self, directory, engine):
        self.root = directory
        self.engine = engine
        self.rust = directory / "witness"
        capture(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", self.rust])
        self.cmd = self.compile(HERE)
        self.count = 0

    def compile(self, source):
        ir = self.root / (source.name + ".vvair")
        capture([CC, "ir", source / "main.vva", *COMMON, "-o", ir])
        return [CC, "run", ir, *COMMON, "--engine", self.engine, "--grant", "input", "--grant", "out"]

    def check(self, text, expected, rust=None):
        if rust is not None:
            compare(capture([self.rust, rust], text), expected)
        compare(capture(self.cmd, text), expected)
        self.count += 1


@stage
def cases(c):
    c.check((FIX/"probe.txt").read_text(), (FIX/"probe.out").read_text(), "probe")
    for bad in ["a", "afg1", "FF"]:
        c.check(f"probe 1 {bad}\n", "error hex\n", "probe")
    for reply, reason in [("", "eof"), ("say 2 0 0 pass\n", "identity"),
                          ("say 1 0 1 invalid\n", "identity"), ("say 1 0 0 fail XX\n", "verdict")]:
        c.check("probe 1 00\n" + reply, "ask 1 0 0 00\nerror " + reason + "\n", "probe")
    for text, reason in [("probe 1 00", "eof"), ("probe 01 01\n", "number"),
                         ("probe 1 " + "00"*4097 + "\n", "limit"),
                         ("probe 1  00\n", "syntax"), ("probe 1 \x00\n", "syntax")]:
        c.check(text, "error " + reason + "\n")


def encoded(data):
    return data.hex() or "-"


def judge(data):
    if b"A" in data and b"C" in data.split(b"A", 1)[1]:
        return "fail X"
    return "fail Y" if b"B" in data else "pass"


def csv_driver(data):
    import csv
    import re
    field = rb'(?:"(?:[^"]|"")*"|[^",]*)'
    if any(b < 32 or b > 126 for b in data) or not re.fullmatch(field + rb"(?:," + field + rb")*", data):
        return "invalid"
    row = next(csv.reader([data.decode()], strict=True)) if data else [""]
    return "fail F" if len(row) != len(data.split(b",")) else "pass"


def live(c, exchanges):
    import select
    import time
    deadline = time.monotonic() + 12
    p = sp.Popen(c.cmd, stdin=sp.PIPE, stdout=sp.PIPE, bufsize=0)
    try:
        for send, expect in exchanges:
            if send:
                p.stdin.write(send.encode())
            row = bytearray()
            while not row.endswith(b"\n"):
                if not select.select([p.stdout], [], [], max(0, deadline-time.monotonic()))[0]:
                    raise TimeoutError(expect)
                byte = p.stdout.read(1)
                if not byte:
                    raise EOFError(expect)
                row.extend(byte)
            compare(row.decode(), expect)
        compare(p.communicate(timeout=4)[0].decode(), "")
        assert p.returncode == 0
    finally:
        if p.poll() is None:
            p.kill()
        p.wait()
    c.count += 1


@stage
def drivers(c):
    samples = [b"", b"A", b"CA", b"AC", b"B", b"BAC", b"ABC", b"\0A\nC", b"BBCA"]
    text = "".join(f"builtin {i} {encoded(s)}\n" for i,s in enumerate(samples))
    expected = "".join(f"{'start' if judge(s).startswith('fail') else 'skip'} {i} {judge(s)}\n"
                       for i,s in enumerate(samples))
    c.check(text, expected)
    def csv_cases():
        for i, (data, expected) in enumerate([(b"", "pass"), (b'a,"b,c"', "fail F"),
                                            (b'"a""b",c,', "pass"), (b'"x', "invalid"),
                                            (b'a"b', "invalid"), (b'"x"y', "invalid"),
                                            (b'"a,b"\n', "invalid")]):
            yield f"probe {i} {encoded(data)}\n", f"ask {i} 0 0 {encoded(data)}\n"
            verdict = csv_driver(data)
            assert verdict == expected
            status = "start" if expected == "fail F" else "skip"
            yield f"say {i} 0 0 {verdict}\n", f"{status} {i} {expected}\n"
    live(c, csv_cases())


def units(indexed, unit):
    result = []
    pending = []
    for item in indexed:
        pending.append(item)
        if unit == "byte" or item[1] == 10:
            result.append(pending)
            pending = []
    if pending:
        result.append(pending)
    return result


def offsets(indexed):
    return ",".join(str(i) for i,_ in indexed) or "-"


def payload(indexed):
    return bytes(b for _,b in indexed)


def deletions(grouped, parts):
    n = len(grouped)
    for i in range(parts):
        a, b = i*n//parts, (i+1)*n//parts
        left = sum(grouped[:a], [])
        deleted = sum(grouped[a:b], [])
        yield len(left), len(left)+len(deleted), left + sum(grouped[b:], [])


@stage
def partitions(c):
    text = expected = ""
    for data in [b"z", b"\n\n", b"a\nb\na\nq\nz", b"a\r\nb\n\n", b"ab\0ab"]:
        for mode in ["line", "byte"]:
            rows = units(list(enumerate(data)), mode)
            for parts in range(1, len(rows)+1):
                text += f"cuts {mode} {parts} {encoded(data)}\n"
                for a,b,rest in deletions(rows, parts):
                    expected += f"omit {a} {b} {encoded(payload(rest))} {offsets(rest)}\n"
    c.check(text, expected, "cuts")
    c.check("cuts line 1 -\n", "error limit\n")


def reference(data, mode="byte", driver=judge, ident=1):
    # Generate *all* alternatives from lists of indexed bytes before
    # deciding which replies would be observed on a serial wire.
    original = driver(data)
    log = [f"ask {ident} 0 0 {encoded(data)}", f"say {ident} 0 0 {original}"]
    kept = list(enumerate(data))
    if not original.startswith("fail "):
        log.append(f"skip {ident} {original}")
        return log, kept
    round_id = 0
    for unit in [mode]:
        g = 2
        while kept:
            rows = units(kept, unit)
            g = min(len(rows), g)
            round_id += 1
            alternatives = list(deletions(rows, g))
            answers = [driver(payload(rest)) for _,_,rest in alternatives]
            winner = next((k for k,x in enumerate(answers) if x == original), None)
            for k, (_,_,rest) in enumerate(alternatives):
                key = f"{ident} {round_id} {k+1}"
                log += [f"ask {key} {encoded(payload(rest))}", f"say {key} {answers[k]}"]
                if k == winner:
                    break
            if winner is None:
                log.append(f"miss {ident} {round_id} {unit} {g}")
                if g == len(rows):
                    break
                g *= 2
            else:
                a,b,kept = alternatives[winner]
                log.append(f"cut {ident} {round_id} {winner+1} {unit} {g} {a} {b} {original}")
                g = 2
    log.append(f"done {ident} {encoded(payload(kept))} {offsets(kept)}")
    return log, kept


def lines(rows):
    return "".join(row + "\n" for row in rows)


def replies(rows):
    return lines(row for row in rows if row.startswith("say "))


@stage
def reductions(c):
    for mode in ["line","byte"]:
        text = expected = ""
        for data in [b"", b"XYZ", b"B", b"ABC", b"ACd", b"A\nC\nend", b"\nA\nA\nC\nC\n"]:
            log, _ = reference(data, mode)
            text += f"run 1 local {mode} {encoded(data)}\n"
            expected += lines(log)
        c.check(text, expected)
    for data, driver in [(b'a,"b,c",d',csv_driver), (b'abc', lambda s:"fail E"), (b'', lambda s:"fail E")]:
        log, _ = reference(data, driver=driver)
        c.check(f"run 1 pipe byte {encoded(data)}\n"+replies(log), lines(log))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, len(TESTS)+1), default=len(TESTS))
    args = parser.parse_args()
    Path("target").mkdir(exist_ok=True)
    done = count = 0
    try:
        with tempfile.TemporaryDirectory(dir="target") as directory:
            c = Checks(Path(directory), args.engine)
            for test in TESTS[:args.through]:
                test(c)
                if c.count == count:
                    raise AssertionError(f"no results from {test.__name__}")
                done += 1
                count = c.count
    finally:
        state = "complete" if done == args.through else "failed (see exception)"
        print(f"{args.engine} {done}/{args.through} stages {count} checks {state}", flush=True)


if __name__ == "__main__":
    main()
