"""Compare the command's complete output against an independent byte regex."""
import argparse
import os
from pathlib import Path
import re
import subprocess

HERE = Path(__file__).resolve().parent
CORE = [
    ("ab", ["", "a", "ab", "xba", "cabd"]),
    (".", ["", "A", "!", " ", "01"]),
    ("[a-cx]", ["x", "da", "d", "", "b"]),
    ("[^A-Z]+", ["ABC", "a", "aB", "", "9"]),
    ("a*b", ["aa", "b", "aaab", "acb", ""]),
    ("ab+c", ["ac", "abc", "abbc", "ab", "xabc"]),
    ("colou?r", ["colour", "color", "colo", "colouur", "xxcolor"]),
    ("ab|cd", ["a", "ab", "cd", "bc", "zcd"]),
    ("(a|b)*abbbb", ["ababbbb", "abbba", "abbbb", "bbabbbb", "b"]),
    ("(xy)+z?", ["x", "zy", "xyz", "xyxy", "zxxy"]),
    (r"a\.b", ["a.b", "axb", "ab", " a.b", ""]),
    ("(?i)[a-z]+99", ["XYZ99", "99", "x99", "Y9", "z999"]),
]


SPANS = [
    ("^a{2,4}$", "aaaa"), ("^a{2}$", "aaa"), ("a{2,}", "baaaa"),
    ("(ab){0,2}c", "bababc"), ("a|aa", "baa"), ("a{0}", "abc"),
    ("aba|a", "baba"), ("^$", ""), ("x$", "ax"), ("a*$", "bc"),
    ("^ab", "cab"), ("(ab|a)b", "abb"), ("(a|b)*abbbb", "ababbbb"),
]


def longest(p, text):
    # Force the end with a lookahead, preserving the real $ boundary.
    m = re.search(p, text)
    if m is None:
        return None
    pat = p.removeprefix("(?i)")
    for end in range(len(text), m.end() - 1, -1):
        test = f"(?:{pat})(?=.{{{len(text)-end}}}\\Z)"
        hit = re.compile(test, re.I if p.startswith("(?i)") else 0).match(text, m.start())
        if hit:
            return hit
    raise AssertionError((p, text))


def span(m):
    return f"{m.start()}-{m.end()}" if m else "-"


def cases(stage):
    for pattern, texts in CORE:
        for text in texts:
            yield ["bool", pattern, text], str(bool(re.search(pattern.encode(), text.encode()))).lower()


    if stage >= 2:
        for p, t in SPANS:
            yield ["span", p, t], span(re.search(p, t))
            yield ["long", p, t], span(longest(p, t))


    if stage >= 3:
        for p, t in SPANS + [
            ("(a+?)(a*)", "baaaa"), ("(a{1,3}?)(a)", "aaaa"),
            ("((ab)+)(c)?", "zabab"), ("(a??)(a)", "aa"),
            ("(x)|(ab)", "cab"), ("(.*?)(x)", "yyxzzx"),
            ("(a)?(b*)", ""), ("((a)|(b))+", "ba"),
        ]:
            m = re.search(p, t)
            groups = [m[0], *m.groups()] if m else []
            yield ["groups", p, t], span(m) + "".join("|" + ("~" if x is None else x) for x in groups)


    if stage >= 4:
        for p, t in SPANS + [("[a-z]+", "a123bcd  xx"), ("a*", "aaba"), ("..", "abcde")]:
            yield ["find", p, t], "".join("|" + m[0] for m in re.finditer(p, t) if m[0])


    if stage >= 5:
        pairs = [("(a|b)*abbbb", "ababbbb")]
        pairs.extend((args[1], args[2]) for args, _ in cases(4))
        for p, t in dict.fromkeys(pairs):
            yield ["dfa", p, t], str(bool(re.search(p, t))).lower()
            yield ["dfa-long", p, t], span(longest(p, t))
            yield ["long", p, t], span(longest(p, t))


    if stage >= 6:
        for p, t in [("a{20}z", "a" * 20 + "z"), ("(a|b)*ab{10}", "abab" + "b"*13)]:
            yield ["flush", p, t], "true " + str(bool(re.search(p, t))).lower()
            for mode in ("dfa-long", "long"):
                yield [mode, p, t], span(longest(p, t))


    if stage >= 7:
        for p, t in [("a+", "baaa"), ("(a|b)*abbbb", "ababbbb")]:
            for mode in ("reuse-dfa", "reuse-sim"):
                yield [mode, p, t], str(bool(re.search(p, "another input"))).lower() + "|" + longest(p, t)[0]


    if stage >= 8:
        for p, t in [("([a-z]+)([0-9]+)", "aa12 bb34"), ("(ab)(c)?", "ab abc!"),
                     ("(x)(y)", "abc"), ("(a*)(b?)", "aab"), ("(a+?)(a)", "aaaa")]:
            yield ["sub=$2:$$$1/$0", p, t], re.sub(p, r"\2:$\1/\g<0>", t)
            yield ["wrap=[ok=", p, t], re.sub(p, lambda m: "[ok=" + m[0] + "]", t)


def run(engine, stage):
    rows = list(cases(stage))
    cmd = [os.environ["VALVALIA_COMPILER"], "run", str(HERE / "main.vva"),
           "--engine", engine, "--grant", "args", "--grant", "out", "--"]
    proc = subprocess.run(cmd + [s for args, _ in rows for s in args],
                          stdout=subprocess.PIPE, timeout=45, check=True)
    expected = "".join(answer + "\n" for _, answer in rows).encode()
    if proc.stdout != expected:
        lines = proc.stdout.decode().splitlines()
        for i, (args, want) in enumerate(rows):
            got = lines[i] if i < len(lines) else None
            if got != want:
                raise AssertionError((i, args, want, got))
        raise AssertionError(proc.stdout[len(expected):])
    print(f"{engine} through {stage} complete {len(rows)}/{len(rows)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("engine", choices=["native", "interpreter"])
    ap.add_argument("--through", required=True, type=int)
    opts = ap.parse_args()
    run(opts.engine, opts.through)
