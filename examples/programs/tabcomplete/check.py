"""Compare complete replies from one engine and an independent Rust reader."""
import argparse
import difflib
import os
from pathlib import Path
import subprocess
import sys
import scripts

HERE = Path(__file__).resolve().parent
TMP = Path("target/tabcomplete")
COMPILER = Path(os.environ["VALVALIA_COMPILER"]).resolve()
LIB = ["--no-store", "--library-dir", str(COMPILER.parent / "library")]


def n(x):
    return f"{x}:"


def field(s):
    return n(len(s)) + s


def provider(src):
    key, label, rows = src
    body = "".join(field(cmd) + n(arg) + field(name) for cmd, arg, name in rows)
    return n(key) + field(label) + n(len(rows)) + body


def frame(mode, line="", pos=0, sources=()):
    return mode + n(len(sources)) + "".join(map(provider, sources)) + n(pos) + field(line)


def inputs():
    yield (HERE / "sample.in").read_text().rstrip("\n"), (HERE / "sample.out").read_text()
    yield "I0:0:0:", "line 0 0:\n"
    yield frame("I", " a  ", 4), "line 4 4: a  \n"
    yield frame("I", "a", 2), "error cursor 2\n"
    yield frame("I", "a\t", 0), "error byte 8\n"
    yield b"I0:1:1:\xff", "error byte 7\n"
    yield "I0:0:3:ab", "error short 7\n"
    yield "I0:0:0: ", "error tail 7\n"
    yield "I0:x:0:", "error digit 3\n"
    yield "I9:", "error limit 1\n"
    yield "I0:0:513:", "error limit 5\n"
    yield "I1:4:1:x129:", "error limit 8\n"
    yield "I1:4:0:", "error empty 5\n"
    yield "I1:4:1:x1:0:0:0:", "error empty 14\n"
    yield "I1:4:1:x1:0:1:1:x", "error route 10\n"
    yield "I2:4:1:x0:4:1:y0:", "error duplicate 10\n"


class Line:
    """Write known pieces forwards. No parsing of the assembled line."""

    def __init__(self):
        self.raw = ""
        self.words = []
        self.forbidden = set()

    def spaces(self, count):
        self.raw += " " * count
        return self

    def word(self, *pieces):
        start = len(self.raw)
        ends = []
        text = ""
        for kind, value in pieces:
            if kind == "q":
                self.raw += '"'
            for c in value:
                if kind == "e" or (kind == "q" and c in '"\\'):
                    self.raw += "\\"
                    self.forbidden.add(len(self.raw))
                text += c
                self.raw += c
                ends.append(len(self.raw))
            if kind == "q":
                self.raw += '"'
        assert len(self.raw) > start
        self.words.append((start, len(self.raw), text, ends))
        return self


def mixed():
    yield Line()
    yield Line().spaces(3)
    yield Line().word(("q", ""))
    yield Line().spaces(2).word(("p", "go")).spaces(2).word(("q", "a b")).spaces(2)
    yield Line().word(("p", "a"), ("q", "b c"), ("e", ' "\\'), ("p", "d"))
    yield Line().word(("q", 'a"\\'), ("q", ""), ("p", "b")).spaces(1).word(("e", " "))
    yield Line().word(("e", "\\"), ("q", " "), ("e", '"'))
    yield Line().word(("p", "run")).spaces(1).word(("q", "x"), ("p", "y")).spaces(1)


def words():
    for line in mixed():
        report = ""
        for start, end, text, ends in line.words:
            report += f"word {start} {end} {field(text)}"
            report += "".join(f" {p}" for p in ends) + "\n"
        yield frame("W", line.raw), report
    yield frame("W", 'x "abc'), "error quote 2\n"
    yield frame("W", '""x"'), "error quote 3\n"
    yield frame("W", 'x\\'), "error escape 1\n"
    yield frame("W", '"x\\'), "error escape 2\n"


def focus(line, pos):
    for i, (start, end, text, ends) in enumerate(line.words):
        if pos < start:
            return i, pos, pos, "", ""
        if pos <= end:
            k = sum(p <= pos for p in ends)
            return i, start, end, text[:k], text[k:]
    return len(line.words), pos, pos, "", ""


def positions():
    for line in mixed():
        for pos in range(len(line.raw) + 1):
            i, lo, hi, a, b = focus(line, pos)
            wanted = f"cursor {i} {lo} {hi} {field(a)} {field(b)}\n"
            if pos in line.forbidden:
                wanted = f"error split {pos}\n"
            yield frame("C", line.raw, pos), wanted


def commands(*names):
    return [("", 0, name) for name in names]


SOURCES = [(8, "shell", commands("go", "get", "greet", "run") +
            [("go", 1, "a b"), ("go", 1, 'a"b'), ("go", 2, "abc"), ("run", 1, "xy")]),
           (2, "other", commands("go", "go", " b", 'a"\\b') +
            [("go", 1, "a b"), ("go", 2, "a c")]),
           (0, "empty", [])]


def routes():
    yield from mixed()
    yield Line().word(("p", "g"), ("q", "o")).spaces(1).word(("p", "a")).spaces(1)
    yield Line().word(("p", "unknown")).spaces(1)
    yield Line().word(("q", "go")).spaces(1).word(("p", "x")).spaces(2)


def eligible(line, pos, sources):
    i, _, _, left, _ = focus(line, pos)
    cmd = line.words[0][2] if i else ""
    for key, _, rows in sources:
        for j, (command, arg, name) in enumerate(rows):
            if (cmd, i) == (command, arg):
                yield key, j, name, left


def routed():
    for line in routes():
        for pos in range(len(line.raw) + 1):
            if pos not in line.forbidden:
                expected = "".join(f"prefix {key} {j} {field(name)} {field(left)}\n"
                                   for key, j, name, left in eligible(line, pos, SOURCES)
                                   if name[:len(left)] == left)
                yield frame("P", line.raw, pos, SOURCES), expected


def batch(queries, sources, mode="M"):
    return mode + n(len(sources)) + "".join(map(provider, sources)) + n(len(queries)) + "".join(
        n(pos) + field(line.raw) for line, pos in queries)


def winners(line, pos, sources):
    _, _, _, left, right = focus(line, pos)
    hits = {}
    for key, j, name, _ in eligible(line, pos, sources):
        for lo in range(len(name) + 1):
            for hi in range(lo, len(name) + 1):
                middle = name[lo:hi]
                if left + middle + right == name:
                    entry = key, j, middle
                    hits[name] = min(hits.get(name, entry), entry)
    return sorted(hits.items())


def report(line, pos, hits):
    _, start, end, _, _ = focus(line, pos)
    out = f"matches {len(hits)}\n"
    for name, (key, j, middle) in hits:
        out += f"hit {field(name)} {key} {j} {field(middle)} {start} {end}\n"
    return out


def plain(word):
    return Line().word(("p", word)) if word else Line()


def overlap():
    queries = [(plain("abba"), i) for i in (2, 4)]
    sources = [(1, "x", commands("aba", "abba"))]
    return batch(queries, sources), "".join(report(l, p, winners(l, p, sources)) for l, p in queries)


def binary():
    from itertools import product
    names = ["".join(parts) for size in range(1, 5) for parts in product("ab", repeat=size)]
    queries = [(plain(name), p) for name in [""] + names for p in range(len(name) + 1)]
    assert len(names) == 30 and len(queries) == 129
    sources = [(5, "odd", commands(*names[1::2], "a", "a")),
               (1, "even", commands(*names[::2], "b", "b"))]
    return queries, sources


def matching():
    yield overlap()
    queries, sources = binary()
    for group, src in [(queries, sources), (all_positions(), SOURCES)]:
        yield batch(group, src), "".join(report(l, p, winners(l, p, src)) for l, p in group)


def all_positions():
    return [(line, pos) for line in routes() for pos in range(len(line.raw) + 1)
            if pos not in line.forbidden]


def splice(line, pos, name):
    _, start, end, _, _ = focus(line, pos)
    new = Line().word(("q", name)).raw
    result = line.raw[:start] + new + line.raw[end:]
    return f"edit {start + len(new)} {field(result)}\n"


def edits():
    extra = [(plain(""), 0),
             (Line().word(("p", "g"), ("q", "o")).spaces(1).word(("q", "a b")), 7),
             (Line().word(("q", "a"), ("p", "b")).spaces(1).word(("p", "x")), 2)]
    queries = all_positions() + extra
    for group, sources in [(queries, SOURCES), binary()]:
        out = ""
        for line, pos in group:
            hits = winners(line, pos, sources)
            out += f"matches {len(hits)}\n"
            for hit in hits:
                out += report(line, pos, [hit]).split("\n", 1)[1]
                out += splice(line, pos, hit[0])
        yield batch(group, sources, "E"), out
    yield batch([(Line().spaces(512), 0)], [(1, "x", commands("X"))], "E"), "error length 515\n"


def cases(stage):
    yield from inputs()
    if stage >= 2:
        yield from words()
    if stage >= 3:
        yield from positions()
    if stage >= 4:
        yield from routed()
    if stage >= 5:
        yield from matching()
    if stage >= 6:
        yield from edits()
    if stage >= 7:
        yield from scripts.rounds(sys.modules[__name__])
    if stage >= 8:
        yield from scripts.typing(sys.modules[__name__])
    if stage >= 9:
        yield from scripts.revisions(sys.modules[__name__])
    if stage >= 10:
        yield from scripts.applications(sys.modules[__name__])


def command(engine, path):
    return [COMPILER, "run", path, *LIB, "--engine", engine, "--grant", "input", "--grant", "out"]


def execute(cmd, data=b""):
    return subprocess.run(cmd, input=data, stdout=subprocess.PIPE, check=True, timeout=100).stdout


def compare(label, actual, expected):
    if actual != expected:
        diff = difflib.unified_diff(expected.decode().splitlines(True),
                                    actual.decode().splitlines(True), "expected", label, n=2)
        raise AssertionError("".join(diff)[:1500])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("native", "interpreter"))
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    args = parser.parse_args()
    TMP.mkdir(parents=True, exist_ok=True)
    tests = list(cases(args.through))
    data = b"".join((s if isinstance(s, bytes) else s.encode()) + b"\n" for s, _ in tests)
    expected = "".join(s + ".\n" for _, s in tests).encode()
    (TMP / "cases.in").write_bytes(data)
    (TMP / "expected").write_bytes(expected)
    rust = TMP / "comparison"
    execute(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", rust])
    shared = [(s, reply) for s, reply in tests if not isinstance(s, str) or s[0] != "S"]
    common = b"".join((s if isinstance(s, bytes) else s.encode()) + b"\n" for s, _ in shared)
    want = "".join(reply + ".\n" for _, reply in shared).encode()
    compare("rust", execute([rust], common), want)
    compare(args.engine, execute(command(args.engine, HERE / "main.vva"), data), expected)
    if args.through >= 5:
        import overlap
        overlap.verify(args.engine)
    if args.through >= 11:
        import speed
        speed.measure(sys.modules[__name__], args.engine, rust)
    if args.through >= 12:
        import controls
        controls.verify(sys.modules[__name__], args.engine)
    if args.through >= 13:
        import widths
        widths.verify(sys.modules[__name__], args.engine)
    print(f"complete through {args.through} {args.engine} {len(tests)}/{len(tests)} records, Rust {len(shared)} shared")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        sys.exit(f"failed {error}")
