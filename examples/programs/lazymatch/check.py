"""Compare the command's complete output against an independent byte regex."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile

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

    if stage >= 10:
        faults = (HERE / "fixtures/errors.tsv").read_text().splitlines()
        if len(faults) != 20:
            raise ValueError("expected twenty bad patterns")
        for row in faults:
            pattern, at, reason = row.split("\t")
            for mode in ("bool", "dfa"):
                yield [mode, pattern, ""], f"error {at} {reason}"

    if stage >= 11:
        for p, t in [
            ("a+b", "zaaaaa!aaaab"), ("[ab]+c", "zababxabc"), ("a+b", "zaaaa"),
            ("^a+b|aa$", "aaaa"), ("a+b|a$", "zaaaaa"), ("a{2}b", "zaaab"),
            ("a+b|ba", "zaaaaba"), ("ab*c", "zaabbbc"), ("a+b|^a+", "aaa"),
            ("(a+b|a{9}x)", "zaaaaaaaaaaaaaax"), ("(a|b)+c", "zabababab!ac"),
        ]:
            for mode in ("long", "dfa-long"):
                yield [mode, p, t], span(longest(p, t))

    if stage >= 12:
        for p, prefix, t in [
            ("(ticket-|tickled)", "tick", "tick!ticket-"),
            ("(cat|cat)nap", "catnap", "cat catnap"),
            ("(hello|hell)oworld", "hell", "hellooworld"),
            ("(abc)?de", "", "zzzde"),
            ("(abc){0}de", "de", "de"),
            ("(xy){2}z", "xyxyz", "xyxyxyz"),
            ("(xy){2,4}z", "xyxy", "xyxyxyz"),
            ("[x][y]x{2,}z", "xyxx", "xyxxz"),
            ("(?i)(ABC|abC)D", "abcd", "ABAbcD"),
            ("(?i)[^x]YZ", "", "xYzaYZ"),
            ("^token", "token", "xxxtoken"),
            ("ticket$", "ticket", "ticket!ticket"),
            ("aab", "aab", "aaaab"),
            ("aa[bc]x", "aa", "aaaabx"),
            ("a*?b", "", "xyzb"),
            ("a{65}b", "a" * 64, "a" * 64 + "b"),
            ("(a|)b", "", "zzb"),
            ("(x|xyz)+", "x", "zxyz"),
            ("a{0,1}a", "", ""),
        ]:
            yield ["prefix", p, t], prefix
            for mode in ("long", "dfa-long"):
                yield [mode, p, t], span(longest(p, t))
            for mode in ("bool", "dfa"):
                yield [mode, p, t], str(bool(re.search(p, t))).lower()
            yield ["span", p, t], span(re.search(p, t))

    if stage >= 13:
        for p, t in [("(a)(b)?", "ab-a"), ("([A-Z])([0-9]+)", "A2-B345"),
                     ("(a)|(b)", "abba"), ("(x*)", "xxy")]:
            rows = [[m[0], *m.groups()] for m in re.finditer(p, t)]
            expected = "".join("|" + "".join((cell or "") + "," for cell in row) for row in rows)
            yield ["collected", p, t], expected


def grep_cases():
    for engine in ["--sim", "--dfa"]:
        for flags, p, files in [
            ("n", "(?i)note", ["alpha.txt", "beta.txt"]),
            ("c", "[0-9]+", ["alpha.txt", "beta.txt"]),
            ("nv", "^N", ["alpha.txt"]),
            ("no", "[0-9]+", ["alpha.txt", "beta.txt"]),
            ("o", "1|123", ["beta.txt"]),
            ("vc", "^$", ["alpha.txt"]),
        ]:
            expected = []
            for name in files:
                label = name + ":" if len(files) > 1 else ""
                count = 0
                for i, line in enumerate((HERE / "fixtures" / name).read_text().splitlines(), 1):
                    if bool(re.search(p, line)) == ("v" in flags):
                        continue
                    count += 1
                    if "c" in flags:
                        continue
                    prefix = label + (f"{i}:" if "n" in flags else "")
                    if "o" in flags:
                        while line:
                            m = longest(p, line)
                            if not m:
                                break
                            expected.append(prefix + m[0])
                            line = line[m.end():]
                    else:
                        expected.append(prefix + line)
                if "c" in flags:
                    expected.append(label + str(count))
            yield [engine, "-" + flags, p, *files], "".join(x + "\n" for x in expected).encode()


def check(cmd, stage):
    rows = list(cases(stage))
    proc = subprocess.run(cmd + ["--table"] + [s for args, _ in rows for s in args],
                          stdout=subprocess.PIPE, timeout=160, check=True)
    expected = "".join(answer + "\n" for _, answer in rows).encode()
    if proc.stdout != expected:
        lines = proc.stdout.decode().splitlines()
        for i, (args, want) in enumerate(rows):
            got = lines[i] if i < len(lines) else None
            if got != want:
                raise AssertionError((i, args, want, got))
        raise AssertionError(proc.stdout[len(expected):])
    count = len(rows)
    if stage >= 9:
        for args, answer in grep_cases():
            got = subprocess.check_output(cmd + args, timeout=60)
            if got != answer:
                raise AssertionError((args, answer, got))
            count += 1
    return count


def run(engine, stage):
    cc = os.environ["VALVALIA_COMPILER"]
    root = HERE.parents[2] / "target"
    root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as temp:
        ir = Path(temp) / "main.vvair"
        subprocess.run([cc, "ir", HERE / "main.vva", "-o", ir], timeout=120, check=True)
        cmd = [cc, "run", ir, "--engine", engine, "--grant", "args", "--grant", "out"]
        empty = Path(temp) / "empty"
        empty.mkdir()
        files = HERE / "fixtures" if stage >= 9 else empty
        count = check([*cmd, "--grant", f"files={files}", "--"], stage)
        if stage >= 11:
            from speed import measure
            count += measure(engine, HERE / "bench.vva", root)
        if stage >= 13:
            from ownership import checks
            count += checks(cc, engine, Path(temp))
        if stage >= 14:
            import mutation
            import parallel
            count += mutation.check(cc, engine, ir, Path(temp))
            count += parallel.compare(cmd, Path(temp) / "eight")
            if engine == "native":
                count += parallel.native_threads(cc, ir, Path(temp))
    planned = [60, 86, 107, 123, 372, 378, 382, 392, 404, 444, 476, 590, 606, 616]
    expected = planned[stage - 1] + (2 if stage == 14 and engine == "native" else 0)
    if count != expected:
        raise AssertionError(f"incomplete stage {stage}: {count}/{expected}")
    print(f"{engine} through {stage} complete {count}/{expected}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("engine", choices=["native", "interpreter"])
    ap.add_argument("--through", required=True, type=int, choices=range(1, 15))
    opts = ap.parse_args()
    run(opts.engine, opts.through)
