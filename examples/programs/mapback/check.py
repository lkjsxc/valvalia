"""Cumulative Map Back checks. Run from the repository root."""
import argparse
import itertools
import shutil
from dataclasses import dataclass
import difflib
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
WORK = Path("target/mapback")


def pack(*values):
    def token(v):
        if isinstance(v, int):
            return f"{v},"
        if isinstance(v, (list, tuple)):
            return pack(len(v), *v)
        return f"{len(v.encode())}:{v}"
    return "".join(map(token, values))


def bundle(mapping, lengths=(4,), sources=("a.ts",), names=("add",), path="a.js"):
    return pack(path, sources, names, lengths, mapping)


def frames(*rows):
    return pack(len(rows)) + "".join(pack(*row) for row in rows)


@dataclass
class Case:
    line: str
    answer: str
    rust: bool = True


def vlq(n):
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    value = 2 * abs(n) + int(n < 0)
    out = ""
    while value >= 32:
        out += alphabet[32 + value % 32]
        value //= 32
    return out + alphabet[value]


def encode(lines):
    previous = [0] * 5
    text = ""
    absolute = []
    for i, markers in enumerate(lines):
        if i:
            text += ";"
        previous[0] = 0
        for j, marker in enumerate(markers):
            if j:
                text += ","
            absolute.append(" ".join(map(str, (len(text), i, *marker))))
            for k, value in enumerate(marker):
                text += vlq(value - previous[k])
                previous[k] = value
    return text, "\n".join([f"absolute {len(absolute)}", *absolute])


SOURCES = ("same.ts", "same.ts")
NAMES = ("foo", "bar", "foo")
A, B = (0, 1, 2), (1, 31, 65)


def maps():
    for choices in itertools.product((None, (), A, B), repeat=3):
        yield [[(i, *m) for i, m in enumerate(choices) if m is not None]], [3]
    yield [[(1, *A, 0), (2, *A), (4, *A, 0), (5, *A, 2)], [], [],
           [(0, *B, 2), (1,), (2, *A, 1), (5, *B)]], [7, 0, 0, 6]


def specimen(lines, lengths):
    return bundle(encode(lines)[0], lengths, SOURCES, NAMES)


def paint(lines, lengths):
    # Repaint the entire suffix from each absolute marker. Keep marker identity.
    cells = [[None] * n for n in lengths]
    for row, markers in zip(cells, lines):
        for marker in markers:
            for j in range(marker[0], len(row)):
                row[j] = marker
    return cells


def label(marker):
    if not marker or len(marker) == 1:
        return "unmapped"
    _, source, line, column, *name = marker
    suffix = f" {name[0]} {NAMES[name[0]]}" if name else ""
    return f"{source} {SOURCES[source]} {line} {column}" + suffix


def frame_answer(cells, path, line, col):
    if path != "a.js":
        return "unknown"
    if line >= len(cells) or col >= len(cells[line]):
        return "outside"
    return label(cells[line][col])


def report(build, results):
    return "\n".join([f"trace {build}", *(f"{i} {v}" for i, v in enumerate(results))])


def control():
    sample = (HERE / "sample.in").read_text().strip()
    return Case("F" + sample[1:], report("v1", ["0 a.ts 0 0", "unmapped"]))


def mutation(engine):
    scratch = WORK / "wrong"
    scratch.mkdir(exist_ok=True)
    for src in HERE.glob("*.vva"):
        shutil.copy(src, scratch)
    path = scratch / "forward.vva"
    code = path.read_text()
    condition = "s.column <= column"
    assert code.count(condition) == 1
    path.write_text(code.replace(condition, "s.origin.is_some() && " + condition))
    test = control()
    compare(program(engine), [test])
    try:
        compare(program(engine, scratch / "main.vva"), [test])
    except SystemExit as e:
        print(e)
        assert str(e).splitlines()[-3:] == ["-1 unmapped", "+1 0 a.ts 0 0", " ."]
        return
    raise AssertionError("wrong version passed")


def ranges(cells, key, limit):
    for i, row in enumerate(cells):
        offset = 0
        for marker, runs in itertools.groupby(row[:limit]):
            end = offset + len(list(runs))
            if marker and marker[1:4] == key:
                name = marker[4] if len(marker) == 5 else None
                yield i, offset, end, name
            offset = end


def breakpoint_case(lines, lengths, queries):
    cells = paint(lines, lengths)
    result = []
    for *key, limit in queries:
        hits = list(ranges(cells, tuple(key), limit))
        result.append(f"ranges {len(hits)}")
        for i, start, end, name in hits:
            suffix = "" if name is None else f" {name} {NAMES[name]}"
            result.append(f"{i} {start} {end}" + suffix)
    q = pack(len(queries)) + "".join(pack(*row) for row in queries)
    return Case("R" + specimen(lines, lengths) + q, "\n".join(result))


def install(build, *bundles):
    return "+" + pack(build, len(bundles)) + "".join(bundles)


def live(count, *bundles):
    return f"live {len(bundles)} {sum(len(b.encode()) for b in bundles)} {count}"


def lifecycle(old, new, first, cancel):
    a = bundle("AAAA,E")
    b = bundle("CAAAA")
    trace = frames(("a.js", 0, 0), ("a.js", 0, 3))
    yield Case(install(old, a), live(0, a), False)
    yield Case(">" + pack(first, old) + trace, live(1, a), False)
    yield Case(">" + pack(first, old) + trace, "error trace-used 1", False)
    yield Case(">" + pack(first + 1, old) + trace, live(2, a), False)
    yield Case(install(new, b, bundle("B", path="bad")), "error negative-zero 0", False)
    yield Case("=", live(2, a), False)
    yield Case(install(new, b), live(2, a, b), False)
    yield Case(">" + pack(first + 2, old) + trace, f"error inactive {len(pack(first + 2))+1}", False)
    yield Case(">" + pack(first + 2, new) + trace, live(3, a, b), False)
    ids = [first, first + 1]
    if cancel:
        ids.reverse()
    for i, no in enumerate(ids):
        text = report(f"{no} {old}", ["0 a.ts 0 0", "unmapped"]) + "\n"
        stats = live(2, a, b) if i == 0 else live(1, b)
        if cancel and i == 0:
            yield Case("-" + pack(no), stats, False)
        else:
            yield Case("!" + pack(no), text + stats, False)
        yield Case("!" + pack(no), "error not-pending 1", False)
    text = report(f"{first+2} {new}", ["unmapped", "0 a.ts 0 0 0 add"])
    yield Case("!" + pack(first + 2), text + "\n" + live(0, b), False)
    yield Case(install(old, a), "error build-used 1", False)


def decoder_case(jobs):
    body = pack(len(jobs))
    expected = []
    largest = 0
    for slot, (lines, lengths, cuts) in enumerate(jobs):
        text, absolute = encode(lines)
        body += specimen(lines, lengths) + pack(cuts)
        expected.append(f"slot {slot}")
        # Count completed markers by their right delimiters, independently of VLQ.
        boundaries = [i + 1 for i, c in enumerate(text)
                      if c in ";," and i and text[i - 1] not in ";,"]
        start = 0
        for i, end in enumerate(cuts):
            n = sum(start < b <= end for b in boundaries)
            largest = max(largest, n)
            expected.append(f"{i} {start} {end} {n} more")
            start = end
        n = int(bool(text) and text[-1] not in ";,")
        largest = max(largest, n)
        expected.extend([f"{len(cuts)} {start} {start} {n} end", absolute])
    return Case("C" + body, "\n".join([f"largest {largest}", *expected]), False)


def decoding():
    complex_lines, lengths = list(maps())[-1]
    for lines, sizes in [([[]], [0]), ([[(0, 0, 0, 0), (2,)]], [4]), (complex_lines, lengths)]:
        n = len(encode(lines)[0])
        for cut in range(n + 1):
            yield decoder_case([(lines, sizes, [cut, cut, n])])
    n = len(encode(complex_lines)[0])
    yield decoder_case([(complex_lines, lengths, list(range(n+1))), ([[(0,)]], [1], [1])])
    yield Case("C" + pack(2) + bundle("g") + pack([1]) + bundle("A,A") + pack([2, 3]),
               "largest 1\nslot 0\n0 0 1 0 more\n1 1 1 0 error unfinished 1\nslot 1\n"
               "0 0 2 1 more\n1 2 3 0 more\n2 3 3 0 error order 2", False)


def trace_rounds():
    a = bundle("AAAA,E")
    b = bundle("CAAAA", path="b.js")
    new = bundle("AAAAA")
    size = len(a + b)
    items = frames(("a.js", 0, 0), ("b.js", 0, 1), ("a.js", 0, 3),
                   ("a.js", 0, 0), ("c.js", 0, 0), ("b.js", 1, 0))
    values = ["0 a.ts 0 0", "0 a.ts 0 0 0 add", "unmapped", "0 a.ts 0 0", "unknown", "outside"]
    for k, mode in enumerate((">", "*")):
        build, replacement = f"r{k}", f"s{k}"
        first = 100 + 10 * k
        copied = mode == "*"
        yield Case(install(build, a, b), live(0, a+b), False)
        for i in range(3):
            prefix = f"copied {size}\n" if copied else ""
            stats = live(i+1, *([a+b] * (i+2 if copied else 1)))
            yield Case(mode + pack(first+i, build) + items, prefix + stats, False)
        for bad, reason in [(2, "missing-slot 0"), (3, "repeat-slot 0"), (4, "reply-build 0"),
                            (5, "reply-trace 0"), (6, "reply-round 0"), (8, "reply-frame 1024"),
                            (9, "repeat-frame 0")]:
            yield Case("T" + pack(first, 2, 2, bad), "error " + reason, False)
        yield Case("T" + pack(first, 2, 2, 1), f"pending {first} 2\n" + stats, False)
        yield Case(install(replacement, new), live(3, *([a+b]*(3 if copied else 1)), new), False)
        yield Case("T" + pack(first+2, 1, 2, 7), f"error cancelled {first+2}", False)
        yield Case("T" + pack(first+2, 1, 2, 0), "error not-pending 1", False)
        yield Case("=", live(2, *([a+b]*(2 if copied else 1)), new), False)
        for i, n in [(1, 6), (0, 4)]:
            stats = live(1, a+b, new) if i else live(0, new)
            yield Case("T" + pack(first+i, 4 if i else 2, n, 1),
                       report(f"{first+i} {build}", values) + "\n" + stats, False)


def probes(seq, before):
    start, end, count = 0, len(seq), 0
    while start < end:
        count += 1
        mid = (start + end) // 2
        if before(seq[mid]):
            start = mid + 1
        else:
            end = mid
    return start, count


def workloads(n):
    dense = [[(i, *(A if i % 2 else B)) for i in range(n)]]
    short = [[(0, *A)] for _ in range(n)]
    for label, lines, sizes, points, queries in [
        ("dense", dense, [n], [(0, i) for i in range(n)], []),
        ("short", short, [1] * n, [(i, 0) for i in range(n)], []),
        ("repeat", dense, [n], [(0, n-1)] * n, []),
        ("ranges", short, [1] * n, [], [(*A, 1)] * 4),
    ]:
        cells = paint(lines, sizes)
        text, absolute = encode(lines)
        digits = len(text.replace(",", "").replace(";", ""))
        offsets = {}
        for row in absolute.splitlines()[1:]:
            offset, i, col, *_ = map(int, row.split())
            offsets[i, col] = offset
        hits = []
        indexed = 0
        for k, (i, col) in enumerate(points):
            marker = cells[i][col]
            if not k or points[k-1] != (i, col):
                indexed += probes(lines[i], lambda m: m[0] <= col)[1]
            hits.append(f"{k} {offsets[i, marker[0]]} 0")
        keys = sorted(m[1:4] for row in lines for m in row)
        for k, (*point, limit) in enumerate(queries, len(points)):
            key = tuple(point)
            pos, count = probes(keys, lambda v: v < key)
            indexed += count + min(keys.count(key) + 1, len(keys) - pos)
            for i, start, end, _ in ranges(cells, key, limit):
                hits.append(f"{k} {offsets[i, start]} {end}")
        wire = specimen(lines, sizes)
        payload = wire + frames(*[("a.js", i, j) for i, j in points])
        payload += pack(len(queries)) + "".join(pack(*q) for q in queries)
        for mode in range(3):
            visits = indexed if mode else len(keys) * (len(points) + len(queries))
            copied = len(wire) if mode == 2 else 0
            header = f"work {digits} {visits} {len(hits)} {len(wire)} {copied}"
            yield label, Case("Q" + pack(mode) + payload, "\n".join([header, *hits]))


def speed(engine):
    tests = list(workloads(48))
    for name, cmd in [("rust", rust()), (engine, program(engine, HERE / "speed.vva") + ["--grant", "clock"])]:
        data = "".join("q" + t.line[1:] + "\n" for _, t in tests)
        result = subprocess.check_output(cmd, input=data.encode(), timeout=50)
        parts = result.decode().split("\n.\n")
        assert parts.pop() == ""
        rows = []
        for (label, case), part in zip(tests, parts, strict=True):
            ns, actual = part.split(" ", 1)
            assert actual == case.answer, (label, actual[:120], case.answer[:120])
            rows.append((label, case.line[1], int(ns), actual.splitlines()[0]))
        for row in rows:
            print(name, *row, flush=True)
    reduced = program(engine, HERE / "scan.vva")
    reduced[-3] = "clock"
    answer, ns = subprocess.check_output(reduced, timeout=30).split()
    assert answer == b"1128"
    print(engine, "reduced", int(ns))


def coverage(lines, sizes, limit):
    text, markers = encode(lines)
    offsets = {}
    for row in markers.splitlines()[1:]:
        pos, i, col, *_ = map(int, row.split())
        offsets[i, col] = pos
    mapped = explicit = prefix = 0
    result = []
    for i, cells in enumerate(paint(lines, sizes)):
        line = []
        start = 0
        for marker, group in itertools.groupby(cells[:limit]):
            n = len(list(group))
            offset = offsets[i, marker[0]] if marker else "-"
            line.append(f"{start} {start+n} {offset} {label(marker)}")
            start += n
            if marker is None:
                prefix += n
            elif len(marker) == 1:
                explicit += n
            else:
                mapped += n
        result.extend([f"line {i} {start} {len(line)}", *line])
    result.append(f"units {mapped} {explicit} {prefix}")
    return Case("E" + specimen(lines, sizes) + pack(limit), "\n".join(result), False)


def cases(stage):
    sample = (HERE / "sample.in").read_text().rstrip("\n")
    yield Case(sample, "build v1 a.js 1 1 1 6 2\nframe a.js 0 1\nframe a.js 0 3")
    yield Case("I" + pack("日") + bundle("", (0,), (), (), "π") + pack(0),
               "build 日 π 0 0 1 0 0")
    for line, expected in [
        ("", "command 0"), ("?", "command 0"), ("I0:", "empty 1"),
        ("I1", "short 2"), ("I4:xy", "short 3"), ("I-1", "decimal 1"),
        ("I1:é", "utf8 3"), ("I129:", "limit 3"),
        ("I1:v1:x257,", "limit 9"), ("I1:v1:x0,0,0,", "no-lines 11"),
        ("I1:v1:x0,0,1,1000001,", "limit 19"),
        (sample + "!", f"trailing {len(sample)}"),
        ("I1:v" + bundle("") + "1025,", f"limit {7 + len(bundle(''))}"),
    ]:
        yield Case(line, "error " + expected)

    if stage >= 2:
        for value in [0, 1, -1, 15, -15, 16, -16, 31, -31, 511, -512, 32768, -999999, 1000000]:
            code = vlq(value)
            for cut in range(len(code) + 1):
                yield Case("N" + pack(code, cut), f"number {value}")
        for code, reason in [("B", "negative-zero 0"), ("gA", "long 1"),
                             ("hA", "long 1"), ("", "unfinished 0"), ("+", "unfinished 1"),
                             ("ggggg", "range 4"), ("AA", "extra 1"), ("!", "digit 0"),
                             (vlq(-1000001), "range 4")]:
            for cut in range(len(code) + 1):
                yield Case("N" + pack(code, cut), "error " + reason)

    if stage >= 3:
        for text, count, answer in [
            ("", 1, "segments 0"), (";;", 3, "segments 0"),
            ("A;;CAAD,EAACA;", 4, "segments 3\n0 0 0\n2 3 1 0 0 -1\n2 8 2 0 0 1 0"),
            (",", 1, "error empty-segment 0"), ("A,", 1, "error empty-segment 2"),
            ("A,,A", 1, "error empty-segment 2"), ("A,;", 2, "error empty-segment 2"),
            (";,A", 2, "error empty-segment 1"), ("AA", 1, "error arity 0"),
            ("AAA", 1, "error arity 0"), ("AAAAAA", 1, "error arity 0"),
            ("g;", 2, "error unfinished 1"), (";", 1, "error lines 0"),
            ("A", 2, "error lines 1"), ("A," * 8192 + "A", 1, "error segments 16384"),
        ]:
            yield Case("S" + bundle(text, [4] * count), answer)

    if stage >= 4:
        for text, why in [("D", "position 0"), ("ADAA", "position 0"),
                          ("AADA", "position 0"), ("AAAD", "position 0"),
                          ("AAAAD", "position 0"), ("ACAA", "source 0"),
                          ("AAAAC", "name 0"), ("I", "column 0"),
                          ("A,A", "order 2"), ("C,D", "order 2")]:
            yield Case("D" + bundle(text), "error " + why)
        huge = "AA" + vlq(1000000) + "A"
        yield Case("D" + bundle(huge + ",CACA"), "error position 9")
        yield Case("D" + bundle("A", [0]), "error column 0")
        rows = [[(1, 1, 57, 1024, 1), (2,), (3, 1, 56, 2)], [], [],
                [(0, 0, 4, 1, 0), (1, 0, 0, 99, 1)]]
        text, desc = encode(rows)
        yield Case("D" + bundle(text, (4, 0, 0, 2), ("a", "b"), ("x", "y")), desc)

    if stage >= 5:
        yield control()
        for lines, lengths in maps():
            cells = paint(lines, lengths)
            trace = [("a.js", i, j) for i, row in enumerate(cells) for j in range(len(row))]
            trace += [("other", 0, 0), ("a.js", 0, lengths[0]), ("a.js", len(lines), 0)]
            trace += trace[:2]
            results = [frame_answer(cells, *f) for f in trace]
            cmd = "F" + pack("v") + specimen(lines, lengths) + frames(*trace)
            yield Case(cmd, report("v", results))

    if stage >= 6:
        for lines, lengths in maps():
            queries = [(*key, end) for key in (A, B) for end in range(max(lengths) + 1)]
            yield breakpoint_case(lines, lengths, queries)
        yield breakpoint_case([[(1, *A), (3, *A), (5,)]], [8],
                              [(*A, n) for n in range(9)] + [(2, 1, 2, 9)])

    if stage >= 7:
        for lines, lengths in maps():
            cells = paint(lines, lengths)
            trace = [("a.js", i, j) for i, row in enumerate(cells) for j in range(len(row))]
            text = specimen(lines, lengths)
            cmd = "G" + pack("v") + text + frames(*trace)
            yield Case(cmd, report("v", [frame_answer(cells, *f) for f in trace]), False)
            queries = [(*key, n) for key in (A, B) for n in range(max(lengths) + 1)]
            ref = breakpoint_case(lines, lengths, queries)
            yield Case("B" + ref.line[1:], ref.answer, False)
            if len(lines) > 1:
                names = []
                for *key, limit in queries:
                    hits = ranges(cells, tuple(key), limit)
                    ids = dict.fromkeys(n for _, _, _, n in hits if n is not None)
                    names.append(f"names {len(ids)}")
                    names.extend(f"{i} {NAMES[i]}" for i in ids)
                yield Case("L" + ref.line[1:], "\n".join(names), False)

    if stage >= 8:
        yield from lifecycle("old", "new", 1, False)
        yield from lifecycle("next", "last", 10, True)

    if stage >= 9:
        yield from decoding()

    if stage >= 10:
        yield from trace_rounds()

    if stage >= 11:
        for _, test in workloads(12):
            yield test

    if stage >= 13:
        for lines, sizes in maps():
            yield coverage(lines, sizes, max(sizes))
        for limit in range(7):
            yield coverage([[(1, *A, 2), (3,), (5, *A, 2)], [], []], [6, 3, 0], limit)
        yield Case("C" + pack(0), "error slots 1", False)
        yield Case("C" + pack(1) + bundle("AA") + pack([2, 1]),
                   f"error backward {len(bundle('AA'))+7}", False)
        yield Case("C" + pack(1) + bundle("AA") + pack([1]),
                   f"error short-cuts {len(bundle('AA'))+7}", False)
        single = bundle("AAAA")
        yield Case(install("dupe", single, single),
                   f"error duplicate-path {len(single)+9}", False)
        yield Case("I" + pack("a") + bundle("") + pack(0), "build a a.js 1 1 1 0 0")
        yield Case("F" + pack("z") + single + pack(0), "trace z")
        yield Case("G" + pack("z") + single + frames(("a.js", 0, 1), ("a.js", 0, 1),
                                                     ("b.js", 0, 1), ("b.js", 0, 1)),
                   report("z", ["0 a.ts 0 0", "0 a.ts 0 0", "unknown", "unknown"]), False)


def compare(cmd, tests, timeout=50):
    batch = "".join(t.line + "\n" for t in tests).encode()
    expected = "".join(t.answer + "\n.\n" for t in tests)
    result = subprocess.run(cmd, input=batch, stdout=subprocess.PIPE, timeout=timeout, check=True)
    actual = result.stdout.decode()
    if expected != actual:
        diff = difflib.unified_diff(expected.splitlines(), actual.splitlines(), n=2)
        raise SystemExit("\n".join(list(diff)[:40]))


def rust():
    path = WORK / "witness"
    subprocess.run(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", path],
                   check=True, timeout=30)
    return [path]


def program(engine, main=HERE / "main.vva"):
    compiler = Path(os.environ["VALVALIA_COMPILER"])
    return [compiler, "run", main, "--no-store", "--library-dir", compiler.parent / "library",
            "--engine", engine, "--grant", "input", "--grant", "out"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("interpreter", "native"))
    parser.add_argument("--through", type=int, required=True, choices=range(1, 14))
    parser.add_argument("--mutation", action="store_true")
    parser.add_argument("--speed", action="store_true")
    parser.add_argument("--part", choices=("values", "ownership", "threads", "sample"))
    parser.add_argument("--width", type=int, choices=(1, 2, 4))
    args = parser.parse_args()
    WORK.mkdir(exist_ok=True, parents=True)
    if args.speed:
        speed(args.engine)
        return
    if args.mutation:
        mutation(args.engine)
        return
    if args.through >= 13 and args.part in (None, "threads", "sample"):
        import threads
        if args.part != "sample":
            threads.verify(args.engine, args.width)
        if args.engine == "native" and args.part != "threads":
            threads.sample(args.width)
        if args.part:
            return
    if args.through >= 12 and args.part != "values":
        import mistakes
        mistakes.check(args.engine, WORK)
        if args.part == "ownership":
            return
    tests = list(cases(args.through))
    shared = [t for t in tests if t.rust]
    compare(rust(), shared)
    compare(program(args.engine), tests)
    print(f"PASS through {args.through} {args.engine} {len(tests)} cases, Rust {len(shared)}")


if __name__ == "__main__":
    main()
