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
        self.input = []
        self.output = []

    def compile(self, source):
        ir = self.root / (source.name + ".vvair")
        capture([CC, "ir", source / "main.vva", *COMMON, "-o", ir])
        return [CC, "run", ir, *COMMON, "--engine", self.engine, "--grant", "input", "--grant", "out"]

    def check(self, text, expected, rust=None):
        if rust is not None:
            compare(capture([self.rust, rust], text), expected)
        # Reuse the session for complete commands in the same stage.
        # An expected protocol error terminates it. Keep its EOF and
        # all preceding commands inside the same comparison.
        self.input.append(text)
        self.output.append(expected)
        if expected.startswith("error ") or "\nerror " in expected:
            self.flush()

    def flush(self):
        if self.input:
            compare(capture(self.cmd, "".join(self.input)), "".join(self.output))
            self.count += len(self.input)
            self.input.clear()
            self.output.clear()


@stage
def cases(c):
    c.check((FIX/"probe.txt").read_text(), (FIX/"probe.out").read_text(), "probe")
    # The longest valid frame must reach the identity check.
    longest = "say 999999999 999999999 999999999 invalid"
    assert len(longest) == 41
    c.check(f"probe 1 -\n{longest}\n", "ask 1 0 0 -\nerror identity\n")
    c.check(f"probe 1 -\n{longest}x\n", "ask 1 0 0 -\nerror limit\n")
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


def live_csv_reduction(c):
    """Answer the bytes actually presented by the reducer over pipes."""
    import select
    import time
    data = b'1,"two,three",4'
    deadline = time.monotonic()+15
    p = sp.Popen(c.cmd,stdin=sp.PIPE,stdout=sp.PIPE,bufsize=0)
    rows = []
    try:
        p.stdin.write(f"run 1 pipe both {encoded(data)}\n".encode())
        pending = b""
        while True:
            while b"\n" not in pending:
                if not select.select([p.stdout],[],[],max(0,deadline-time.monotonic()))[0]:
                    raise TimeoutError(rows[-1:])
                block = os.read(p.stdout.fileno(),4096)
                if not block:
                    raise EOFError(rows[-1:])
                pending += block
            raw,pending = pending.split(b"\n",1)
            row = raw.decode()
            rows.append(row)
            if row.startswith("ask "):
                _,ident,r,t,hexed = row.split()
                candidate = bytes.fromhex(hexed) if hexed != "-" else b""
                answer = csv_driver(candidate)
                p.stdin.write(f"say {ident} {r} {t} {answer}\n".encode())
            if row.startswith("done "):
                break
        assert not pending and p.communicate(timeout=3)[0] == b"" and p.returncode == 0
        expected, rest = reference(data,"both",csv_driver)
        compare(lines(rows),lines(expected))
        minimal(payload(rest),"fail F",csv_driver)
    finally:
        if p.poll() is None:
            p.kill()
        p.wait()
    c.count += 1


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


def reference(data, mode="byte", driver=judge, ident=1, batch=False):
    # Generate *all* alternatives from lists of indexed bytes before
    # deciding which replies would be observed on a serial wire.
    original = driver(data)
    log = [f"ask {ident} 0 0 {encoded(data)}", f"say {ident} 0 0 {original}"]
    kept = list(enumerate(data))
    if not original.startswith("fail "):
        log.append(f"skip {ident} {original}")
        return log, kept
    round_id = 0
    for unit in (["line","byte"] if mode == "both" else [mode]):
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
                if not batch and k == winner:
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
    live_csv_reduction(c)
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


def minimal(data, answer, driver):
    assert driver(data) == answer
    assert all(driver(data[:i]+data[i+1:]) != answer for i in range(len(data)))


def mutation(c):
    import shutil
    wrong = c.root / "wrong"
    wrong.mkdir()
    for path in HERE.glob("*.vva"):
        shutil.copyfile(path, wrong/path.name)
    p = wrong/"search.vva"
    source = p.read_text()
    assert source.count("answer == target") == 1
    p.write_text(source.replace("answer == target", "match answer { Verdict::Fail(_) => true, _ => false }"))
    fixture = "run 1 local byte 414243\n"
    expected = lines(reference(b"ABC")[0])
    right = capture(c.cmd, fixture)
    bad = capture(c.compile(wrong), fixture)
    compare(right, expected)
    try:
        compare(bad, expected)
    except AssertionError:
        pass
    else:
        raise AssertionError("accepted wrong code")
    def evidence(text):
        rows = text.splitlines()
        return next(x for x in rows if x.startswith("cut ")), rows[-1]
    assert evidence(right) == ("cut 1 2 2 byte 3 1 2 fail X", "done 1 4143 0,2")
    assert evidence(bad) == ("cut 1 1 1 byte 2 0 1 fail Y", "done 1 42 1")
    assert "ask 1 1 1 4243\nsay 1 1 1 fail Y\ncut 1 1 1 " in bad
    assert judge(b"B") == "fail Y" and judge(b"AC") == "fail X"
    print("ABC accepted", evidence(right), "mutant rejected", evidence(bad), flush=True)
    c.count += 2


@stage
def two_pass(c):
    import itertools
    cases = [bytes(word) for n in range(4) for word in itertools.product(b"ABC", repeat=n)]
    cases.extend([b"a\nA\nB\nC\nz", b"\0\nA\n\nC\n", b"B\0C\nB", b"xxAxxxCxx"])
    requests = expected = ""
    for i,data in enumerate(cases):
        log, rest = reference(data, "both", ident=i)
        if judge(data).startswith("fail"):
            minimal(payload(rest), judge(data), judge)
        requests += f"run {i} local both {encoded(data)}\n"
        expected += lines(log)
    c.check(requests, expected)
    mutation(c)


def alternate(a,b):
    from itertools import zip_longest
    def turns(log):
        current = []
        for row in log:
            if row.startswith("ask ") and current:
                yield current
                current = []
            current.append(row)
        yield current
    return [row for pair in zip_longest(turns(a), turns(b), fillvalue=[]) for group in pair for row in group]


@stage
def suspensions(c):
    for a,b in [(b"A\nBC\nd", b"YB\0"), (b"B", b"AC"), (b"", b"B")]:
        x = reference(a, "both", ident=7)[0]
        y = reference(b, "both", ident=9)[0]
        log = alternate(x,y)
        for driver in ["local","pipe"]:
            text = f"duo 7 {driver} both {encoded(a)} 9 {encoded(b)}\n"
            c.check(text+(replies(log) if driver == "pipe" else ""), lines(log))
    for key in ["9 1 1", "7 1 2", "7 0 1"]:
        text = "duo 7 pipe byte 4143 9 42\nsay 7 0 0 fail X\nsay 9 0 0 fail Y\n"
        expected = "ask 7 0 0 4143\nsay 7 0 0 fail X\nask 9 0 0 42\nsay 9 0 0 fail Y\nask 7 1 1 43\n"
        c.check(text+f"say {key} pass\n", expected+"error identity\n")


def rounds(log):
    # Recover the barriers from the independent serial decision history.
    groups = []
    for row in log:
        tag, ident, r, *_ = row.split()
        if tag == "ask" and (not groups or groups[-1][0] != r):
            groups.append((r, [], [], []))
        groups[-1][{"ask":1,"say":2}.get(tag,3)].append(row)
    return groups


def wire_groups(ident, data, mode, driver, unique, budget):
    events = rounds(reference(data, mode, driver, ident, batch=True)[0])
    result = []
    size = len(data)
    logical = queries = commits = copied = 0
    remaining = list(enumerate(data))
    for r, asks, answers, decision in events:
        logical += len(asks)
        selected = {}
        for index, row in enumerate(asks):
            key = row.split()[-1] if unique else index
            selected.setdefault(key, index)
        if budget is not None and queries + len(selected) > budget:
            logical -= len(asks)
            result.append((r, [], [], [
                f"unfinished {ident} {driver(data)} {encoded(payload(remaining))} {offsets(remaining)}"]))
            break
        queries += len(selected)
        for event in decision:
            if event.startswith("cut "):
                parts = event.split()
                size -= int(parts[7])-int(parts[6])
                copied += size
                del remaining[int(parts[6]):int(parts[7])]
                commits += 1
        result.append((r, [asks[i] for i in selected.values()],
                       [answers[i] for i in selected.values()], decision))
    result[-1][-1].append(f"stats {ident} {logical} {queries} {commits} {copied}")
    return result


def batch_log(cases, mode="byte", driver=judge, order="normal", unique=False, budget=None):
    import random
    import itertools
    rng = random.Random(24)
    groups = [wire_groups(i, data, mode, driver, unique, budget) for i,data in cases]
    trace, incoming = [], []
    for wave in itertools.zip_longest(*groups):
        answers = []
        for (i,_), group in zip(cases,wave):
            if group:
                r, asks, says, _ = group
                if not asks:
                    trace += group[3]
                    continue
                trace += asks + [f"end {i} {r} {len(asks)}"]
                answers += says
        if order == "reverse":
            answers.reverse()
        if order == "shuffle":
            rng.shuffle(answers)
        incoming += answers
        for group in wave:
            if group and group[1]:
                trace += group[2] + group[3]
    return lines(trace), lines(incoming)


@stage
def batches(c):
    cases = [(1,b"BBAAB"), (2,b"AACCB")]
    for order in ["normal","reverse","shuffle"]:
        trace, incoming = batch_log(cases, order=order)
        assert "cut 1 1 1 byte 2" in trace
        c.check("batch 1 pipe byte 4242414142 2 4141434342\n"+incoming, trace)
    c.check("batch 1 local byte 4242414142 2 4141434342\n", trace)
    prefix = "ask 1 0 0 4242\nend 1 0 1\nsay 1 0 0 fail Y\nask 1 1 1 42\nask 1 1 2 42\nend 1 1 2\n"
    for key, fault in [("1 1 2", "duplicate"), ("2 1 1","identity"),
                       ("1 0 0","identity"), ("1 1 3","identity"), ("1 1 0","identity")]:
        text = "batch 1 pipe byte 4242\nsay 1 0 0 fail Y\nsay 1 1 2 fail Y\n"
        c.check(text+f"say {key} fail Y\n", prefix+f"error {fault}\n")


@stage
def repeated(c):
    for data, mode in [(b"BBBBB","byte"), (b"A\nA\nC\nC\n","both"), (b"BAAAB","byte"),
                       (b"B\nB\nB", "line"), (b"AAACCC","byte")]:
        cases = [(5,data),(8,data)]
        full = batch_log(cases,mode)[0]
        grouped, incoming = batch_log(cases,mode,order="shuffle",unique=True)
        def decisions(trace):
            return [s for s in trace.splitlines() if s.startswith(("cut ","miss ","done "))]
        assert decisions(full) == decisions(grouped)
        c.check(f"unique 5 pipe {mode} {encoded(data)} 8 {encoded(data)}\n"+incoming, grouped)
    trace, _ = batch_log([(1,b"BBBB")],unique=True)
    assert "stats 1 6 4 2 3" in trace
    c.check("unique 1 local byte 42424242\n",trace)
    c.check("unique 1 pipe byte 4242\nsay 1 0 0 fail Y\nsay 1 1 2 fail Y\n",
            "ask 1 0 0 4242\nend 1 0 1\nsay 1 0 0 fail Y\nask 1 1 1 42\nend 1 1 1\nerror identity\n")


@stage
def budgets(c):
    cases = [(1,b"ABCA"), (2,b"BBBBB")]
    full = batch_log(cases,unique=True)[0]
    needed = max(int(row.split()[3]) for row in full.splitlines() if row.startswith("stats "))
    for limit in [1, 2, needed-1, needed]:
        trace, incoming = batch_log(cases,unique=True,budget=limit,order="reverse")
        assert (trace == full) == (limit == needed)
        assert ("unfinished" in trace) == (limit < needed)
        c.check(f"limit {limit} 1 pipe byte 41424341 2 4242424242\n"+incoming,trace)
    c.check("limit 0 1 local byte 41\n","error limit\n")
    c.check("limit 3 1 pipe byte 4143\nsay 1 0 0 fail X\nsay 1 1 1 pass\n",
            "ask 1 0 0 4143\nend 1 0 1\nsay 1 0 0 fail X\nask 1 1 1 43\nask 1 1 2 41\nend 1 1 2\nerror eof\n")
    read_fd, write_fd = os.pipe()
    os.close(read_fd)
    try:
        p = sp.run(c.cmd,input=b"limit 1 1 pipe byte 41\n",stdout=write_fd,stderr=sp.PIPE,timeout=10)
    finally:
        os.close(write_fd)
    assert p.returncode != 0 and (b"R0007" in p.stderr or p.returncode == -13), (p.returncode,p.stderr)
    c.count += 1


def audit(data, driver, code, ident=1):
    text = f"audit {ident} {code} {encoded(data)}\n"
    log = []
    def check(candidate, r, t):
        key = f"{ident} {r} {t}"
        answer = driver(candidate)
        log.extend([f"ask {key} {encoded(candidate)}", f"say {key} {answer}"])
        return answer
    if check(data,0,0) != f"fail {code}":
        log.append(f"lost {ident} {driver(data)}")
    else:
        count = 0
        for i in range(len(data)):
            if check(data[:i]+data[i+1:],1,i+1) == f"fail {code}":
                count += 1
                log.append(f"removable {ident} {i}")
        log.append(f"redundant {ident} {count}" if count else f"minimal {ident} {len(data)}")
    return text+replies(log), lines(log)


@stage
def replays(c):
    trace, _ = batch_log([(1,b"ABC")],unique=True)
    fixture = "replay unique 1 local byte 414243\n"
    compare((FIX/"replay.txt").read_text(), fixture+trace)
    saved = capture(c.cmd,fixture.removeprefix("replay "))
    compare(saved,trace)
    c.check(fixture+saved, f"verified {len(trace.splitlines())}\n")
    for old,new in [("ask 1 1 1 4243","ask 1 1 1 4242"),
                    ("ask 1 1 2","ask 1 1 3"), ("say 1 2 2 fail X","say 1 2 2 fail Y"),
                    ("cut 1 2 2","cut 1 2 3")]:
        assert trace.count(old) == 1
        row = trace[:trace.index(old)].count("\n")+1
        c.check(fixture+trace.replace(old,new),f"error replay {row}\n")
    for command, expected in [
        ("run 1 local byte 414243",lines(reference(b"ABC")[0])),
        ("duo 1 pipe byte 414243 2 42",lines(alternate(reference(b"ABC")[0],reference(b"B",ident=2)[0]))),
        ("audit 1 X 4143",audit(b"AC",judge,"X")[1]),
    ]:
        c.check(f"replay {command}\n"+expected, f"verified {len(expected.splitlines())}\n")
    for budget in [2,100]:
        cases = [(1,b'a,"b,c"'), (2,b'not"csv')]
        cmd = f"limit {budget} 1 pipe both {encoded(cases[0][1])} 2 {encoded(cases[1][1])}\n"
        trace, incoming = batch_log(cases,"both",csv_driver,"reverse",True,budget)
        saved = capture(c.cmd,cmd+incoming)
        compare(saved,trace)
        c.check("replay "+cmd+saved, f"verified {len(trace.splitlines())}\n")
        if budget == 100:
            final = bytes.fromhex(next(x.split()[2] for x in trace.splitlines() if x.startswith("done 1")))
            minimal(final,"fail F",csv_driver)
            c.check(*audit(final,csv_driver,"F"))
    for data in [b"AC", b"ABC", b"AB", b"AACC"]:
        c.check(*audit(data,judge,"X"))


@stage
def speed(c):
    import speed as bench
    import itertools
    text = expected = ""
    for n in range(4):
        for word in itertools.product(b"ABC",repeat=n):
            data = bytes(word)
            for mode in ["batch","unique"]:
                text += f"compact {mode} 1 both {encoded(data)}\n"
                expected += bench.compact(batch_log([(1,data)],"both",unique=mode=="unique")[0])
    c.check(text,expected)
    bench.benchmark(c,batch_log)


@stage
def ownership(c):
    import shutil
    fixtures = FIX / "ownership"
    controls = {
        "replace": ("4:5: E_BORROW", "held by candidate", "E0506"),
        "local": ("1:1: E_BORROW", "bytes conflicts", "E0515"),
        "grow": ("6:5: E_BORROW", "held by seen", "E0502"),
        "resume": ("7:25: E_MOVE", "k is uninitialized or moved", None),
        "send": ("5:10: E_MOVE", "replies is uninitialized or moved", "E0382"),
        "capture": ("slice.vva:150:5: E_AUTHORITY", "par cannot transfer capabilities", None),
    }
    # Compile independent bodies together. Each negative must have its
    # own located diagnostic, even after the first body was refused.
    def suite(suffix, directory):
        root = c.root/directory
        root.mkdir()
        modules, calls = [], []
        for name in controls:
            source = (fixtures/(name+suffix+".vva")).read_text()
            source = source.replace("fn main(", "pub fn exercise(")
            source = source.replace("input: Stdin, threads: Threads", "input: Stdin")
            (root/(name+".vva")).write_text(source)
            modules.append(f"mod {name};")
            argument = "input" if name == "capture" else ""
            calls.append(f"{name}::exercise({argument});")
        entry = root/"main.vva"
        entry.write_text(lines(modules+["fn main(input: Stdin, threads: Threads) {",*calls,"}"]))
        return entry

    refused = sp.run([CC,"check",suite("","mistakes"),*COMMON],text=True,capture_output=True,timeout=18)
    diagnostics = (refused.stdout+refused.stderr).splitlines()
    assert refused.returncode
    compare(capture([CC,"run",suite("_ok","twins"),*COMMON,"--engine",c.engine,
                     "--grant","input","--grant","threads=2"]),"")
    for name,(location,reason,rust_code) in controls.items():
        bad = fixtures/(name+".vva")
        good = fixtures/(name+"_ok.vva")
        prefix = "" if name == "capture" else name+".vva:"
        assert any(prefix+location in row and reason in row for row in diagnostics), diagnostics
        c.count += 2
        if rust_code:
            # These four files have exactly the same source in Rust.
            rust = c.root/"control.rs"
            exe = c.root/"control"
            cmd = ["rustc","--edition=2021",rust,"-o",exe]
            shutil.copyfile(bad,rust)
            refused = sp.run(cmd,capture_output=True,text=True,timeout=12)
            assert refused.returncode and rust_code in refused.stderr, refused.stderr
            shutil.copyfile(good,rust)
            capture(cmd)
            compare(capture([exe]),"")
            c.count += 2
    print("6 valvalia refusal/twin pairs, 4 shared Rust pairs",flush=True)


@stage
def threads(c):
    import speed as bench
    from worker_check import check_ir, observe, shutdown
    check_ir(c.cmd[2])
    for unique in (False, True):
        data = bench.specimen(unique)
        mode = "unique" if unique else "batch"
        request = f"compact {mode} 1 both {data.hex()}\n"
        trace, _ = batch_log([(1,data)], "both", unique=unique)
        compare(capture([c.rust,"scoped"], request), bench.compact(trace))
        c.count += 1

    # The same immutable case feeds four workers. The first round has
    # one item. The first four-way split on ABBC uses all four workers.
    jobs = []
    for data, unique in [(b"ABBC",False),(b"A\nA\nC\nC\n",True)]:
        mode = "unique" if unique else "batch"
        command = f"{mode} 1 local both {encoded(data)}\n"
        trace, _ = batch_log([(1,data)], "both", unique=unique)
        compare(capture(c.cmd, command),trace)
        compare(capture([c.rust,"scoped"], f"compact {mode} 1 both {encoded(data)}\n"),
                bench.compact(trace))
        direct = reference(data,"both")[0]
        decisions = ("cut ","miss ","done ")
        assert [r for r in direct if r.startswith(decisions)] == [
            r for r in trace.splitlines() if r.startswith(decisions)]
        jobs.append((command,trace))
    # Crossed pipe replies still belong to this read and this worker
    # epoch. Only the external case/trial keys establish their meaning.
    cases = [(1,b"B"), (2,b"AC")]
    trace, incoming = batch_log(cases, "byte", order="reverse", unique=True)
    jobs.append(("unique 1 pipe byte 42 2 4143\n"+incoming,trace))
    jobs.append(("unique 1 local byte 42 2 4143\n",trace))
    limited, _ = batch_log([(1,b"BBBB")], unique=True, budget=3)
    jobs.append(("limit 3 1 local byte 42424242\n",limited))
    for width in (1,2,4):
        cmd = [*c.cmd, "--grant", f"threads={width}"]
        requests = expected = ""
        for order in ["forward","reverse"]:
            for command, trace in jobs:
                requests += f"workers {order} "+command
                counts = shutdown(trace,order=="reverse"," pipe " in command)
                if not command.startswith("limit"):
                    assert any(int(r.split()[5]) for r in counts.splitlines() if r.startswith("worker "))
                if command.startswith("batch"):
                    assert all(int(r.split()[3]) > 0 for r in counts.splitlines() if r.startswith("worker "))
                expected += trace + counts
        compare(capture(cmd,requests),expected)
        wrong = "workers reverse batch 7 pipe byte 4242\nsay 7 0 0 fail Y\n"
        wrong += "say 7 1 1 fail Y\nsay 9 1 2 fail Y\n"
        compare(capture(cmd,wrong), "ask 7 0 0 4242\nend 7 0 1\nsay 7 0 0 fail Y\n"
                "ask 7 1 1 42\nask 7 1 2 42\nend 7 1 2\nerror identity\n")
        c.count += 2*len(jobs)+1
        if c.engine == "native":
            observe(cmd,requests,expected,width,c.root)
            c.count += 1
        print(f"{c.engine} width={width} forward/reverse, idle, reuse, wrong ID complete",flush=True)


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
                c.flush()
                if c.count == count:
                    raise AssertionError(f"no results from {test.__name__}")
                done += 1
                count = c.count
    finally:
        state = "complete" if done == args.through else "failed (see exception)"
        print(f"{args.engine} {done}/{args.through} stages {count} checks {state}", flush=True)


if __name__ == "__main__":
    main()
