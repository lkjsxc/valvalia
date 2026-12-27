"""Independent span and line selection checks. Run from the repository root."""
import argparse
import re
import hashlib
import itertools
import os
import shutil
import select
import time
import tempfile
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
BUILD = Path("target/spangrep")
COMPILER = os.environ["VALVALIA_COMPILER"]


def invoke(args, data=b"", codes=(0,)):
    run = subprocess.run(args, input=data, capture_output=True, timeout=480,
                         env=dict(os.environ, LC_ALL="C"))
    if run.returncode not in codes:
        raise AssertionError((args, run.returncode, run.stderr[:2500], run.stdout[-300:]))
    return run


def emit(source, name, entry="main.vva"):
    digest = hashlib.sha256(Path(COMPILER).read_bytes())
    digest.update(os.fsencode((source / entry).resolve()))
    for path in sorted(source.glob("*.vva")):
        digest.update(path.name.encode())
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    ir = BUILD / f"{name}-{digest.hexdigest()}.vvair"
    if not ir.exists():
        invoke([COMPILER, "ir", source / entry, "-o", ir])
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
    if stage == 1:
        yield from basic()
        return
    if stage == 8:
        yield from classes()
        return
    yield from extended_patterns()


def basic():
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


def extended_patterns():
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
                     (b"a{1,x}", b"number:4"), (b"a{2x}", b"comma:3"),
                     (b"a{1,2", b"brace:5"), (rb"\1", b"escape:0"),
                     (b"[[foo]]", b"class:1"),
                     (b"((a{16,16}){16,16}){16,16}", b"states:19")]:
        yield p, b"ignored\n", b"E:" + error + b"\n"


def classes():
    alphabet = bytes(range(128))
    for name in b"alnum alpha blank cntrl digit graph lower print punct space upper xdigit".split():
        p = b"[[:" + name + b":]]+"
        yield p, alphabet, report(p, alphabet)
    for p in (b"a{1,}", b"a{2}", b"[[:digit:]]", b"[^[:space:]x]+", b"[-[:alnum:]_]+",
              b"^([[:alpha:]]{2,})$", b"a{0}", b"a{0,}", b"(a?){3,}", b"(ab){2,}$",
              b"x{16}", b"([[:digit:]]?){0,}", rb"\{2\}"):
        data = b"\naa\nx\nababab\nABC\na12\n :-_\t\n{2}\n" + b"x" * 16
        yield p, data, report(p, data)
    for p, error in [(b"[[:word:]]", b"class-name:3"), (b"x[[:digit]", b"class-end:2"),
                     (b"[[:alnum:]-a]", b"class:10"), (b"[a-[:digit:]]", b"range:2"),
                     (b"ab{17}", b"bound:3"), (b"a{,}", b"number:2"),
                     (b"((a{16}){16}){8,}", b"states:13")]:
        yield p, b"", b"E:" + error + b"\n"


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


def splice(log, spans, replacement):
    result = []
    cursor = 0
    for _, start, end, data in spans:
        result.extend((log[cursor:start], replacement(data)))
        cursor = end
    result.append(log[cursor:])
    return b"".join(result)


def frame(mode, pattern, log, cut=0, extra=b""):
    return b"%d\n%d\n%s\n%s\n%s%s" % (len(log), cut, mode, pattern, extra, log)


def fragments():
    log = b"\naaab\n:aab\r\naaa"
    pattern = b"a+|ab"
    spans, selected = grep(pattern, log)
    expected = report(pattern, log)
    plain = splice(log, spans, lambda data: b"&:")
    wrapped = splice(log, spans, lambda data: b"<" + data + data + b">&")
    for cut in range(len(log) + 1):
        yield frame(b"find", pattern, log, cut), expected
        yield frame(b"literal", pattern, log, cut, b"&:\n"), plain
        yield frame(b"template", pattern, log, cut, b"<&&>\\&\n"), wrapped
    yield frame(b"extract", pattern, log), b"".join(x[3] + b"\n" for x in spans)
    yield frame(b"count", pattern, log), b"%d\n" % len(selected)
    for log in [b"", b"\n", b"\n\n", b"\r\n", b"a\na\n", b"baba", b"b\x00c\n"]:
        spans, selected = grep(b"a*", log)
        yield frame(b"literal", b"a*", log, 0, b"\n"), splice(log, spans, lambda _: b"")
        yield frame(b"template", b"a*", log, 0, b"&\n"), log
        yield frame(b"count", b"a*", log), b"%d\n" % len(selected)
    yield frame(b"template", b"a", b"a", 1, b"a\\x\n"), b"E:template:1\n"
    yield frame(b"find", b"a", b"z\n\xff"), b"E:ascii:2\n"
    yield frame(b"find", b"a" * 400, b"unused"), b"E:pattern:256\n"


def framed_check(ir, engine, fixtures, width=1):
    data = b"frames\n" + b"".join(x for x, _ in fixtures) + b"\n"
    wanted = b"".join(y for _, y in fixtures)
    compare(("frames", width), execute(ir, engine, data, width), wanted)


def pipe_check(ir, engine):
    # The three-byte match crosses a 1024-byte input-buffer boundary even
    # when the first read fills the buffer exactly.
    header = b"template\nabc\n[&]\n"
    log = b"x" * (1023 - len(header)) + b"abc\n\nabc"
    spans, _ = grep(b"abc", log)
    compare("pipe", execute(ir, engine, header + log),
            splice(log, spans, lambda data: b"[" + data + b"]"))


def batch_answer(patterns, log):
    references = [grep(p, log) for p in patterns]
    rows, totals = [], []
    lines = log.split(b"\n")
    if lines[-1] == b"":
        lines.pop()
    base = 0
    for n, line in enumerate(lines, 1):
        for i, (matches, selected) in enumerate(references, 1):
            rows.append(b"P:%d:%d\n" % (i, n))
            if n in selected:
                rows.append(b"S:%d\n" % n)
            local = []
            for number, start, end, data in matches:
                if number == n:
                    rows.append(b"M:%d:%d:%d:%s\n" % (n, start, end, data))
                    local.append((n, start - base, end - base, data))
            rewritten = splice(line, local, lambda data: b"[" + data + b"]")
            rows.append(b"R:" + rewritten + b"\n")
        base += len(line) + 1
    for i, (matches, selected) in enumerate(references, 1):
        size = sum(end - start for _, start, end, _ in matches)
        totals.append(b"T:%d:%d:%d:%d\n" % (i, len(selected), len(matches), size))
    return b"".join(rows + totals)


def batch_cases():
    for patterns, log, states in [
        ((b"a|aa", b"a*$"), b"aa\n\nba\naba\naaa\nxx\n:\r\n\naa\na", (5, 4)),
        ((b"^(a?)*$", b"b+$"), b"a\naaa\naaa\nbb\nbb\nbbb\n", (6, 4)),
        ((b".", b"$"), b"", (2, 2)),
    ]:
        expected = batch_answer(patterns, log)
        blocks = (log.count(b"\n") + int(bool(log) and not log.endswith(b"\n")) + 7) // 8
        for limit in (0, 1, 32):
            extra = b"%s\n%d\n[&]\n" % (patterns[1], limit)
            yield frame(b"batch", patterns[0], log, len(log) // 2, extra), expected, states, limit, blocks


def counters(row, index, states, limit, blocks):
    tag, *fields = row.split(b":")
    assert tag == b"D", row
    ident, count, hits, misses, stored, bypassed, guided = map(int, fields)
    assert (ident, count) == (index, states), row
    assert min(hits, misses, stored, bypassed, guided) >= 0, row
    assert misses == stored + bypassed and stored <= limit * blocks, row
    if not blocks:
        assert hits == misses == guided == 0, row
    if not limit:
        assert hits == stored == 0, row
    return hits, misses, stored, bypassed, guided


def parallel(ir, engine, cases):
    data = b"frames\n" + b"".join(x[0] for x in cases) + b"\n"
    serial = execute(ir, engine, data, 1)
    compare("width two vs one", execute(ir, engine, data, 2), serial)
    actual = iter(serial.split(b"\n")[:-1])
    for _, want, states, limit, blocks in cases:
        rows = []
        for row in want.split(b"\n")[:-1]:
            rows.append(next(actual))
            if row.startswith(b"T:"):
                index = int(row[2:3])
                counters(next(actual), index, states[index - 1], limit, blocks)
        compare(("batch", limit), b"\n".join(rows) + b"\n", want)
    assert next(actual, None) is None
    print(f"batch {len(cases)} cases x widths 1,2 matched grep and each other")


def cache_cases():
    for p, log, states, guided in [
        (b"a+$", b"aaaa\naaaa\n", 4, 0),
        (b"a+b|a", b"a" * 30, 6, 1),
        (b"^b|a*b$|a?", b"a" * 20 + b"xaaaab\n", 11, 1),
        (b"(a?)*b$", b"a" * 24 + b"x\n", 6, 1),
        (b"a*|b+", b"baaaa\naababa\n", 6, 0),
    ]:
        expected = report(p, log)
        for limit in (0, 1, 32):
            data = frame(b"stats", p, log, 1, b"%d\n" % limit)
            yield data, expected, states, limit, guided


def cache_check(ir, engine, cases):
    data = b"frames\n" + b"".join(x[0] for x in cases) + b"\n"
    actual = iter(execute(ir, engine, data).split(b"\n")[:-1])
    for i, (_, want, states, limit, guided) in enumerate(cases):
        rows = [next(actual) for _ in range(want.count(b"\n"))]
        compare(("cache", i, limit), b"\n".join(rows) + b"\n", want)
        row = next(actual)
        hits, misses, stored, skipped, observed = counters(row, 1, states, limit, 1)
        assert observed == guided, (i, row)
        if limit == 0:
            steps = hits + misses
        assert hits + misses == steps, (i, row)
        if i < 3:
            # Eight transitions in all. Interior and end-of-line keys
            # differ. A one-entry cache retains only the interior key.
            assert (hits, misses, stored, skipped) == {
                0: (0, 8, 0, 8), 1: (5, 3, 1, 2), 32: (6, 2, 2, 0),
            }[limit], row
            print("stats", limit, row.decode())
    assert next(actual, None) is None


def boundary_cases():
    full = b"a" * 4096
    yield frame(b"stats", b".", b"", 0, b"129\n"), b"E:cache:0\n"
    yield frame(b"find", b"^((a?)*)*$", full + b"\n", 4096), report(b"^((a?)*)*$", full + b"\n")
    yield frame(b"find", b"a+$", full + b"a", 4096), report(b"a+$", full + b"a")
    yield frame(b"find", b"b", b"x\n" + full + b"a\n", 300), b"C:0\n"
    yield frame(b"count", b"(a+)*b$", b"a" * 96, 12), b"0\n"
    yield frame(b"find", b"((a{16,16}){16,16}){16,16}", full), b"E:states:19\n"
    yield frame(b"find", b"(((a{16,16}){16,16}){16,16}){0,0}", b"a"), b"S:1\nC:1\n"


def long_lines():
    for n in (8192, 8193, 16384):
        log = b"x" * (n - 6) + b"ababab"
        yield frame(b"find", b"^x+(ab)+$", log, n - 1), report(b"^x+(ab)+$", log)
    yield frame(b"find", b"a", b"z\n" + b"a" * 16385), b"E:line:16386\n"
    # The largest frame is legal even when a bad pattern stops compilation.
    yield frame(b"find", b"[", b"a" * 32768, 32768), b"E:bracket:0\n"
    for n in (0, 16385):
        yield frame(b"tune", b"a", b"", 0, b"0\n%d\n0\n" % n), b"E:chunk:0\n"


def budgets(ir, engine):
    pattern = b"a+b|a"
    log = b"a" * 30
    answer = report(pattern, log)
    size = (len(log) + 1) * 8
    cases = [(1, 0), (3, size - 1), (16, size), (16384, size + 1)]
    requests = [frame(b"tune", pattern, log, 29, b"1\n%d\n%d\n" % pair) for pair in cases]
    rows = iter(execute(ir, engine, b"frames\n" + b"".join(requests) + b"\n").splitlines())
    for chunk, budget in cases:
        wanted = b"".join(next(rows) + b"\n" for _ in range(answer.count(b"\n")))
        compare(("budget", chunk, budget), wanted, answer)
        stats = counters(next(rows), 1, 6, 1, 1)
        assert stats[-1] == int(budget >= size)
        if budget == 0:
            slow = stats
        if budget == size - 1:
            assert stats == slow
    assert next(rows, None) is None
    print("reverse index 0/247 bytes off, 248/249 on, exact spans")


def protocol_cases():
    yield b"cases\n4\na\nxx", b"E:short:2\n"
    yield b"frames\n3\n2\nfind\na\naa", b"E:short:2\n"
    yield b"frames\n3\n4\n", b"E:cut:4\n"
    yield b"frames\n32769\n", b"E:frame:32768\n"
    yield b"cases\n1!\n", b"E:size:1\n"
    yield b"template\na\n" + b"x" * 257 + b"\n", b"E:field:256\n"
    yield b"find\na", b"E:header:1\n"
    yield b"cases\n5\n.\n" + b"\xffaaaa0\nx\n\n", b"E:ascii:0\nC:0\n"


def forest(ir, engine, root, data, width=1):
    return invoke([COMPILER, "run", ir, "--engine", engine, "--grant", "input",
                   "--grant", "out", "--grant", f"threads={width}",
                   "--grant", f"root={root}"], data).stdout


def populate(root, files):
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if data is None:
            path.symlink_to("missing")
        else:
            path.write_bytes(data)


def tree_answer(pattern, files):
    rows = []
    for name, log in sorted(files.items(), key=lambda kv: kv[0].encode()):
        spans, selected = grep(pattern, log)
        rows.append(b"F:%d:%s\n" % (len(name.encode()), name.encode()))
        for line in selected:
            rows.append(b"S:%d\n" % line)
            for n, start, end, data in spans:
                if n == line:
                    rows.append(b"M:%d:%d:%d:%d:%s\n" % (n, start, end, len(data), data))
        rows.append(b"C:%d\n" % len(selected))
    return b"".join(rows)


def directories():
    files = {"z/f": b"a\nb\nba", "a/a:\n": b"\0ab:\n", "a-": b"",
             "z/b": b"\n:a:\na", "x": b"aba", "a/f": b"a\n"}
    for pattern in (b"a.|b$", b"a*"):
        yield files, pattern, tree_answer(pattern, files)
    for files, error in [
            ({"bad": None}, b"entry:1"),
            ({"a/" * 9 + "f": b""}, b"depth:8"),
            ({"a/" + "b" * 255: b""}, b"path:256"),
            ({str(i): b"" for i in range(129)}, b"entries:128"),
            ({"big": b"a" * 262145}, b"bytes:262144")]:
        yield files, b"a", b"E:" + error + b"\n"


TIE = [(b"first", b"a.", b"X"), (b"second", b"ab", b"Y")]


def pattern_file(rules, limit=32, chunk=1024, mode=b"set"):
    return (b"%s\n%d\n%d\n%d\n" % (mode, limit, chunk, len(rules))
            + b"".join(b"%s\n%s\n%s\n" % rule for rule in rules))


def merge(candidates):
    cursor = 0
    for start, end, ident, data in sorted(candidates, key=lambda x: (x[0], -x[1], x[2])):
        if start >= cursor:
            yield start, end, ident, data
            cursor = end


def set_answer(files, rules, capture=False):
    rows = [b"N:%d:%d:%s\n" % (i, len(name), name)
            for i, (name, _, _) in enumerate(rules, 1)]
    for name, log in sorted(files.items()):
        references = [grep(pattern, log) for _, pattern, _ in rules]
        rows.append(b"F:%d:%s\n" % (len(name.encode()), name.encode()))
        for line in range(1, 1 + log.count(b"\n") + int(bool(log) and not log.endswith(b"\n"))):
            candidates = []
            for i, (hits, selected) in enumerate(references, 1):
                if line in selected:
                    rows.append(b"S:%d:%d\n" % (i, line))
                for n, start, end, data in hits:
                    if n == line:
                        rows.append(b"M:%d:%d:%d:%d:%d:%s\n" % (i, n, start, end, len(data), data))
                        if capture:
                            groups = capture_answer(rules[i - 1][1], data)
                            for g, pair in enumerate(groups, 1):
                                rows.append(b"G:%d:%d:%d:" % (i, start, g))
                                if pair is None:
                                    rows.append(b"-\n")
                                else:
                                    a, b = pair
                                    rows.append(b"%d:%d:%d:%s\n" % (start+a, start+b, b-a, data[a:b]))
                        candidates.append((start, end, i, data))
            for start, end, i, data in merge(candidates):
                replacement = rules[i - 1][2]
                if capture:
                    replacement = expand(replacement, data, capture_answer(rules[i - 1][1], data))
                rows.append(b"W:%d:%d:%d:%d:%s\n" % (i, start, end, len(replacement), replacement))
        for i, (hits, selected) in enumerate(references, 1):
            size = sum(len(data) for _, _, _, data in hits)
            rows.append(b"T:%d:%d:%d:%d\n" % (i, len(selected), len(hits), size))
    return b"".join(rows)


def decompositions(n, order, prefix=()):
    """All concatenations of one or two a's followed by optional a."""
    for width in order:
        if n >= width:
            yield from decompositions(n - width, order, prefix + (width,))
    if n <= 1:
        yield prefix, n


def capture_answer(pattern, data):
    # Return half-open local ranges, with None for an absent group.
    if b"(" not in pattern:
        return []
    n = len(data)
    if pattern == b"([a-z]+):([0-9]+)":
        colon = data.index(b":")
        return [(0, colon), (colon + 1, n)]
    if pattern in (b"((a|aa)*)(a?)", b"((aa|a)*)(a?)"):
        order = (1, 2) if pattern.startswith(b"((a|") else (2, 1)
        paths = list(decompositions(n, order))
        lengths, tail = paths[0]
        stop = n - tail
        return [(0, stop), (stop - lengths[-1], stop), (stop, n)]
    if pattern == b"((a)|(b))+":
        last = [data.rfind(letter) for letter in (b"a", b"b")]
        return [(n - 1, n)] + [None if i == -1 else (i, i + 1) for i in last]
    if pattern == b"(a)?()b":
        return [(0, 1) if n == 2 else None, (n - 1, n - 1)]
    if pattern == b"((a?)*)b":
        return [(0, n - 1), (n - 2, n - 1) if n > 1 else None]
    if pattern == b"((a)|(a))":
        return [(0, 1), (0, 1), None]
    if pattern == b"(a)" * 9:
        return [(i, i + 1) for i in range(9)]
    raise ValueError(pattern)


def capture_cases():
    pattern = b"([a-z]+):([0-9]+)"
    template = rb"\2<\1>"
    log = b"foo:123 bar:45\nhello:101\n"
    spans, _ = grep(pattern, log)
    sed = invoke(["sed", "-E", b"s/" + pattern + b"/" + template + b"/g"], log).stdout
    compare("sed nonempty", splice(log, spans, lambda d: d.split(b":")[1] + b"<" + d.split(b":")[0] + b">"), sed)
    paths = [b"((a|aa)*)(a?)", b"((aa|a)*)(a?)", b"((a)|(b))+", b"((a)|(a))"]
    for rules, data in [
            ([(b"pair", pattern, template)], log),
            ([(str(i).encode(), p, rb"\3|\2|\1:\0") for i, p in enumerate(paths)],
             b"".join(b"a" * n + b"\n" for n in range(1, 7)) + b"ba\nabb\nabab\naba"),
            ([(b"empty", b"(a)?()b", rb"\1\\\2"), (b"loop", b"((a?)*)b", rb"(\2)")],
             b"b\nab\naab\nbb"),
            ([(b"nine", b"(a)" * 9, rb"\9\1")], b"aaaaaaaaa")]:
        files = {"f": data}
        expected = set_answer(files, rules, capture=True)
        for cache, width, chunk in [(0, 1, 1), (1, 2, 2), (32, 2, 32)]:
            yield files, pattern_file(rules, cache, chunk, b"capture"), width, expected
    for pattern, template, err in [(b"(a)", rb"xx\2", b"reference:2"),
                                   (b"(a)" * 10, b"", b"groups:27"),
                                   (b"(ab)", b"\\", b"reference:0")]:
        rules = TIE + [(b"late", pattern, template)]
        yield {"f": b"ab\n"}, pattern_file(rules, mode=b"capture"), 2, b"E:" + err + b"\n"


def expand(template, data, groups):
    values = [data] + [b"" if pair is None else data[slice(*pair)] for pair in groups]
    result = bytearray()
    stream = iter(template)
    for b in stream:
        if b == 92:
            ref = next(stream)
            result.extend(b"\\" if ref == 92 else values[ref - 48])
        else:
            result.append(b)
    return bytes(result)


def rule_cases():
    # With one cache entry there are two slots. For a fixed frontier
    # all interior bytes hash to the same slot (the low bit is 'end').
    rules = TIE + [(str(i).encode(), p, b"[" + str(i).encode() + b"]")
                   for i, p in enumerate([b"a", b"abc", b"ab", b"b+", b"^$", b"a*",
                                          b"c", b"[ac]", b"z$", b"bbb", b"a.", b":", b"x", b"."])]
    files = {"nested/x": b"abca\nab\nac\nb\nabc\n\nabb\nbbb\nzz\nx:\nab", "other": b"", "z": b"a"}
    answer = set_answer(files, rules)
    for limit, chunk in ((0, 1), (1, 3), (32, 1024)):
        for width in (1, 2):
            yield files, pattern_file(rules, limit, chunk), width, answer
    for bad, error in [([], b"rules:0"), (rules + [rules[0]], b"rules:17"),
                       ([rules[0]] * 2, b"name:2")]:
        yield files, pattern_file(bad), 1, b"E:" + error + b"\n"


def tie_mutant():
    source = BUILD / "last-rule"
    source.mkdir(exist_ok=True)
    for path in HERE.glob("*.vva"):
        shutil.copyfile(path, source / path.name)
    winner = source / "winners.vva"
    good = winner.read_text()
    assert good.count("a.id < b.id") == 1
    winner.write_text(good.replace("a.id < b.id", "a.id > b.id"))
    return emit(source, "last", "forest.vva")


def tie_checks(ir, bad, engine):
    for log in (b"ab\n", b"ac\n"):
        files = {"f": log}
        want = set_answer(files, TIE)
        with tempfile.TemporaryDirectory(dir=BUILD) as work:
            populate(Path(work), files)
            data = pattern_file(TIE)
            compare("correct tie", forest(ir, engine, work, data), want)
            actual = forest(bad, engine, work, data)
        if log == b"ab\n":
            assert actual != want and b"W:1:0:2:1:X\n" in want
            compare("exact tie mutation", actual, want.replace(b"W:1:0:2:1:X", b"W:2:0:2:1:Y"))
        else:
            compare("uncontested", actual, want)
    print("ab winner 1/X, mutant 2/Y rejected, ac both 1/X")


def authority(engine):
    control = BUILD / "authority"
    control.mkdir(exist_ok=True)
    for name in ("collector.vva", "winners.vva"):
        shutil.copyfile(HERE / name, control / name)
    twin = (HERE / "authority.vva").read_text()
    path = control / "main.vva"
    path.write_text(twin)
    ir = emit(control, "memory")
    invoke([COMPILER, "run", ir, "--engine", engine, "--grant", "out"])
    action = "self.memory.push(item)"
    assert twin.count(action) == 1
    path.write_text(twin.replace(action, "helper(&mut self.out, item.bytes); " + action))
    refusal = invoke([COMPILER, "check", path], codes=(1,)).stderr
    assert all(word in refusal for word in (b"E_AUTHORITY", b"collector.vva:10:5", b"call path:", b"push", b" -> helper -> stdout_write")), refusal
    print("memory sink passed, writer refused", refusal.splitlines()[0].decode())


PEER = "f80a831ffd84ffffd2f04de14cd9644b58bacb57"


def editor():
    source = "examples/programs/piecetext"
    # Keep the entry path fixed across engines, but repopulate from the
    # pinned object each time and bind the IR key to the extracted bytes.
    work = BUILD / ("peer-" + PEER)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir()
    archive = invoke(["git", "archive", PEER, source, "LICENSE", "NOTICE"]).stdout
    invoke(["tar", "-xf", "-", "-C", work], archive)
    return emit(work / source, "piece")


def xhex(data):
    return b"x" + data.hex().encode()


def piece_answer(log, rules, name="source.txt"):
    hits = []
    for i, (_, pattern, replacement) in enumerate(rules, 1):
        for _, start, end, data in grep(pattern, log)[0]:
            groups = capture_answer(pattern, data)
            hits.append((start, end, i, expand(replacement, data, groups)))
    script = name.encode() + b"\n"
    result = b""
    cursor = 0
    for start, end, i, text in merge(hits):
        if not cursor:
            script += b"batch"
        script += b" %d %d %s" % (start, end, xhex(text))
        result += log[cursor:start] + text
        cursor = end
    if cursor:
        script += b"\n"
    return script, result + log[cursor:], cursor != 0


def apply_editor(ir, engine, root, data, original, saved, changed, name="source.txt"):
    with tempfile.TemporaryDirectory(dir=BUILD) as dest:
        commands = data + b"export\nsave edited\n"
        expected = b"ok %d\n" % len(saved) if changed else b""
        expected += b"ok %s\nok %d\n" % (xhex(saved), len(saved))
        if changed:
            commands += b"undo\nexport\n"
            expected += b"ok 0\nok %s\n" % xhex(original)
        actual = invoke([COMPILER, "run", ir, "--engine", engine, "--grant", "input",
                         "--grant", "out", "--grant", f"source={root}", "--grant", f"dest={dest}"],
                        commands).stdout
        compare("editor replies", actual, expected)
        compare("editor saved", (Path(dest) / "edited").read_bytes(), saved)
        compare("unchanged input", (Path(root) / name).read_bytes(), original)


def peer_cases():
    yield b"ab\n", TIE, None, True
    yield b"ac\n", TIE, None, True
    yield b"abab--ab\r\nab", [(b"x", b"ab", b"longer")], None, False
    yield b"xyyyx", [(b"empty", b"y+", b"")], None, False
    yield b"a:100 b:23\n", [(b"foo", b"([a-z]+):([0-9]+)", rb"\2|\1")], None, False
    yield b"none\n", TIE, None, False
    yield b"ab\nc\r\n", [(b"all", b".", b"x")], b"crlf:5", False
    yield b"ab\n\xff", TIE, b"ascii:3", False
    yield b"ab\n", [(b"bad", b"a", b"\xff")], b"replacement-ascii:0", False
    yield b"a" * 257, [(b"big", b"a", b"x" * 256)], b"result:65536", False
    yield b"a" * 1025, [(b"big", b"a+", rb"\0" * 128)], b"inserted:131072", False
    yield b"a" * 65537, TIE, b"bytes:65536", False


def peer_check(ir, bad, peer, engine, case):
    log, rules, error, mutate = case
    with tempfile.TemporaryDirectory(dir=BUILD) as work:
        populate(Path(work), {"source.txt": log})
        data = pattern_file(rules, 1, 2, b"piece\nsource.txt")
        script = forest(ir, engine, work, data, 2)
        if error is not None:
            compare("whole refusal", script, b"E:" + error + b"\n")
            return
        wanted, result, changed = piece_answer(log, rules)
        compare("peer script", script, wanted)
        apply_editor(peer, engine, work, script, log, result, changed)
        if mutate:
            wrong = forest(bad, engine, work, data, 2)
            if log == b"ab\n":
                assert wrong != wanted and result == b"X\n"
                compare("editor mutant", wrong, b"source.txt\nbatch 0 2 x59\n")
                apply_editor(peer, engine, work, wrong, log, b"Y\n", True)
            else:
                compare("editor uncontested", wrong, wanted)
                apply_editor(peer, engine, work, wrong, log, result, changed)


def filter_header(include, exclude, mode=b"filter"):
    def fields(items):
        return b"%d\n" % len(items) + b"".join(item + b"\n" for item in items)
    return mode + b"\n" + fields(include) + fields(exclude)


def filter_cases():
    files = {"a/one.log": b"ab", "a/old.log": b"b", "b/one.log": b"ac\n",
             "a/x.vva": b"ab\n", "a/b/x.log": b"ab", "q?": b"ab"}
    fixtures = [
        ([], [], list(files)),
        ([b"*.log", b"a/*"], [b"*old*", b"b/*"], ["a/one.log", "a/x.vva", "a/b/x.log"]),
        ([b"a/???.log"], [b"a/one.log"], ["a/old.log", "a/b/x.log"]),
        ([rb"q\?"], [], ["q?"]),
        ([], [b"*"], []),
        ([b"*"] * 16, [b"*.log"], ["q?", "a/x.vva"]),
    ]
    for include, exclude, names in fixtures:
        data = filter_header(include, exclude) + pattern_file(TIE).split(b"\n", 1)[1]
        selected = {name: files[name] for name in names}
        yield files, data, 2, set_answer(selected, TIE)
    data = filter_header([], [b"skip"]) + pattern_file(TIE).split(b"\n", 1)[1]
    yield {"skip": b"\xff" * 262145}, data, 1, set_answer({}, TIE)
    yield {"skip": None}, data, 1, b"E:entry:1\n"
    yield files, b"filter\n17\n", 1, b"E:globs:17\n"
    yield files, filter_header([b"a\\"], []), 1, b"E:glob:1\n"


def by_page(files, rules, start, count):
    keys = sorted(files)
    end = min(len(keys), start + count)
    page = {k: files[k] for k in keys[start:end]}
    rows = set_answer(page, rules, capture=True)
    header = set_answer({}, rules)
    return rows[len(header):] + b"P:%d:%d:%d\n" % (start, end, len(keys))


def read_exact(pipe, count):
    deadline = time.monotonic() + 90
    result = bytearray()
    while len(result) < count:
        if not select.select([pipe], [], [], max(0, deadline - time.monotonic()))[0]:
            raise AssertionError(("missing page", count, len(result)))
        data = os.read(pipe.fileno(), count - len(result))
        if not data:
            raise AssertionError(("short page", count, bytes(result)))
        result.extend(data)
    return bytes(result)


def held_pages(ir, engine, width):
    files = {"a": b"ab\n", "b": b"", "sub/n": b"ab\nac", "z": b"no match"}
    header = filter_header([], [b"ignore"], b"pages") + pattern_file(TIE, 1, width).split(b"\n", 1)[1]
    with tempfile.TemporaryDirectory(dir=BUILD) as work:
        root = Path(work)
        populate(root, dict(files, ignore=b"ab"))
        command = [COMPILER, "run", ir, "--engine", engine, "--grant", "input",
                   "--grant", "out", "--grant", f"threads={width}", "--grant", f"root={work}"]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=dict(os.environ, LC_ALL="C")) as proc:
            try:
                proc.stdin.write(header + b"0\n1\n")
                proc.stdin.flush()
                first = set_answer({}, TIE) + b"H:4\n" + by_page(files, TIE, 0, 1)
                compare("first page", read_exact(proc.stdout, len(first)), first)
                # Replace directory entries. Never write to an original inode.
                (root / "later").write_bytes(b"changed\n")
                (root / "later").replace(root / "sub/n")
                (root / "a").unlink()
                (root / "new").write_bytes(b"ac")
                requests = [(1, 2), (3, 1), (4, 1), (1, 2), (0, 128)]
                data = b"".join(b"%d\n%d\n" % request for request in requests) + b"\n"
                expected = b"".join(by_page(files, TIE, *request) for request in requests)
                remaining, err = proc.communicate(data, timeout=90)
                assert proc.returncode == 0, (proc.returncode, err)
                compare(("held pages", width), remaining, expected)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()


def page_errors():
    header = filter_header([], [], b"pages") + pattern_file(TIE).split(b"\n", 1)[1]
    names = set_answer({}, TIE) + b"H:0\n"
    for request, result in [(b"1\n1\n", b"E:position:1\n"), (b"0\n0\n", b"E:page:0\n"),
                            (b"0\n129\n", b"E:page:129\n"), (b"0\n1\n\n", b"P:0:0:0\n")]:
        yield {}, header + request, 1, names + result


def bundle_cases():
    files = {"a/source.txt": b"ab\n", "b/source.txt": b"ac abab",
             "a-\n/other.txt": b"none", "drop": b"\xff"}
    rules = TIE + [(b"pair", b"([a-z]+):([0-9]+)", rb"\2\1")]
    files["c/d\u00e9tail.txt"] = b"log:23\n"
    for width, cache, chunk in [(1, 0, 1), (2, 1, 3)]:
        yield files, [b"drop"], rules, width, cache, chunk, None
    yield files, [b"*"], rules, 2, 32, 1, None
    yield {"a": b"ab", "z": b"ac\r\n"}, [], [(b"all", b".", b"X")], 2, 1, 2, b"crlf:3"
    yield {"a": b"ab", "z\n": b""}, [], TIE, 1, 0, 2, b"basename:1"
    yield {"a": b"ab", "z": b"x" * 65537}, [], TIE, 1, 0, 2, b"bytes:65536"


def bundle_check(ir, peer, engine, case):
    files, exclude, rules, width, cache, chunk, error = case
    request = filter_header([], exclude, b"bundle") + pattern_file(rules, cache, chunk).split(b"\n", 1)[1]
    with tempfile.TemporaryDirectory(dir=BUILD) as work:
        root = Path(work)
        populate(root, files)
        result = forest(ir, engine, root, request, width)
        if error:
            path = sorted(files)[-1].encode()
            prefix = b"E:file:2:%d:%s:" % (len(path), path)
            compare("late bundle failure", result, prefix + error + b"\n")
            return
        paths = [] if b"*" in exclude else sorted(p for p in files if p.encode() not in exclude)
        packets = []
        total = 0
        for path in paths:
            name = Path(path).name
            script, saved, changed = piece_answer(files[path], rules, name)
            header = b"B:%d:%d:%s" % (len(path.encode()), len(script), path.encode())
            packets.append((header, path, script, saved, changed))
            total += len(script)
        listing = b"L:%d:%d\n" % (len(paths), total)
        compare("bundle frames", result, listing + b"".join(h + s for h, _, s, _, _ in packets))
        cursor = len(listing)
        for header, path, script, saved, changed in packets:
            cursor += len(header)
            actual = result[cursor:cursor + len(script)]
            cursor += len(script)
            apply_editor(peer, engine, (root / path).parent, actual, files[path],
                         saved, changed, Path(path).name)


def blob(data):
    return b"%d\n" % len(data) + data


def spec_for(rules, include=(), exclude=(), chunk=2):
    return (filter_header(include, exclude).split(b"\n", 1)[1]
            + pattern_file(rules, chunk=chunk).split(b"\n", 1)[1])


def identity(spec, files):
    return blob(spec) + b"".join(blob(k.encode()) + blob(v) for k, v in sorted(files.items()))


def tickets(ir, engine):
    files = {"a\n": b"ab\x00", "x/y": b"ac\n", "z": b"abc"}
    spec = spec_for(TIE)

    with tempfile.TemporaryDirectory(dir=BUILD) as work:
        root = Path(work)
        populate(root, files)

        def page(token, config=spec):
            return forest(ir, engine, root, b"ticket\n2\n" + blob(config) + blob(token))

        token = b""
        for start in (0, 2, 3):
            result = page(token)
            index = min(start + 2, 3)
            expected = b"SG1\n%d\n" % index + identity(spec, files)
            rows = by_page(files, TIE, start, 2)
            compare("ticket", result, rows + b"K:" + blob(expected))
            token = result[-len(expected):]
            if start == 0:
                saved = token
        for path in files:
            (root / path).write_bytes(b"x" * len(files[path]))
            compare("changed bytes", page(saved), b"E:stale:2\n")
            populate(root, files)
        compare("changed rule", page(saved, spec.replace(b"X", b"Q")), b"E:stale:2\n")
        compare("truncated", page(saved[:-1]), b"E:stale:2\n")
        (root / "z").rename(root / "w")
        compare("renamed", page(saved), b"E:stale:2\n")


def walk_answer(files, pattern):
    answer = []
    for name, data in sorted(files.items()):
        answer.append(b"F:%d:%s\n" % (len(name.encode()), name.encode()))
        for line, a, b, hit in grep(pattern, data)[0]:
            answer.append(b"M:%d:%d:%d\n" % (line, a, b))
            for i, span in enumerate(capture_answer(pattern, hit), 1):
                if span is not None:
                    answer.append(b"G:%d:%d:%d\n" % (i, a + span[0], a + span[1]))
    return b"".join(answer)


def slices_of_work(ir, engine):
    with tempfile.TemporaryDirectory(dir=BUILD) as work:
        root = Path(work)
        run = lambda data: forest(ir, engine, root, data)
        files = {"a": b"a"*48 + b"\naaaab abaab", "z": b"b\naaaab"}
        populate(root, files)
        for pattern in (b"a+b", b"((a|aa)*)(a?)", b"((aa|a)*)(a?)"):
            if pattern != b"a+b":
                files["a"] = b"aaaaaaaa\naaaab abaab"
                populate(root, files)
            request = b"walk\n" + pattern + b"\n"
            full = run(request + b"99999\n")
            rows, count = full.rsplit(b"D:", 1)
            compare("nonempty capture order", rows, walk_answer(files, pattern))
            if pattern == b"a+b":
                # 48 + ... + 2 probes on the first line alone.
                assert int(count) > sum(range(2, 49))
            for budget in ((7, 41) if pattern == b"a+b" else (1, 7)):
                data = request + (b"%d\n" % budget) * (int(count)//budget + 1)
                parts = run(data).splitlines(keepends=True)
                stops = [row for row in parts if row.startswith(b"P:")]
                assert stops[0] == b"P:0:1:0:%d:%d\n" % (budget, budget)
                assert [int(x.split(b":")[-1]) for x in stops] == list(range(budget, int(count), budget))
                compare("resumed", b"".join(x for x in parts if not x.startswith(b"P:")), full)
        compare("zero allowance", run(b"walk\na\n0\n"), b"E:work:0\n")
        command = [COMPILER, "run", ir, "--engine", engine, "--grant", "input",
                   "--grant", "out", "--grant", "threads=1", "--grant", f"root={work}"]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            try:
                proc.stdin.write(b"walk\na+b\n7\n")
                proc.stdin.flush()
                expected = b"F:1:a\nP:0:1:0:7:7\n"
                compare("pause", read_exact(proc.stdout, len(expected)), expected)
                (root / "z").write_bytes(b"c\naaaab")
                tail, _ = proc.communicate(b"9999\n", timeout=90)
                assert proc.returncode == 0
                compare("late change", tail, b"E:stale:7\n")
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()


def window_row(i, start, end, data, base=0):
    capture = data[start:end]
    context = data[max(0, start-1):end+1]
    return b"R:%d:%d:%d:%d:%d:" % (i, base+start, base+end, len(capture), len(context)) + capture + context + b"\n"


def window_checks(ir, engine):
    source = BUILD / "reset"
    source.mkdir(exist_ok=True)
    for path in HERE.glob("*.vva"):
        shutil.copyfile(path, source / path.name)
    runner = source / "stride.vva"
    good = runner.read_text()
    step = "let byte = text.part(self.pos)[0];"
    assert good.count(step) == 1
    runner.write_text(good.replace(step, """if text.seam(self.pos) {
                    self.closure.start(m, false, false, &mut self.current);
                }
                """ + step))
    reset = emit(source, "reset", "forest.vva")
    with tempfile.TemporaryDirectory(dir=BUILD) as work:
        root = Path(work)
        populate(root, {"f": b"abc"})
        header = b"F:1:f\n"
        expected = header + window_row(0, 0, 3, b"abc")
        for width in (0, 2, 3):
            data = b"windows\n%d\nabc\n" % width
            compare("carry", forest(ir, engine, work, data), expected)
            wrong = forest(reset, engine, work, data)
            compare("reset at seam", wrong, header if width == 2 else expected)
            assert (wrong != expected) == (width == 2)
        print("abc [0,3) across ab|c, mutant absent, contiguous both [0,3)")
        row = b".abc!"
        populate(root, {"f": b"xyz\n" + row})
        wanted = header + b"".join(window_row(i, a, b, row, 4)
                                   for i, a, b in [(0, 1, 4), (1, 1, 3), (2, 3, 4)])
        for width in (0, 1, 2, 4, 16384):
            data = b"windows\n%d\n(ab)(c)\n" % width
            compare("borrowed context", forest(ir, engine, root, data), wanted)
        compare("chunk limit", forest(ir, engine, root, b"windows\n16385\n"), b"E:chunk:16385\n")


def merged_context(ir, engine):
    files = {"a": b"X\n1\n2\nX\n4\n5\n6\nX\nX\n9\n10\n11\n12\nX",
             "b": b"X\n\nX\n\n\x00\n", "empty": b"", "z/one": b"none"}
    with tempfile.TemporaryDirectory(dir=BUILD) as work:
        populate(Path(work), files)
        for before, after, pattern in [(1, 1, b"X"), (2, 0, b"^X"), (0, 3, b"X"),
                                       (0, 0, b"X"), (1024, 1, b"^$"), (1, 2, b".*")]:
            rows = []
            for path, data in sorted(files.items()):
                rows.append(b"F:%d:%s\n" % (len(path), path.encode()))
                rows.append(invoke(["grep", "-aEn", "-B", str(before), "-A", str(after),
                                    "-e", pattern], data, (0, 1)).stdout)
            request = b"context\n%d\n%d\n%s\n" % (before, after, pattern)
            compare("line context", forest(ir, engine, work, request), b"".join(rows))
        compare("context bound", forest(ir, engine, work, b"context\n0\n1025\n"), b"E:context:1025\n")


def policy_checks(ir, engine):
    files = {"a/b.log": b"ab", "a/c.log": b"ac\n", "a-": b"a",
             "other": b"none", "deep/x/b.log": b"ab\n", "b.log": b"ab"}
    filters = [([b"*.log", b"a-"], [b"a/b.log", b"b.log"]),
               ([b"a/b.log", b"*/b.log", b"b.log", b"a/c.log"], [b"deep/*"])]
    enabled = {"a-": [1], "a/b.log": [2], "a/c.log": [1, 2],
               "b.log": [2], "deep/x/b.log": [1]}
    request = b"policy\n2\n" + b"".join(filter_header(a, b).split(b"\n", 1)[1] for a, b in filters)
    request += pattern_file(TIE).split(b"\n", 1)[1]
    expected = []
    for key, ids in sorted(enabled.items()):
        expected.append(b"F:%d:%s\n" % (len(key), key.encode()))
        for index in ids:
            expected.append(b"I:%d\n" % index)
            spans, selected = grep(TIE[index-1][1], files[key])
            for line in selected:
                expected.append(b"S:%d\n" % line)
                for number, a, b, hit in spans:
                    if number == line:
                        expected.append(b"M:%d:%d:%d:%d:%s\n" % (line, a, b, len(hit), hit))
            expected.append(b"C:%d\n" % len(selected))
    with tempfile.TemporaryDirectory(dir=BUILD) as work:
        populate(Path(work), files)
        compare("policy", forest(ir, engine, work, request), b"".join(expected))
        compare("too many", forest(ir, engine, work, b"policy\n17\n"), b"E:policies:17\n")
        spec = spec_for(TIE, [b"*"])
        token = b"SG1\n1\n" + identity(spec, files)
        result = forest(ir, engine, work, b"ticket\n1\n" + blob(spec) + blob(b""))
        assert result.endswith(b"K:" + blob(token))
        for changed in (spec_for(TIE), spec_for(TIE, [b"*.log"])):
            data = b"ticket\n1\n" + blob(changed) + blob(token)
            compare("policy identity", forest(ir, engine, work, data), b"E:stale:1\n")


def paired_answer(files, rules):
    out = []
    for name, data in sorted(files.items()):
        out.append(b"F:%d:%s\n" % (len(name.encode()), name.encode()))
        hits = [(a, b, i, hit) for i, (_, pattern, _) in enumerate(rules, 1)
                for _, a, b, hit in grep(pattern, data)[0]]
        for a, b, i, _ in merge(hits):
            out.append(b"W:%d:%d:%d\n" % (i, a, b))
        script, _, _ = piece_answer(data, rules, Path(name).name)
        out.append(b"B:" + blob(script))
    return b"".join(out)


def file_pairs(ir, engine):
    files = {"a/x": b"ac ab ab", "a-": b"a:23 ab\n", "z": b"no"}
    rules = TIE + [(b"key", b"([a-z]+):([0-9]+)", rb"\2<\1>")]
    only = [(b"one", b"a", b"long")]
    boundary = {"a": b"a", "b": b"a\n" + b"x"*20 + b"a"}
    for inputs, patterns, work, wanted in [
            (files, rules, 4096, paired_answer(files, rules)),
            (boundary, only, 22, paired_answer(boundary, only)),
            (boundary, only, 21, b"E:work-file:2\n"),
            (boundary, only, 0, b"E:work-file:1\n")]:
        with tempfile.TemporaryDirectory(dir=BUILD) as root:
            populate(Path(root), inputs)
            request = b"%d\n" % work + spec_for(patterns)
            for mode, width in [(b"serial", 1), (b"pairs", 1), (b"pairs", 2)]:
                actual = forest(ir, engine, root, mode + b"\n" + request, width)
                compare((mode, width, work), actual, wanted)


def long_records(ir, engine):
    with tempfile.TemporaryDirectory(dir=BUILD) as root:
        files = Path(root)
        header = b"F:1:f\n"
        for size, mode, limit, accepted in [(16384, b"windows", 0, True),
                                            (16385, b"windows", 0, False),
                                            (16385, b"long", 16385, True),
                                            (16386, b"long", 16385, False)]:
            row = b"x"*(size-3) + b"abc"
            populate(files, {"f": row})
            request = mode + b"\n1024\n" + (b"%d\n" % limit if limit else b"") + b"(abc)$\n"
            expected = header
            if accepted:
                if limit:
                    expected += b"L:0:%d\n" % size
                expected += b"".join(window_row(i, size-3, size, row) for i in (0, 1))
            else:
                expected += b"E:line:%d\n" % (limit or 16384)
            compare("long boundary", forest(ir, engine, root, request), expected)
        populate(files, {"f": b"ab\n\nabc\n\n"})
        rows = b"L:0:2\nL:3:3\nL:4:7\n" + window_row(0, 0, 3, b"abc", 4) + b"L:8:8\n"
        compare("delimiters", forest(ir, engine, root, b"long\n2\n262144\n^abc$\n"), header+rows)
        compare("limit", forest(ir, engine, root, b"long\n2\n262145\n"), b"E:record-limit:262145\n")


def nul_records(ir, engine):
    samples = {"a\nfile": b"\0ab\nab\0\0a\nab\0tailab", "other": b"ab\0", "empty": b""}
    expected = []
    for name, data in sorted(samples.items()):
        expected.append(b"F:" + name.encode() + b"\0")
        offset = 0
        spans = []
        for record in data.split(b"\0"):
            if offset == len(data):
                break
            expected.append(b"L:%d:%d\n" % (offset, offset + len(record)))
            pos = 0
            while (start := record.find(b"ab", pos)) != -1:
                pos = start + 2
                expected.append(window_row(0, start, pos, record, offset))
                spans.append(b"%d:ab\0" % (offset + start))
            offset += len(record) + 1
        compare("grep -az", invoke(["grep", "-azbo", "-e", "ab"], data, (0, 1)).stdout, b"".join(spans))
    with tempfile.TemporaryDirectory(dir=BUILD) as root:
        populate(Path(root), samples)
        for width in (0, 2):
            request = b"nul\n%d\n6\nab\n" % width
            compare("nul", forest(ir, engine, root, request), b"".join(expected))
        prefix = b"F:a\nfile\0L:0:0\n"
        compare("nul bound", forest(ir, engine, root, b"nul\n1\n4\nab\n"), prefix+b"E:line:5\n")


def checkpoints(_, engine):
    ir = emit(HERE, "checkpoint", "checkpoint.vva")
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        base = Path(tmp)
        root, config, state = [base / name for name in ("root", "config", "state")]
        for path in (root, config, state):
            path.mkdir()
        files = {"a": b"ab\nba\n", "b": b"a"}
        populate(root, files)
        spec = b"a\n"
        populate(config, {"pattern": spec})
        command = [COMPILER, "run", ir, "--engine", engine, "--grant", "input", "--grant", "out",
                   "--grant", f"root={root}", "--grant", f"state={state}", "--grant", f"config={config}"]

        def run(generation, count=1):
            return invoke(command, b"%d\n%d\n0\n" % (generation, count)).stdout

        key = identity(spec, files)
        messages = [b"M:0:0:1\n", b"M:0:4:5\n", b"M:1:0:1\n"]
        positions = [(0, 3, 2), (1, 0, 4), (2, 0, 5)]

        def image(n):
            file, offset, work = positions[n-1]
            return (b"SG2\n%d\n%d\n%d\n0\n%d\n" % (n, file, offset, work)
                    + blob(key) + blob(messages[n-1]))

        def reply(n):
            return b"C:%d:%d:%d:%d\n" % ((n,) + positions[n-1]) + messages[n-1]

        live = state / "scan"
        compare("first checkpoint", run(0), reply(1))
        compare("exact state", live.read_bytes(), image(1))
        for path, original in [(root / "a", files["a"]), (config / "pattern", spec)]:
            (base / "changed").write_bytes(b"b" + original[1:])
            (base / "changed").replace(path)
            compare("stale input", run(1), b"E:stale:1\n")
            compare("unchanged checkpoint", live.read_bytes(), image(1))
            path.write_bytes(original)
        compare("stale writer", run(0), b"E:generation:1\n")
        compare("next file", run(1), reply(2))
        compare("last unterminated", run(2), reply(3))
        compare("eof", run(3), b"C:3:2:0:5\n")

        phases = [b"locked\n", b"written\n", b"synced\n", b"renamed\n", b"committed\n"]
        for stop in range(len(phases)):
            live.write_bytes(image(1))
            with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
                try:
                    proc.stdin.write(b"1\n1\n1\n")
                    for index, phase in enumerate(phases[:stop+1]):
                        proc.stdin.flush()
                        compare("barrier", read_exact(proc.stdout, len(phase)), phase)
                        if index == 0 and stop == 0:
                            compare("second writer", run(1), b"E:busy:0\n")
                        if index < stop:
                            proc.stdin.write(b"go\n")
                    if stop in (1, 2):
                        compare("pending image", (state / "pending").read_bytes(), image(2))
                finally:
                    if proc.poll() is None:
                        proc.kill()
                    proc.wait(timeout=30)
            visible = 1 if stop < 3 else 2
            compare("restart image", live.read_bytes(), image(visible))
            compare("restart reply", run(visible, 0), reply(visible))
            compare("resume", run(visible), reply(visible+1))

            # Independent loss model starts from a durable old image.
            # Unsynced pending data and its directory entry disappear.
            # Between rename and directory sync consider both names durable in turn.
            recovered = [1] if stop < 3 else ([1, 2] if stop == 3 else [2])
            for version in recovered:
                (state / "pending").unlink(missing_ok=True)
                live.write_bytes(image(version))
                compare("loss model", run(version), reply(version+1))
                compare("loss model state", live.read_bytes(), image(version+1))


def review_fields(spec, versions):
    return blob(spec) + b"%d\n" % len(versions) + b"".join(b"%d\n" % v for v in versions)


def review_bytes(files, rules, spec, versions):
    result = b"SG3\n" + blob(identity(spec, files)) + b"%d\n" % len(files)
    for version, (name, data) in zip(versions, sorted(files.items()), strict=True):
        hits = [(a, b, i, hit) for i, (_, pattern, _) in enumerate(rules, 1)
                for _, a, b, hit in grep(pattern, data)[0]]
        edits = list(merge(hits))
        result += blob(name.encode()) + b"%d\n%d\n" % (version, len(edits))
        frozen = bytearray(data)
        changes = []
        for a, b, i, hit in edits:
            assert data[a:b] == hit
            _, pattern, template = rules[i-1]
            text = expand(template, hit, capture_answer(pattern, hit))
            result += b"%d\n%d\n%d\n" % (i, a, b) + blob(hit) + blob(text)
            changes.append((a, b, text))
        for a, b, text in reversed(changes):
            frozen[a:b] = text
        compare("reverse splice", frozen, piece_answer(data, rules, Path(name).name)[1])
    return result


def reviews(ir, engine):
    files = {"a": b"ab\n", "dir/b": b"log:45 ab\nfoo:0", "z": b""}
    rules = TIE + [(b"key", b"([a-z]+):([0-9]+)", rb"\2<\1>")]
    versions = [0, 42, 7]
    spec = spec_for(rules)
    fields = review_fields(spec, versions)
    expected = review_bytes(files, rules, spec, versions)
    with tempfile.TemporaryDirectory(dir=BUILD) as root:
        populate(Path(root), files)
        run = lambda data: forest(ir, engine, root, data, 2)
        result = run(b"review\n" + fields)
        compare("review", result, b"V:" + blob(expected))
        supplied = result[2:]
        accept = b"accept\n" + fields
        compare("all accepted", run(accept + supplied), b"H\n" + paired_answer(files, rules))
        for changed in [supplied[:-1] + b"1", blob(expected.replace(b"45<log>", b"54<log>"))]:
            compare("altered plan", run(accept + changed), b"H\nE:plan-mismatch:0\n")
        compare("stale revision", run(b"accept\n" + review_fields(spec, [0, 43, 7]) + supplied),
                b"H\nE:plan-mismatch:0\n")
        compare("plan cap", run(accept + b"4194305\n"), b"H\nE:length:4194304\n")
        command = [COMPILER, "run", ir, "--engine", engine, "--grant", "input", "--grant", "out",
                   "--grant", "threads=2", "--grant", f"root={root}"]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            try:
                proc.stdin.write(accept)
                proc.stdin.flush()
                compare("review barrier", read_exact(proc.stdout, 2), b"H\n")
                changed = Path(root) / "next"
                changed.write_bytes(files["dir/b"].replace(b"45", b"46"))
                changed.replace(Path(root) / "dir/b")
                tail, _ = proc.communicate(supplied, timeout=90)
                assert proc.returncode == 0
                compare("no partial scripts", tail, b"E:stale:0\n")
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=30)


def editor_history(ir, engine):
    peer = editor()
    files = {"a/t": b"ab\r\nac\r\nab", "b/t": b"log:45 ab", "no": b"-",
             "seam": b"\rx\n"}
    rules = [(b"remove", b"x", b"")] + TIE + [(b"key", b"([a-z]+):([0-9]+)", rb"\2<\1>")]
    spec = spec_for(rules)
    versions = [0]*len(files)
    fields = review_fields(spec, versions)
    with tempfile.TemporaryDirectory(dir=BUILD) as work:
        root = Path(work)
        populate(root, files)
        run = lambda data: forest(ir, engine, root, data)
        offer = run(b"review\n" + fields)
        compare("fresh offer", offer, b"V:" + blob(review_bytes(files, rules, spec, versions)))
        stale = review_fields(spec, [0, 1, 0, 0])
        compare("nonzero base", run(b"apply\n"+stale+offer[2:]), b"E:revision:2\n")
        result = run(b"apply\n"+fields+offer[2:])
        assert result.startswith(b"H\n")
        result = result[2:]
        for name, original in sorted(files.items()):
            path = root / name
            script, changed, edited = piece_answer(original, rules, path.name)
            commands = b"export\n"
            replies = b"ok %s\n" % xhex(changed)
            if edited:
                commands += b"undo\nexport\nredo 1\nexport\n"
                replies = (b"ok %d\n" % len(changed) + replies + b"ok 0\nok %s\nok 1\n" % xhex(original) + replies)
            header = b"F:%d:%s\n" % (len(name), name.encode())
            assert result.startswith(header)
            result = result[len(header):]
            while result.startswith(b"W:"):
                result = result.split(b"\n", 1)[1]
            size, result = result.split(b"\n", 1)
            assert size == b"B:%d" % (len(script) + len(commands))
            n = int(size[2:])
            actual, result = result[:n], result[n:]
            compare("peer input", actual, script + commands)
            with tempfile.TemporaryDirectory(dir=BUILD) as dest:
                output = invoke([COMPILER, "run", peer, "--engine", engine, "--grant", "input",
                                 "--grant", "out", "--grant", f"source={path.parent}",
                                 "--grant", f"dest={dest}"], actual).stdout
                compare("peer undo and redo", output, replies)
                compare("unchanged source", path.read_bytes(), original)
        assert result == b""
        bad = spec_for([(b"all", b".", b"y")])
        compare("bisected CRLF", run(b"review\n"+review_fields(bad, versions)), b"E:crlf:3\n")


def reverse_pages(ir, engine):
    files = {"a": b"aaaa\naa", "d/b": b"aaa\naaaab"}
    with tempfile.TemporaryDirectory(dir=BUILD) as work:
        populate(Path(work), files)
        def run(index, stop, n, budget, pattern):
            data = b"reverse\n%d\n%d\n%d\n%d\n%s\n" % (index, stop, n, budget, pattern)
            return forest(ir, engine, work, data)
        for pattern in (b"aa", b"a+$", b"aa|a", b"nomatch"):
            rows = [(i, a, b) for i, path in enumerate(sorted(files))
                    for _, a, b, _ in grep(pattern, files[path])[0]]
            for stop, count in [(0, 1024), (2, 3), (6, 2), (9, 1), (9, 4)]:
                wanted = [r for r in rows if (r[0], r[2]) <= (1, stop)][-count:][::-1]
                result, steps = run(1, stop, count, 500, pattern).rsplit(b"D:", 1)
                compare("reverse cursor", result, b"".join(b"M:%d:%d:%d\n" % r for r in wanted))
                assert 0 <= int(steps) <= 500
        compare("last work", run(0, 4, 1, 4, b"a"), b"M:0:3:4\nD:4\n")
        compare("exhaustion", run(0, 4, 1, 3, b"a"), b"E:work:3\n")
        compare("count", run(1, 0, 1025, 1, b"a"), b"E:count:1025\n")
        compare("position", run(1, 10, 1, 1, b"a"), b"E:position:10\n")


def resumed_union(ir, engine):
    rules = TIE + [(b"duplicate", b"a.", b""), (b"late", b"b+", b""),
                   (b"long", b"ab+", b""), (b"nullable", b"a*", b"")]
    files = {"a": b"abbba\nab\n", "dir/b": b"ab baaabb", "z": b""}
    expected = []
    for name, data in sorted(files.items()):
        expected.append(b"F:%d:%s\n" % (len(name), name.encode()))
        hits = [(a, -b, i) for i, (_, pattern, _) in enumerate(rules, 1)
                for _, a, b, _ in grep(pattern, data)[0]]
        expected.extend(b"M:%d:%d:%d\n" % (i, a, -b) for a, b, i in sorted(hits))
    with tempfile.TemporaryDirectory(dir=BUILD) as work:
        populate(Path(work), files)
        request = b"union\n" + spec_for(rules)
        def run(data):
            return forest(ir, engine, work, request + data)
        full = run(b"10000\n")
        rows, count = full.rsplit(b"D:", 1)
        compare("ordered union", rows, b"".join(expected))
        for n in (3, 11, 31):
            result = run((b"%d\n" % n)*(int(count)//n+1)).splitlines(keepends=True)
            paused = [line.split(b":") for line in result if line.startswith(b"P:")]
            assert [int(p[-1]) for p in paused] == list(range(n, int(count), n))
            assert any(int(p[3]) > 1 for p in paused)
            compare("exact resumed union", b"".join(r for r in result if not r.startswith(b"P:")), full)
        compare("late zero", run(b"1\n0\n"), b"F:1:a\nP:0:1:1:0:1:1\nE:work:0\n")


def restart_frontier(_, engine):
    ir = emit(HERE, "checkpoint", "checkpoint.vva")
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        root, config, state = [Path(tmp)/n for n in ("root", "config", "state")]
        for folder in (root, config, state):
            folder.mkdir()
        populate(root, {"a": b"aaax\n", "z": b"aa"})
        cmd = [COMPILER, "run", ir, "--engine", engine, "--grant", "input", "--grant", "out",
               "--grant", f"root={root}", "--grant", f"state={state}", "--grant", f"config={config}"]

        def step(g, count):
            return invoke(cmd, b"%d\n%d\n2\n" % (g, count)).stdout

        live = state/"scan"
        for pattern in (b"((a|aa)*)(a?)", b"((aa|a)*)(a?)"):
            populate(config, {"pattern": pattern+b"\n"})
            full = step(0, 99)
            header, answer = full.split(b"\n", 1)
            wanted = b""
            for i, size in enumerate((3, 2)):
                wanted += b"M:%d:0:%d\n" % (i, size)
                for gid, (a, b) in enumerate(capture_answer(pattern, b"a"*size), 1):
                    wanted += b"G:%d:%d:%d\n" % (gid, a, b)
            compare("uninterrupted", answer, wanted)
            live.unlink()
            rows = b""
            work = int(header.split(b":")[-1])
            for g in range(work):
                page = step(g, 1)
                h, part = page.split(b"\n", 1)
                assert int(h.split(b":")[-1]) == g+1
                rows += part
                if g == 0:
                    old = live.read_bytes()
                    (root/"z").write_bytes(b"ab")
                    compare("later file", step(1, 1), b"E:stale:1\n")
                    (root/"z").write_bytes(b"aa")
                    for stop in (b"synced\n", b"renamed\n"):
                        live.write_bytes(old)
                        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
                            try:
                                proc.stdin.write(b"1\n1\n3\n")
                                for phase in (b"locked\n", b"written\n", b"synced\n", b"renamed\n"):
                                    proc.stdin.flush()
                                    compare("phase", read_exact(proc.stdout, len(phase)), phase)
                                    if phase == stop:
                                        break
                                    proc.stdin.write(b"go\n")
                            finally:
                                proc.kill()
                                proc.wait(timeout=30)
                        seen = 1 if stop == b"synced\n" else 2
                        compare("visible", step(seen, 0), b"C:%d:0:0:%d\n" % (seen, seen))
                        tail = step(seen, 99)
                        compare("resumed after kill", tail.split(b"\n", 1)[1], answer)
                        assert tail.split(b"\n", 1)[0].endswith(b":2:0:%d" % work)
                    live.write_bytes(old)
            compare("all pages", rows, answer)
            live.unlink()


def search(ir, engine, data, width=1):
    return execute(ir, engine, data, width)


def matches(rules, line):
    # Shared subset: one record, greedy atoms and captures, no competing
    # alternatives within a pattern. Empty matches advance by one byte.
    found = []
    for ident, (_, pattern, repl) in enumerate(rules, 1):
        pos = 0
        while pos <= len(line):
            hit = re.compile(pattern).search(line, pos)
            if not hit:
                break
            a, b = hit.span()
            found.append((a, -b, ident, hit, repl))
            pos = max(a+1, b)
    return sorted(found)


def priority(found):
    cursor = 0
    for item in found:
        a, neg, *_ = item
        if a >= cursor:
            yield item
            cursor = max(a+1, -neg)


def match_row(item):
    a, neg, ident, hit, repl = item
    row = b"M:%d:%d:%d\n" % (ident, a, -neg)
    for i, value in enumerate(hit.groups(), 1):
        if value is not None:
            row += b"G:%d:%d:%d:" % ((i,) + hit.span(i)) + blob(value)
    return row + b"R:" + blob(hit.expand(repl))


GROUP_TIE = [(b"left", b"(a)b", rb"<\1>"), (b"right", b"a(b)", rb"<\1>")]


def winning_pages(_, engine):
    ir = emit(HERE, "search", "search.vva")
    rules = GROUP_TIE + [(b"short", b"(a)", rb"\1"), (b"zero", b"()", b"!")]
    for data in (b"abxaba", b"", b"ab\x00ab"):
        hits = [match_row(item) for item in priority(matches(rules, data))]
        n = len(hits)
        requests = []
        expected = b""
        for rev, rows in enumerate((hits, hits[::-1])):
            for cut in range(n+1):
                for start, stop in [(0, cut), (cut, n)]:
                    requests.append(b"%d\n%d\n%d\n" % (rev, start, stop-start))
                    expected += b"".join(rows[start:stop]) + b"P:%d:%d\n" % (stop, n)
        frame = pattern_file(rules, mode=b"pages") + blob(data)
        compare("every cutoff", search(ir, engine, frame + b"%d\n" % len(requests)
                                        + b"".join(requests)), expected)
    scratch = BUILD / "lost-id"
    scratch.mkdir(exist_ok=True)
    for path in HERE.glob("*.vva"):
        shutil.copyfile(path, scratch/path.name)
    path = scratch/"search.vva"
    source = path.read_text()
    site = "let hit = hits[index];"
    assert source.count(site) == 1
    path.write_text(source.replace(site, "let mut hit = hits[index]; if skip > 0 { hit.id = plan.rules.len(); }"))
    mutant = emit(scratch, "lost-id", "search.vva")
    for rules in (GROUP_TIE, GROUP_TIE[:1]):
        data = b"abab"
        request = pattern_file(rules, mode=b"pages") + blob(data) + b"2\n0\n0\n1\n0\n1\n1\n"
        rows = matches(rules, data)
        first, last = map(match_row, priority(rows))
        prefix = first + b"P:1:2\n"
        want = prefix + last + b"P:2:2\n"
        compare("stored ID", search(ir, engine, request), want)
        wrong = search(mutant, engine, request)
        if len(rules) == 1:
            compare("single", wrong, want)
        else:
            compare("lost identity", wrong, prefix + match_row(rows[-1]) + b"P:2:2\n")
            assert wrong != want and b"<b>" in wrong and b"<a>" in last


def direct_records(_, engine):
    authority(engine)
    ir = emit(HERE, "main")
    data = b"a\x00b"
    framed_check(ir, engine, [ (frame(b"extract", b"a.b", data, i), data+b"\n")
                               for i in range(len(data)+1)])
    root = BUILD / "abstract"
    root.mkdir(exist_ok=True)
    for name in ("winners.vva", "authority.vva"):
        shutil.copyfile(HERE/name, root/name)
    text = (HERE/"collector.vva").read_text()
    assert text.count("    #[authority()]") == 1
    (root/"collector.vva").write_text(text.replace("    #[authority()]\n", ""))
    refusal = invoke([COMPILER, "check", root/"authority.vva"], codes=(1,)).stderr
    assert b"collector.vva:13:1: E_AUTHORITY" in refusal and b"abstract callee" in refusal, refusal


PIECE = "39e9c47352ddeb30a131479a9ec8779124b307f6"


def piece_root():
    work = BUILD / ("peer-" + PIECE)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir()
    source = "examples/programs/piecetext"
    data = invoke(["git", "archive", PIECE, source, "LICENSE", "NOTICE"]).stdout
    invoke(["tar", "-xf", "-", "-C", work], data)
    return work / source


def shared_selection(_, engine):
    root = piece_root()
    lib = HERE / "selection.vva"
    shutil.copyfile(lib, root/lib.name)
    compare("same library", (root/lib.name).read_bytes(), lib.read_bytes())
    modules = (root/"main.vva").read_text().split("pub fn main(")[0]
    (root/"adapter.vva").write_text(modules + (HERE/"peer"/"adapter.vva").read_text())
    other = emit(root, "adapter", "adapter.vva")
    ir = emit(HERE, "search", "search.vva")
    rules = [(b"pair", b"ab", b"X"), (b"first", b"a", b"A"), (b"second", b"b", b"B"),
             (b"empty", b"()", b"!"), (b"duplicate", b"()", b"?")]
    data = b"ababx"
    all_hits = matches(rules, data)
    wins = list(priority(all_hits))
    skipped = [x for x in all_hits if x not in wins]
    result = data
    for start, neg, _, hit, repl in reversed(wins):
        result = result[:start]+hit.expand(repl)+result[-neg:]
    expected = b"".join(tag+b":%d:%d:%d\n" % (i, a, -neg)
                        for tag, seq in [(b"W", wins), (b"S", skipped)]
                        for a, neg, i, _, _ in seq)
    compare("search winners", search(ir, engine, pattern_file(rules, mode=b"select")+blob(data)), expected)
    request = data + b"\n" + b"".join(b"%d edit %d %d %s\n" % (i, a, -neg, xhex(hit.expand(repl)))
                                    for a, neg, i, hit, repl in all_hits)
    actual = invoke([COMPILER, "run", other, "--engine", engine, "--grant", "input",
                     "--grant", "out"], request).stdout
    compare("editor winners and bytes", actual, expected+xhex(result))


def stored_priority(_, engine):
    ir = emit(HERE, "search", "search.vva")
    data = b"abab"
    req = pattern_file(GROUP_TIE, mode=b"rank") + blob(data)
    req += b"1\n*.log\n0\n0\n1\nold*\n5\na.log\nold.log\nx\nold\na.log\n"
    low = b"L:1:0:2\nL:1:2:4\n"
    high = b"H:2:0:2\nH:2:2:4\n"
    want = b"".join(x+b"D\n" for x in (low+high, low, high, b"", low+high))
    compare("interleaved owned priorities", search(ir, engine, req), want)


def held_iterators(_, engine):
    ir = emit(HERE, "search", "search.vva")
    for rules, data in [([(b"empty", b"()", b""), (b"byte", b"(a)", b"X")], b"za"),
                        (GROUP_TIE, b""), ([(b"empty", b"()", b"")], b"")]:
        rows = [b"M:%d:%d:%d\n" % (i, a, -neg)
                for a, neg, i, *_ in priority(matches(rules, data))]
        n = len(rows)+2
        expected = b"".join(a+b for a, b in zip(rows+[b"D\n"]*2, rows[::-1]+[b"D\n"]*2))
        request = pattern_file(rules, mode=b"scan")+blob(data)+b"%d\n" % (n*2)+b"0\n1\n"*n
        compare("stored cursors and repeated exhaustion", search(ir, engine, request), expected)


def documents(docs):
    return b"%d\n" % len(docs) + b"".join(b"%d\n%d\n" % (i, v)+blob(data) for i, v, data in docs)


def offer(rules, docs):
    spec = pattern_file(rules).split(b"\n", 1)[1]
    fields = blob(spec)+documents(docs)
    batch = b""
    for i, version, data in docs:
        hits = list(priority(matches(rules, data)))
        batch += b"B:%d:%d:%d\n" % (i, version, len(hits)) + b"".join(map(match_row, hits))
    token = b"SG5\n" + fields + blob(batch)
    return fields, token, batch


HEADS = [(1, 1, b"abx"), (2, 2, b"zab")]


def review_errors(_, engine):
    ir = emit(HERE, "search", "search.vva")
    fields, token, batch = offer(GROUP_TIE, HEADS)
    run = lambda request: search(ir, engine, request)
    compare("review", run(b"offer\n"+fields), b"V:"+blob(token))
    compare("exact", run(b"verify\n"+fields+blob(token)), batch)
    bad = GROUP_TIE + [(b"late", b"ab[", b"")]
    request = blob(pattern_file(bad).split(b"\n", 1)[1])+documents(HEADS)
    compare("third pattern", run(b"verify\n"+request+blob(token)), b"E:bracket:3:2\n")
    for at in (0, token.index(b"zab")+1, len(token)-1, len(token)):
        wrong = token[:at]+b"?"+token[at+1:]
        compare("checkpoint byte", run(b"verify\n"+fields+blob(wrong)), b"E:stale:0:%d\n" % at)
    compare("bad last document", run(b"verify\n"+fields[:-1]+b"\xff"+blob(token)), b"E:record:0:2\n")


def grouped_answer(rules, data):
    lines = data.split(b"\n")
    if not lines[-1]:
        lines.pop()
    hits = [list(priority(matches(rules, line))) for line in lines]
    covered = {j for i, group in enumerate(hits) if group
               for j in range(max(0, i-1), min(len(lines), i+2))}
    result = b""
    for _, run in itertools.groupby(enumerate(sorted(covered)), lambda pair: pair[0]-pair[1]):
        indices = [i for _, i in run]
        result += b"C:%d:%d\n" % (indices[0], indices[-1]+1)
        for i in indices:
            offset = sum(len(line)+1 for line in lines[:i])
            result += b"L:%d:%d:%d\n" % (i, offset, len(hits[i])) + lines[i]+b"\n"
            result += b"".join(map(match_row, hits[i]))
    return result


def shared_groups(_, engine):
    ir = emit(HERE, "search", "search.vva")
    rules = GROUP_TIE + [(b"one", b"(x+)", rb"\1")]
    header = pattern_file(rules, mode=b"groups")
    for data in (b"ab\n-\n-\n-\nabx\nxxab\n-\n-\n-\nab", b"", b"ab\n\nx", b"ab"):
        want = grouped_answer(rules, data)
        for width in (1, 2):
            compare(("seam", width), search(ir, engine, header+blob(data), width), want)
    scratch = BUILD/"overlap"
    scratch.mkdir(exist_ok=True)
    for path in HERE.glob("*.vva"):
        shutil.copyfile(path, scratch/path.name)
    path = scratch/"groups.vva"
    good = path.read_text()
    assert good.count("fill(text, rules, right)") == 1
    path.write_text(good.replace("fill(text, rules, right)", "fill(text, rules, left)"))
    refused = invoke([COMPILER, "check", scratch/"search.vva"], codes=(1,)).stderr
    assert b"groups.vva:27:27: E_BORROW left.* conflicts with exclusive borrow" in refused, refused
    if engine == "native":
        binary = BUILD/"observed"
        invoke([COMPILER, "build", ir, "-o", binary, "--grant", "input", "--grant", "out",
                "--grant", "threads=2"])
        data = (b"-"*8000+b"\n")*3+b"ab\nab\n"+(b"-"*8000+b"\n")*3
        want = grouped_answer(rules, data)
        with tempfile.TemporaryFile(dir=BUILD) as source, tempfile.TemporaryFile(dir=BUILD) as sink:
            source.write(header+blob(data))
            source.seek(0)
            with subprocess.Popen([binary], stdin=source, stdout=sink) as proc:
                deadline = time.monotonic()+40
                peak = 0
                try:
                    while proc.poll() is None:
                        if time.monotonic() >= deadline:
                            raise TimeoutError("observing native child")
                        peak = max(peak, len(os.listdir(f"/proc/{proc.pid}/task")))
                        time.sleep(0.0005)
                    assert proc.returncode == 0
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait(timeout=10)
            sink.seek(0)
            compare("observed scan", sink.read(), want)
            print("native child", proc.pid, "peak tasks", peak)
            assert peak >= 2, "no second task observed"


def sealed_review(_, engine):
    ir = emit(HERE, "search", "search.vva")
    fields, token, batch = offer(GROUP_TIE, HEADS)
    request = b"release\n"+fields+blob(token)
    compare("member", search(ir, engine, request+documents(HEADS)), batch)
    for version, data in [(3, b"zab"), (2, b"zax")]:
        fresh = [HEADS[0], (2, version, data)]
        compare("changed head", search(ir, engine, request+documents(fresh)), b"E:fresh:0:2\n")
    root = BUILD / "forge"
    root.mkdir(exist_ok=True)
    for path in HERE.glob("*.vva"):
        shutil.copyfile(path, root/path.name)
    path = root/"script.vva"
    twin = path.read_text()
    assert twin.count("    token.apply(") == 1
    fake = "    let token = Token { heads: vec![crate::proposal::Head { id: 1, version: 99, text: Vec::new() }], batch: Vec::new() };\n"
    path.write_text(twin.replace("    token.apply(", fake+"    token.apply("))
    refusal = invoke([COMPILER, "check", root/"search.vva"], codes=(1,)).stderr
    assert b"script.vva:6:17: E_SEAL only the defining unit" in refusal, refusal
    assert b"declared member of proposal::Token in script::release" in refusal, refusal


def span_contracts(_, engine):
    root = BUILD/"clauses"
    root.mkdir(exist_ok=True)
    path = root/"selection.vva"
    source = (HERE/path.name).read_text()
    path.write_text(source)
    for name in ("static.vva", "dynamic.vva"):
        shutil.copyfile(HERE/"controls"/name, root/name)
    fixed = root/"static.vva"
    refusal = invoke([COMPILER, "check", fixed], codes=(1,)).stderr
    assert b"static.vva:3:5: E_CONTRACT cannot prove precondition of `selection::width`: arg0 <= arg1" in refusal, refusal
    assert b"selection.vva:1:1)" in refusal, refusal
    fixed.write_text(fixed.read_text().replace("3, 2", "2, 3"))
    compare("ordered", invoke([COMPILER, "run", fixed, "--engine", engine]).stdout, b"1\n")

    def dynamic(pair, code=0):
        ir = emit(root, "width", "dynamic.vva")
        return invoke([COMPILER, "run", ir, "--engine", engine, "--grant", "input", "--grant", "out"],
                      bytes(pair), (code,))

    compare("real empty", dynamic((2, 2)).stdout, b"0\n")
    trap = dynamic((3, 2), 1)
    assert b"selection.vva:1: R0009 precondition failed" in trap.stderr and not trap.stdout, trap
    site = "    end - begin\n"
    assert source.count(site) == 1
    path.write_text(source.replace(site, "    if begin == end { 1 } else { end - begin }\n"))
    compare("positive width", dynamic((2, 3)).stdout, b"1\n")
    trap = dynamic((2, 2), 1)
    assert b"selection.vva:2: R0010 postcondition failed" in trap.stderr and not trap.stdout, trap
    ir = emit(HERE, "search", "search.vva")
    request = pattern_file([(b"empty", b"()", b"!")], mode=b"scan")+blob(b"")
    compare("empty hit", search(ir, engine, request+b"2\n0\n0\n"), b"M:1:0:0\nD\n")
    compare("ordinary error", search(ir, engine, request+b"1\n2\n"), b"E:direction:2\n")


def expected_multi(rules, docs, picks=None):
    script = b"multi"
    heads = []
    ordinal = 0
    for i, v, line in docs:
        edits = []
        new = b""
        pos = 0
        for a, neg, _, hit, repl in priority(matches(rules, line)):
            ordinal += 1
            if picks is None or ordinal in picks:
                insert = hit.expand(repl)
                edits.append(b" 0 %d 0 %d x" % (a, -neg) + insert.hex().encode())
                new += line[pos:a] + insert
                pos = -neg
        if edits:
            script += b" %d %d %d" % (i, v, len(edits)) + b"".join(edits)
            v += 1
        heads.append((i, v, new+line[pos:]))
    return script+b"\n", heads


def family(docs):
    def describe(i, v, text):
        parents = b"0" + b"".join(b",%d" % n for n in range(v))
        return b"%d %d %d " % (i, v, v) + parents + b" - x" + text.hex().encode()
    return b"ok " + b"|".join(describe(*doc) for doc in docs) + b"\n"


def editor_apply(engine, script, heads):
    peer = emit(piece_root(), "workspace")
    prefix = (b"workspace/1\nopen a\nopen b\ndo 1 0 edit 2 2 x78\n"
              b"do 2 0 edit 0 0 x61\ndo 2 1 edit 0 0 x7a\nfamily\n")
    before = b"ok 1\nok 2\nok 3\nok 2\nok 3\n" + family(HEADS)
    with tempfile.TemporaryDirectory(dir=BUILD) as name:
        root = Path(name)
        (root/"a").write_bytes(b"ab")
        (root/"b").write_bytes(b"b")
        dest = root/"dest"
        dest.mkdir()
        def apply(inject=b""):
            return invoke([COMPILER, "run", peer, "--engine", engine, "--grant", "input",
                           "--grant", "out", "--grant", "threads=1", "--grant", f"source={root}",
                           "--grant", f"dest={dest}"], prefix+inject+script+b"family\n").stdout
        compare("both revisions", apply(),
                before+b"ok %d\n" % sum(len(d) for _, _, d in heads) + family(heads))
        changed = family([HEADS[0], (2, 3, b"yab")])
        compare("second stale", apply(b"do 2 2 edit 0 1 x79\nfamily\n"),
                before+b"ok 3\n"+changed+b"err multi version 2\n"+changed)


def versioned_edits(_, engine):
    ir = emit(HERE, "search", "search.vva")
    fields, token, _ = offer(GROUP_TIE, HEADS)
    request = b"multi\n"+fields+blob(token)
    script = search(ir, engine, request+documents(HEADS))
    want, heads = expected_multi(GROUP_TIE, HEADS)
    compare("versioned script", script, want)
    compare("second changed", search(ir, engine, request+documents([HEADS[0], (2, 2, b"yab")])),
            b"E:fresh:0:2\n")
    editor_apply(engine, script, heads)


def reopen_batch(_, engine):
    ir = emit(HERE, "search", "search.vva")
    run = lambda request: search(ir, engine, request)
    fields, token, _ = offer(GROUP_TIE, HEADS)
    full = run(b"offer\n"+fields)
    compare("full", full, b"V:"+blob(token))
    prefix = offer(GROUP_TIE, HEADS[:1])[2]
    identity = b"SG6\n" + blob(b"SG5\n"+fields)
    checkpoint = identity + blob(prefix)
    paused = run(b"pause\n"+fields)
    compare("checkpoint with winning capture", paused, b"K:"+blob(checkpoint))
    # Separate processes. Only the emitted checkpoint crosses the boundary.
    compare("reopen", run(b"retry\n"+fields+paused[2:]), full)
    for rules, records in [(GROUP_TIE[::-1], HEADS), (GROUP_TIE, [HEADS[0], (2, 2, b"yab")])]:
        changed = offer(rules, records)[0]
        expected = b"SG6\n" + blob(b"SG5\n"+changed)
        at = next(i for i, pair in enumerate(zip(expected, identity)) if pair[0] != pair[1])
        compare("stale plan", run(b"retry\n"+changed+paused[2:]), b"E:stale:0:%d\n" % at)
    # A damaged private prefix can only produce an offer. Even byte-for-byte
    # matching fresh heads cannot promote it to an approved script.
    bad = checkpoint.replace(b"<a>", b"<b>")
    altered = run(b"retry\n"+fields+blob(bad))
    compare("reused prefix", altered, full.replace(b"<a>", b"<b>", 1))
    compare("recheck", run(b"multi\n"+fields+altered[2:]+documents(HEADS)),
            b"E:stale:0:%d\n" % (token.index(b"<a>")+1))


def pick_winners(_, engine):
    ir = emit(HERE, "search", "search.vva")
    rules = GROUP_TIE + [(b"empty", b"()", b"!")]
    fields, token, _ = offer(rules, HEADS)

    def picked(indices, fresh=HEADS):
        choices = b"%d\n" % len(indices) + b"".join(b"%d\n" % i for i in indices)
        return search(ir, engine, b"picked\n"+fields+choices+blob(token)+documents(fresh))

    # Winners are ab, empty, empty | empty, ab, empty. Dropping the first
    # winner never promotes the other capture or an empty tie at zero.
    for indices in ([1], [4, 6], [2, 5], [3, 4, 6]):
        script = picked(indices)
        want, heads = expected_multi(rules, HEADS, indices)
        compare(("picked", indices), script, want)
        if indices == [2, 5]:
            editor_apply(engine, script, heads)
    for indices, why in [([], b"picks:0:0"), ([0], b"order:0:0"), ([2, 2], b"order:0:2"),
                         ([5, 2], b"order:0:2"), ([1, 7], b"missing:0:7")]:
        compare("invalid subset", picked(indices), b"E:"+why+b"\n")
    compare("stale unpicked", picked([1], [HEADS[0], (2, 2, b"yab")]), b"E:fresh:0:2\n")


def approve_pages(_, engine):
    ir = emit(HERE, "search", "search.vva")
    run = lambda data: search(ir, engine, data)
    rules = GROUP_TIE + [(b"empty", b"()", b"!")]
    fields, token, _ = offer(rules, HEADS)
    checkpoint = run(b"pause\n"+fields)
    resumed = run(b"retry\n"+fields+checkpoint[2:])
    compare("reopened offer", resumed, b"V:"+blob(token))
    request = b"pagepick\n"+fields
    suffix = resumed[2:]+documents(HEADS)
    pages = b"1\n1\n2\n0\n1\n1\n"
    example = (HERE/"pagepick.txt").read_bytes()
    compare("demo request", example, request+pages+suffix)
    script = run(example)
    want, heads = expected_multi(rules, HEADS, [1, 2, 5])
    compare("reverse then forward", script, want)
    editor_apply(engine, script, heads)
    compare("zero then past end", run(request+b"0\n0\n0\n1\n2\n8\n"+suffix),
            expected_multi(rules, HEADS, [4])[0])
    compare("invalid last page", run(request+b"0\n0\n1\n1\n4\n1\n"+suffix), b"E:page:0:4\n")
    compare("all omitted", run(request+b"0\n3\n1\n1\n3\n0\n"+suffix), b"E:empty:0:0\n")


LATE = [(b"short", b"(a)b", rb"<\1>"), (b"long", b"a(b)c", rb"[\1]"),
        (b"last", b"Z", b"!")]


def enumerated(rules, text):
    # Independent search at every byte, including end of input. Apply each
    # expression's cursor before sorting across streams.
    candidates = []
    for i, (_, pattern, replacement) in enumerate(rules, 1):
        rx = re.compile(pattern)
        eligible = 0
        for start in range(len(text)+1):
            m = rx.match(text, start)
            if m and start >= eligible:
                candidates.append((start, -m.end(), i, m, replacement))
                eligible = max(start+1, m.end())
    return list(priority(sorted(candidates)))


def saved_search(ir, engine, rules, docs, cut):
    fields, token, _ = offer(rules, docs)
    for _, _, text in docs:
        compare("enumeration", list(map(match_row, enumerated(rules, text))),
                list(map(match_row, priority(matches(rules, text)))))
    saved = search(ir, engine, b"cut\n"+fields+b"%d\n" % cut)
    assert saved.startswith(b"K:") and saved.split(b"\n", 1)[1].startswith(b"SG7\n"), saved
    size, data = saved[2:].split(b"\n", 1)
    assert len(data) == int(size)
    return fields, saved[2:], b"V:"+blob(token)


def pending_union(_, engine):
    ir = emit(HERE, "search", "search.vva")
    scratch = BUILD/"lost-pending"
    scratch.mkdir(exist_ok=True)
    for path in HERE.glob("*.vva"):
        shutil.copyfile(path, scratch/path.name)
    module = scratch/"pending.vva"
    text = module.read_text()
    site = "if hit.id != 0 {"
    assert text.count(site) == 1
    module.write_text(text.replace(site, "if false {"))
    mutant = emit(scratch, "lost-pending", "search.vva")
    for line in (b"abxZ", b"abcZ"):
        docs = [(1, 0, line)]
        for program in (ir, mutant):
            fields, saved, want = saved_search(program, engine, LATE, docs, 2)
            got = search(program, engine, b"resume\n"+fields+saved)
            if program == mutant and line == b"abxZ":
                last = enumerated(LATE, line)[1]
                wrong = b"V:"+blob(b"SG5\n"+fields+blob(b"B:1:0:1\n"+match_row(last)))
                assert got != want and b"M:3:3:4\n" in got
                compare("missing completed ab", got, wrong)
            else:
                compare("late winner", got, want)
    for cut, line in [(0, b"x"), (1, b"aaX"), (3, b"abca"), (5, b"")]:
        fields, saved, want = saved_search(ir, engine, LATE+[(b"nullable", b"(a*)", rb"=\1")],
                                           [(4, 2, line)], cut)
        compare("nullable", search(ir, engine, b"resume\n"+fields+saved), want)


def recovered_pages(_, engine):
    ir = emit(HERE, "search", "search.vva")
    rules = LATE+[(b"tie", b"a(b)", b"wrong"), (b"empty", b"()", b"!")]
    for docs in [HEADS, [(1, 1, b"abcZ"), HEADS[1]]]:
        fields, saved, want = saved_search(ir, engine, rules, docs, 2)
        with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
            path = Path(tmp)/"continuation"
            path.write_bytes(saved)
            reloaded = path.read_bytes()
            args = fields+reloaded
            published = search(ir, engine, b"resume\n"+args)
            compare("recovered", published, want)
            rows = list(map(match_row, enumerated(rules, docs[0][2])))
            requests = []
            expected = b""
            for reverse, seq in enumerate((rows, rows[::-1])):
                for i in range(len(seq)+1):
                    requests.append(b"%d\n%d\n1\n" % (reverse, i))
                    expected += b"".join(seq[i:i+1])+b"P:%d:%d\n" % (min(i+1,len(seq)),len(seq))
            pages = b"%d\n" % len(requests)+b"".join(requests)
            compare("reopened pages", search(ir, engine, b"repage\n"+args+pages), expected)
            selection = b"1\n1\n2\n0\n1\n1\n"
            request = b"pagepick\n"+fields+selection+published[2:]
            script = search(ir, engine, request+documents(docs))
            want_script, heads = expected_multi(rules, docs, [1, 2, len(rows)+2])
            compare("selected bytes", script, want_script)
            if docs == HEADS:
                editor_apply(engine, script, heads)
            files = [Path(tmp)/name for name in ("first", "last")]
            for file, (_, _, text) in zip(files, docs):
                file.write_bytes(text)
            files[1].write_bytes(b"yab")
            fresh = [(i, v, file.read_bytes()) for file, (i, v, _) in zip(files, docs)]
            compare("stale after publication", search(ir, engine, request+documents(fresh)), b"E:fresh:0:2\n")
            compare("untouched first", files[0].read_bytes(), docs[0][2])
            changed = offer(rules, fresh)[0]
            at = (b"SG7\n"+blob(b"SG5\n"+fields)).index(b"zab")
            compare("stale at resume", search(ir, engine, b"resume\n"+changed+saved),
                    b"E:stale:0:%d\n" % at)


def specimen(name, *files):
    root = BUILD/name
    if root.exists():
        shutil.rmtree(root)
    root.mkdir()
    for file in files:
        shutil.copyfile(HERE/"controls"/file, root/file)
    return root


def refused(path, *reasons):
    err = invoke([COMPILER, "check", path], codes=(1,)).stderr
    print(err.decode().splitlines()[0], flush=True)
    assert all(reason in err for reason in reasons), err


def borrowed_captures(_, engine):
    root = specimen("captures", "project.vva")
    path = root/"project.vva"
    source = path.read_text()
    ir = emit(root, "captures", path.name)
    compare("plan dropped", invoke([COMPILER, "run", ir, "--engine", engine, "--grant", "out"]).stdout,
            b"aa\nbb\n\n")
    nested = """    plan.iter().map(|row| {
        row.iter().map(|h| &data[h.0..h.1]).collect::<Vec<&[u8]>>()
    }).collect()"""
    path.write_text(source[:source.index("    let mut rows")] + nested + source[source.index("\n}") :])
    refused(path, b"E_BORROW returned view differs from its declared source")
    path.write_text(source.replace(".collect()", ".collect::<Vec<&'a [u8]>>()"))
    refused(path, b"E_UNSUPPORTED explicit named-region type arguments")
    path.write_text(source.replace("drop(plan);", "drop(records);"))
    refused(path, b"E_BORROW")
    # Keep the inferred loop runnable even when the negative checks run first next time.
    path.write_text(source)


def borrowed_results(_, engine):
    root = specimen("returning", "chosen.vva", "returning.vva")
    path = root/"returning.vva"
    source = path.read_text()
    ir = emit(root, "returning", path.name)
    compare("concrete and match", invoke([COMPILER, "run", ir, "--engine", engine,
                                           "--grant", "out"]).stdout, b"a-outside")
    path.write_text(source.replace("let pick = |i: usize| chosen::choose(i);",
                                   "let pick: Box<dyn Fn(usize) -> Result<bool, Fault>> = "
                                   "Box::new(|i| chosen::choose(i));"))
    refused(path, b"E_UNSUPPORTED dyn closures returning views")
    path.write_text(source.replace("match Capture::take(data, index) { Ok(v) => v, Err(_) => return None }",
                                   "Capture::take(data, index).ok()?"))
    refused(path, b"E_SEAL", b"chosen::Capture", b"prelude::ok")
    for bad in ("let _fake = Capture { bytes: data };", "let _bytes = view.bytes;"):
        path.write_text(source.replace("Some(view.read())", bad+" Some(view.read())"))
        refused(path, b"E_SEAL", b"chosen::Capture")


def path_exit(_, engine):
    root = specimen("path-exit", "path.vva")
    path = root/"path.vva"
    scoped = path.read_text()
    plain = scoped.replace("        {\n", "").replace("        }\n        buf.clear();", "        buf.clear();")
    conditional = plain.replace("return;", "if seen == 1 { return; }")
    for name, source in (("scoped", scoped), ("early", plain), ("conditional", conditional)):
        path.write_text(source)
        ir = emit(root, name, path.name)
        compare(name, invoke([COMPILER, "run", ir, "--engine", engine, "--grant", "out"]).stdout, b"aab")
    path.write_text(plain.replace("if row[0]", "buf.clear(); if row[0]"))
    refused(path, b"E_BORROW", b"shared borrow")


ORDER_PIN = "5a1af8888694843e57774fca76be1e18064cd9ab"


def joined_root(*fixtures):
    root = specimen("order-join", *fixtures)
    archive = root/"archive"
    archive.mkdir()
    program = "examples/programs/piecetext"
    exported = invoke(["git", "archive", ORDER_PIN, program, "LICENSE", "NOTICE"]).stdout
    invoke(["tar", "-xf", "-", "-C", archive], exported)
    for name in ["LICENSE", "NOTICE", program+"/ordered.vva"]:
        source = archive/name
        dest = root/source.name
        shutil.copyfile(source, dest)
        compare(name, dest.read_bytes(), invoke(["git", "show", ORDER_PIN+":"+name]).stdout)
    for name in ("collector.vva", "winners.vva"):
        shutil.copyfile(HERE/name, root/name)
    return root


def order_model(tag, changes):
    end = 0
    answer = b""
    for ident, a, b in sorted(changes, key=lambda item: item[1:]):
        if a < end or b < a:
            return b"E:%d\n" % a
        answer += tag+b":%d:%d:%d\n" % (ident, a, b)
        end = b
    return answer


def peer_order(_, engine):
    root = joined_root("order.vva")
    ir = emit(root, "order", "order.vva")
    expected = order_model(b"R", [(3,2,5), (9,2,2), (7,5,5), (1,2,2), (6,0,2)])
    expected += order_model(b"I", [(5,3,3), (9,1,1), (3,1,1)])
    expected += order_model(b"R", [(6,4,6), (3,2,5), (8,3,3), (9,2,2)])
    compare("stable seams", invoke([COMPILER, "run", ir, "--engine", engine, "--grant", "out"]).stdout,
            expected)


def lazy_order(_, engine):
    root = joined_root("batches.vva", "pages_join.vva")
    path = root/"batches.vva"
    ir = emit(root, "lazy-order", path.name)
    result = invoke([COMPILER, "run", ir, "--engine", engine, "--grant", "out"]).stdout
    compare("continued batch", result, b".\n0:2\n2:2\n.\n2:5\n.\nE:7\n.\n.\n")
    path.write_text(path.read_text().replace("type Key = usize;", "type Key = bool;"))
    refused(path, b"E_TYPE", b"bool", b"usize")


def work_root(name, fixture):
    root = specimen(name)
    for path in HERE.glob("*.vva"):
        shutil.copyfile(path, root/path.name)
    source = (HERE/"search.vva").read_text()
    assert source.count("pub fn main(") == 1
    entry = source.split("pub fn main(")[0] + (HERE/"controls"/fixture).read_text()
    (root/fixture).write_text(entry)
    return root


def record_work(rules, lines, split):
    text = b"".join(line+b"\n" for line in lines)
    request = pattern_file(rules).split(b"\n", 1)[1]+b"%d\n" % split+blob(text)
    result = b""
    base = 0
    for line in lines:
        for a, neg, ident, _, _ in enumerated(rules, line):
            result += b"%d:%d:%d\n" % (ident, base+a, base-neg)
        base += len(line)+1
    return request, result


def threaded_records(_, engine):
    root = work_root("records", "records.vva")
    ir = emit(root, "records", "records.vva")
    rules = LATE+[(b"tie", b"a(b)", b"unused"), (b"empty", b"()", b"!")]
    for lines, mid in [([b"abc", b"ab", b"ab", b"", b"Z"], 2), ([b"ab"], 0), ([b"ab"], 1), ([], 0)]:
        data, want = record_work(rules, lines, mid)
        for width in (1, 2):
            compare(("absolute", width, mid), execute(ir, engine, data, width), want)
    file = root/"records.vva"
    text = file.read_text()
    assert text.count("fill_records(text, rules, b)") == 1
    file.write_text(text.replace("fill_records(text, rules, b)", "fill_records(text, rules, a)"))
    refused(file, b"E_BORROW", b"conflicts with exclusive borrow")
    file.write_text(text)
    if engine == "native":
        binary = BUILD/"record-child"
        invoke([COMPILER, "build", ir, "-o", binary, "--grant", "input", "--grant", "out",
                "--grant", "threads=2"])
        data, want = record_work(LATE, [b"x"*12000+b"abcZ"]*4, 2)
        with tempfile.TemporaryFile(dir=BUILD) as stream:
            stream.write(data)
            stream.seek(0)
            with subprocess.Popen([binary], stdin=stream, stdout=subprocess.PIPE) as child:
                peak = 0
                deadline = time.monotonic()+30
                try:
                    while child.poll() is None:
                        if time.monotonic() > deadline:
                            raise TimeoutError("record scan")
                        peak = max(peak, len(os.listdir(f"/proc/{child.pid}/task")))
                        time.sleep(.0005)
                    assert child.returncode == 0
                    compare("observed child", child.stdout.read(), want)
                finally:
                    if child.poll() is None:
                        child.kill()
                        child.wait(timeout=5)
                print("record child", child.pid, "peak tasks", peak)
                assert peak >= 2


SCALE_RULES = [(b"partial", b"(a+)b", rb"<\1>"), (b"tie", b"a+(b)", rb"[\1]"),
               (b"short", b"a", b"s"), (b"zero", b"$", b"!")]


def workload(factor, alternate=False):
    import random
    rng = random.Random(422030)
    block = []
    for _ in range(4):
        run = b"a"*rng.randrange(10, 15)
        block.append((b"xabx"+run+b"b") if alternate else (run+b"xaaab"))
    return block*factor


def measured(args, data):
    import signal

    def expired(*_):
        raise TimeoutError(args)

    with tempfile.TemporaryFile(dir=BUILD) as src, tempfile.TemporaryFile(dir=BUILD) as sink:
        src.write(data)
        src.seek(0)
        old = signal.signal(signal.SIGALRM, expired)
        start = time.perf_counter()
        try:
            with subprocess.Popen(args, stdin=src, stdout=sink) as child:
                signal.alarm(300)
                try:
                    _, status, usage = os.wait4(child.pid, 0)
                    child.returncode = os.waitstatus_to_exitcode(status)
                finally:
                    signal.alarm(0)
                    if child.returncode is None:
                        child.kill()
                        child.wait()
                elapsed = time.perf_counter()-start
                assert child.returncode == 0, child.returncode
        finally:
            signal.signal(signal.SIGALRM, old)
        sink.seek(0)
        return sink.read(), elapsed, usage.ru_maxrss


def timed_entry(root, name, entry, engine, grants):
    start = time.perf_counter()
    ir = emit(root, name, entry)
    print("IR lookup or emit", ir, time.perf_counter()-start, flush=True)
    options = [x for grant in grants for x in ("--grant", grant)]
    if engine == "interpreter":
        return [COMPILER, "run", ir, "--engine", engine, *options]
    binary = BUILD/(name+"-elf")
    _, seconds, rss = measured([COMPILER, "build", ir, "-o", binary, *options], b"")
    print("build", name, seconds, rss, flush=True)
    return [binary]


def scale_records(_, engine):
    root = work_root("records", "records.vva")
    cmd = timed_entry(root, "records", "records.vva", engine, ["input", "out", "threads=1"])
    for factor in (1, 10):
        lines = workload(factor)
        data, want = record_work(SCALE_RULES, lines, len(lines)//2)
        print("scale", engine, factor, len(lines), sum(len(x)+1 for x in lines), len(data),
              want.count(b"\n"), "answer", repr(want), flush=True)
        for repeat in range(4):
            got, seconds, rss = measured(cmd, data)
            compare(("record scale", factor, repeat), got, want)
            print("sample", engine, factor, repeat, seconds, rss, flush=True)


def phase_source(name):
    root = work_root(name, "phases.vva")
    path = root/"phases.vva"
    source = path.read_text()
    scan = source[source.index("fn scan_bytes("):source.index("impl selection::Bounds")]
    streams = scan.replace("fn scan_bytes(", "fn streams(").replace("Vec<Range>", "Vec<winners::Memory>")
    streams = streams.replace("Ok(winners::ordered(&lists, true))", "Ok(lists)")
    assert streams.count("Ok(lists)") == 1
    path.write_text(source.replace(scan, scan+streams))
    return root


def phase_answer(lines):
    expected = b""
    for line in lines:
        for a, neg, ident, hit, _ in reversed(enumerated(SCALE_RULES, line)):
            expected += b"M:%d:%d:%d\n" % (ident, a, -neg)
            for i, value in enumerate(hit.groups(), 1):
                if value is not None:
                    expected += b"G:%d:%d:%d\n" % ((i,)+hit.span(i))
        expected += b".\n"
    return expected


def byte_steps(line, guided):
    # For these four rules the literal costs one per byte, $ costs
    # none, and both a+b machines have the same forward work.
    if line.startswith(b"xabx"):
        return 3*len(line)
    assert line.endswith(b"xaaab")
    failed = 0
    for width in range(len(line)-4, 0, -1):
        if guided and failed > 2*len(line):
            break
        failed += width
    return len(line)+2*(failed+4)


def phases(cmd, lines, label, guided=False):
    data = pattern_file(SCALE_RULES).split(b"\n", 1)[1]+b"%d\n" % len(lines)+b"".join(map(blob, lines))
    expected = phase_answer(lines)
    result, wall, rss = measured(cmd, data)
    print("phases", label, len(lines), wall, rss, hashlib.sha256(expected).hexdigest(), flush=True)
    for i in range(4):
        row, result = result.split(b"\n", 1)
        values = list(map(int, row.split()))
        assert len(values) == 6 and values[-1] == sum(byte_steps(line, guided) for line in lines)
        compare((label, i), result[:len(expected)], expected)
        result = result[len(expected):]
        print("phase", label, i, *values, flush=True)
    assert not result


def phase_profile(_, engine):
    root = phase_source("phases")
    cmd = timed_entry(root, "phases", "phases.vva", engine, ["input", "out", "clock"])
    phases(cmd, workload(1), "late")


def restart_cost(_, engine):
    root = specimen("restart-cost", "restart.vva")
    file = root/"restart.vva"
    source = file.read_text()
    assert source.count("start = start+1;") == 1 and len(source.splitlines()) <= 30
    for label, expression in [("retry", "start+1"), ("skip", "at+1")]:
        file.write_text(source.replace("start = start+1;", f"start = {expression};"))
        cmd = timed_entry(root, label, file.name, engine, ["out", "clock"])
        result, wall, rss = measured(cmd, b"")
        rows = result.splitlines()
        assert len(rows) == 4
        print("reducer", label, wall, rss, flush=True)
        for i, row in enumerate(rows):
            total, ns = map(int, row.split())
            assert total == 32*re.search(b"a+b", b"a"*32+b"xaaab").start()
            print("cost", label, i, total, ns, flush=True)


def guide_variant(root):
    # The timing entry supplies only Flat windows. Reuse the existing
    # whole-record reverse pass after repeated failures on the same search.
    entry = root/"phases.vva"
    entry.write_text("mod future;\n"+entry.read_text())
    file = root/"stride.vva"
    source = file.read_text()
    header = "        while self.start + m.facts.minimum <= text.len() {"
    assert source.count(header) == 1
    file.write_text(source.replace(header, """        let initial = *left;
        let mut guide: Option<crate::future::Future> = None;
        while self.start + m.facts.minimum <= text.len() {
            if !self.ready && initial-*left > 2*text.len() {
                if guide.is_none() && crate::future::required(m.facts.states, text.len()) <= crate::future::NORMAL {
                    guide = Some(crate::future::build(m, text.part(0)));
                }
                if let Some(table) = &guide {
                    if !table.possible(self.start, m.start) {
                        self.start += 1;
                        continue;
                    }
                }
            }"""))


def guided_profile(_, engine):
    for label in ("guided", "original"):
        root = phase_source("profile-"+label)
        if label == "guided":
            guide_variant(root)
        cmd = timed_entry(root, label, "phases.vva", engine, ["input", "out", "clock"])
        for factor, other in [(1, False), (1, True), (10, False), (10, True)]:
            shape = "success" if other else "late"
            phases(cmd, workload(factor, other), f"{label}-{shape}-{factor}", label == "guided")


def record_memory(_, engine):
    # The driver's own resident pages before exec can dominate wait4.
    # Measure again from a small launcher with a zero-record control.
    import signal
    root = work_root("records", "records.vva")
    cmd = timed_entry(root, "records", "records.vva", engine, ["input", "out", "threads=1"])
    for factor in (0, 1, 10):
        lines = workload(factor)
        data, want = record_work(SCALE_RULES, lines, len(lines)//2)
        with subprocess.Popen(["/usr/bin/time", "-f", "%M %R %F", *cmd], start_new_session=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            try:
                got, stats = child.communicate(data, timeout=300)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.communicate()
                raise
            assert child.returncode == 0, stats
        compare(("memory", factor), got, want)
        peak, minor, major = map(int, stats.split())
        print("memory", engine, factor, peak, minor, major, flush=True)


# Freeze the original 322 case identities independently of fixture generation.
GROUPS = {
    1: dict(expr=22, find=1),
    2: dict(grammar=45, longest=2, brand=2),
    3: dict(fragment=74, pipe=1),
    4: dict(cache=15, paired=18, boundary=7, protocol=8),
    5: dict(tree=7), 6: dict(budget=4, long=7),
    7: dict(authority=2, tie=4, rule=9), 8: dict(classes=32),
    9: dict(capture=15), 10: dict(peer=12), 11: dict(filter=10),
    12: dict(page=4, held=2), 13: dict(bundle=6),
}
SAMPLE = {"expr.0", "expr.11", "expr.16"}


def ids(group, size):
    return {f"{group}.{i}" for i in range(size)}


def inventory(stage, focused):
    chosen = set(SAMPLE) if focused else set()
    for number in ([stage] if focused else range(1, stage + 1)):
        for name, count in GROUPS[number].items():
            chosen.update(ids(name, count))
    return chosen


def account(expected, completed):
    if set(completed) != expected or len(completed) != len(expected):
        raise AssertionError(("case inventory", expected - set(completed), set(completed) - expected))


def inventory_control(_, engine):
    full = set()
    for n in range(1, len(GROUPS) + 1):
        local = {f"{name}.{i}" for name, count in GROUPS[n].items() for i in range(count)}
        assert local and not full.intersection(local)
        full.update(local)
        if n == 26:
            assert len(full) == 322
        account(local | SAMPLE, inventory(n, True))
        account(full, inventory(n, False))
    try:
        account(full, full - {"expr.11"})
    except AssertionError as exc:
        assert exc.args[0][1] == {"expr.11"}
    else:
        raise AssertionError("omission escaped")
    print(engine, "inventory", len(full), "omission rejected")


# Only cases naming a forest entry need a directory build.
EXTRA = {
    14: tickets, 15: slices_of_work, 16: window_checks, 17: merged_context,
    18: policy_checks, 19: file_pairs, 20: long_records, 21: nul_records,
    22: checkpoints, 23: reviews, 24: editor_history, 25: reverse_pages,
    26: resumed_union, 27: inventory_control,
    28: restart_frontier,
    29: winning_pages,
    30: direct_records,
    31: shared_selection,
    32: stored_priority,
    33: held_iterators,
    34: review_errors,
    35: shared_groups,
    36: sealed_review,
    37: span_contracts,
    38: versioned_edits,
    39: reopen_batch,
    40: pick_winners,
    41: approve_pages,
    42: pending_union,
    43: recovered_pages,
    44: borrowed_captures,
    45: borrowed_results,
    46: path_exit,
    47: peer_order,
    48: lazy_order,
    49: threaded_records,
    50: scale_records,
    51: phase_profile,
    52: restart_cost,
    53: guided_profile,
    54: record_memory,
}
STANDALONE = {54, 53, 52, 51, 50, 49, 48, 47, 46, 45, 44, 43, 42, 41, 40, 39, 38, 37, 36, 35, 34, 33, 32, 31, 30, 29, 28, 22, 27}
for number, test in EXTRA.items():
    GROUPS[number] = {test.__name__: 1}


def expressions(ir, engine, cases):
    data = b"cases\n" + b"".join(b"%d\n%s\n%s" % (len(log), p, log) for p, log, _ in cases)
    compare("cases", execute(ir, engine, data + b"\n"), b"".join(c[2] for c in cases))


def smoke(engine):
    demo = (HERE / "demo.log").read_bytes()
    cases = {"expr.0": (b"aa", demo, report(b"aa", demo)),
             "expr.11": (b".", b"", report(b".", b"")),
             "expr.16": (b"x[z-a]", b"ignored\n", b"E:range:3\n")}
    account(SAMPLE, cases)
    expressions(emit(HERE, "main"), engine, cases.values())
    return cases.keys()


def run(engine, stages, done):
    directory = None
    if any(n >= 5 and n != 8 and n not in STANDALONE for n in stages):
        directory = emit(HERE, "forest", "forest.vva")
    for n in stages:
        if n in EXTRA:
            test = EXTRA[n]
            test(directory, engine)
            done.append(test.__name__ + ".0")
            print(test.__name__, "complete")
    for n, group, generate in [(7, "rule", rule_cases), (9, "capture", capture_cases),
                               (11, "filter", filter_cases), (12, "page", page_errors)]:
        if n in stages:
            for i, (files, data, width, expected) in enumerate(generate()):
                with tempfile.TemporaryDirectory(dir=BUILD) as work:
                    populate(Path(work), files)
                    compare((group, width), forest(directory, engine, work, data, width), expected)
                    done.append(f"{group}.{i}")
    if 12 in stages:
        for i in range(2):
            held_pages(directory, engine, i+1)
            done.append(f"held.{i}")
    if 7 in stages or 10 in stages:
        bad = tie_mutant()
    if 7 in stages:
        authority(engine)
        done.extend(ids("authority", 2))
        tie_checks(directory, bad, engine)
        done.extend(ids("tie", 4))
    if 10 in stages or 13 in stages:
        peer = editor()
    if 10 in stages:
        for i, case in enumerate(peer_cases()):
            peer_check(directory, bad, peer, engine, case)
            done.append(f"peer.{i}")
    if 13 in stages:
        for i, case in enumerate(bundle_cases()):
            bundle_check(directory, peer, engine, case)
            done.append(f"bundle.{i}")
    if 5 in stages:
        for i, (files, pattern, expected) in enumerate(directories()):
            with tempfile.TemporaryDirectory(dir=BUILD) as work:
                populate(Path(work), files)
                compare("tree", forest(directory, engine, work, b"tree\n" + pattern + b"\n"), expected)
                done.append(f"tree.{i}")
    if not stages.intersection({1, 2, 3, 4, 6, 8}):
        return
    ir = emit(HERE, "main")
    for n, group in [(1, "expr"), (2, "grammar"), (8, "classes")]:
        if n in stages:
            cases = list(fixtures(n))
            expressions(ir, engine, cases)
            done.extend(ids(group, len(cases)))
    if 1 in stages:
        demo = (HERE / "demo.log").read_bytes()
        compare("find", execute(ir, engine, b"find\naa\n" + demo), report(b"aa", demo))
        done.append("find.0")
    if 2 in stages:
        mutation(engine, ir)
        done.extend(ids("longest", 2))
        brands(engine)
        done.extend(ids("brand", 2))
    if 3 in stages:
        parts = list(fragments())
        framed_check(ir, engine, parts)
        done.extend(ids("fragment", len(parts)))
        pipe_check(ir, engine)
        done.append("pipe.0")
    if 4 in stages:
        cached, paired, boundaries = list(cache_cases()), list(batch_cases()), list(boundary_cases())
        cache_check(ir, engine, cached)
        done.extend(ids("cache", len(cached)))
        parallel(ir, engine, paired)
        done.extend(ids("paired", 2 * len(paired)))
        framed_check(ir, engine, boundaries)
        done.extend(ids("boundary", len(boundaries)))
        for i, (request, wanted) in enumerate(protocol_cases()):
            compare("protocol", execute(ir, engine, request), wanted)
            done.append(f"protocol.{i}")
    if 6 in stages:
        budgets(ir, engine)
        done.extend(ids("budget", 4))
        for i, case in enumerate(long_lines()):
            framed_check(ir, engine, [case])
            done.append(f"long.{i}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    mode = parser.add_mutually_exclusive_group(required=True)
    for option in ("--stage", "--through"):
        mode.add_argument(option, type=int, choices=sorted(GROUPS))
    args = parser.parse_args()
    stage = args.stage or args.through
    expected = inventory(stage, bool(args.stage))
    done = []
    status = "failed (see exception)"
    try:
        BUILD.mkdir(exist_ok=True, parents=True)
        if args.stage and stage != 1:
            done.extend(smoke(args.engine))
        run(args.engine, {stage} if args.stage else set(range(1, stage+1)), done)
        account(expected, done)
        status = "complete"
    finally:
        print(f"{args.engine} {'stage' if args.stage else 'through'}={stage} expected={len(expected)} "
              f"completed={len(done)} results={len(done)} {status}")


if __name__ == "__main__":
    main()
