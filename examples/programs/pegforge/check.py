"""Run cumulative differential checks from the project root."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile
from generate import expressions, configurations
import speed
import refusals
import workers

EXPRS = expressions()
CONFIGS = configurations()
GENERATED = EXPRS | CONFIGS

HERE = Path(__file__).resolve().parent
COMPILER = os.environ["VALVALIA_COMPILER"]
STAGES = [
    ["L", "La", "Lab", "Labc", "D", "D4", "D98", "Dx", "E", "Ez", "Tab", "Ta"],
    ["S", "Sa", "Sab", "Sabc", "Sab7", "Sab0tail"],
    ["Cac", "Cab", "Ca", "Cx", "C", "Cacz", "Fabc"],
    [op + s for op in "PNB" for s in ("", "a", "ab", "ac", "abc")],
    [op + s for op in "?*+" for s in ("", "a", "aaa!", "bb", "~tail")],
    ["RA=(A)|x:((x))", "RA=(A)|x:(x", "RA=Ax|y:y", "RA=B;B=C;C=A:",
     "RA=BA;B=:b", "RA=x;B=C:x", "RA=BB;B=x:xx", "RA=x;A=a:x",
     "RA=aA|:aaa", "RA=x:xy", "RA=x;B=C;C=B:x"],
    list(EXPRS) + ["X" + s for s in (
        "1+2*3", "  10 - 3 - 2 ", "7/-3", "-(-4)", "42/0", "1+2/0",
        "9223372036854775807", "9223372036854775808", "9223372036854775807+1",
        "(-9223372036854775807-1)/-1", "-(-9223372036854775807-1)",
        "9999999999*9999999999", "8/4/2", "0-3*--2", "001", "2-(3+4)")],
    list(CONFIGS) + ["K{a:0,a:1}", "K{a:{b:1,b:2}}", "K { _k0: [1, 2] } ", "K{a:1,A:2}"],
    ["X", "X1 +", "X(1+2", "X1 2", "X2 *\n  +", "X(\n-)", "X-\n\n ",
     "K[1 2]", "K{a:1 b:2}", "K{a:\n }", "K[1,]", 'K"bad\\x"', 'K"bad',
     "K{\nx 1}", "K{,}", 'K"雪" 1', "K[\n\t", 'K"a\nb"', "K[]x", "K",
     "RA=abc|abd|abe|abc:ab?", "RA=abx|ay:ab!", "RA=B|C;B=x;C=y:z",
     "Habd", "Habc", "H", "Hy", "Hz"],
]


PREFIXES = [
    "A=Bx|By;B=abc:abcy", "A=Bx|By;B=abc:abcz",
    "A=Bx|By;B=abc:abcx", "A=Bx|By;B=abc:abdz",
    "A=BC|BD;B=abc;C=x;D=y:abcy", "A=AB:x",
]
STAGES.append([op + body for body in PREFIXES for op in "Rr"] +
              [s[0].lower() + s[1:] for stage in STAGES[5:9]
               for s in stage if s[0] in "XKR"] +
              ["Z" + s for s in PREFIXES[:4]])


STAGES.append([op + body for op in "Rr" for body in (
    "A=ab+c?:abbc", "A=ab*c:ac", "A=ab*bc:abbc", "A=ab?:a", "A=ab+:a",
    "A=&BB;B=abc:abc", "A=!Bz|y;B=abc:abd", "A=B*;B=:x",
    "A=B?A;B=z:z", "A=&A:x", "A=B+;B=(A)|x:xx(x)", "A=abcd:ab",
    "A=abcd:abcd", "A=abcde|abcde:abx")])

STAGES.append([])  # Compile-only ownership fixtures.

STAGES.append([op + source for op in "Rr" for source in (
    "A=abc|a:ab!", "A=Bx;B=abc|a:ab?", "A=&Bz;B=abc|a:ab?",
    "A=&BBz;B=abc|a:ab?", "A=Bx|By;B=abc|ab:ab?", "A=Bx|By;B=abc|ab:aby")])

STAGES[-1].extend([op + text for op in "Kk" for text in (
    r'"\u0041\u0000\t"', r'"\u96eA"', r'"\ud83d\ude00"', r'"\uDBFF\uDFFF"',
    r'"\uD800x"', r'"\uD800\u0041"', r'"\uDC00"', r'"\u00g0"', r'"\u12', r'"\b\f\/"')])


STAGES[-1].extend([op + body for op in "Rr" for body in (
    "A=[a-zA-Z_][0-9a-z_]*$:Ab2", "A=[a-zA-Z_][0-9a-z_]*$:Ab!",
    "A=[^0-9]+:xyz", "A=[^0-9]:雪", "A=..$:雪λ", "A=..$:雪",
    "A=BB;B=[0-9]:01", r"A=\x41\x3a\x3b\x7c:A:;|", r"A=[\x41-\x5a]+:AB",
    "A=[z-a]:", "A=[a:", "A=[]:", "A=$A:", "A=$*:", "A=+a:", "A=!:")])


STAGES[-1].extend(["Vab:ab", "Vab1:ab2", "Vax:ab", "Vab:a", "U", "U雪",
                   "X" + "+".join(str(i) for i in range(128))])

# Boundary controls have explicit expected results. Rust has no session
# limits, so these run beside the differential cases.
LIMITS = {
    "K" + " " * 8190 + "1": "num-1@8190:8191 keys",
    "K" + " " * 8191 + "1": "request limit",
    "X" + "-" * 510 + "1": "err 510 1:511 depth-limit",
    "rA=B*|x;B=:x": "err 0 1:1 progress",
    "r" + ";".join(chr(65+i) + "=" + chr(66+i)*2 for i in range(16)) + ";Q=:": "tree limit",
}


def output(cmd):
    return subprocess.check_output(cmd, timeout=120, text=True).splitlines()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, len(STAGES)+1), required=True)
    args = parser.parse_args()
    cases = sum(STAGES[:args.through], [])
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target") as work:
        oracle = Path(work) / "oracle"
        subprocess.run(["rustc", "--edition=2021", HERE / "oracle.rs", "-o", oracle],
                       check=True, timeout=30)
        expected = output([oracle, *cases])
        if args.through >= 13:
            cases.extend(LIMITS)
            expected.extend(LIMITS.values())
        (Path(work) / "expected.txt").write_text("\n".join(expected) + "\n")
        actual = output([COMPILER, "run", HERE / "main.vva", "--engine", args.engine,
                         "--grant", "args", "--grant", "out", "--", *cases])
        for request, want, got in zip(cases, expected, actual, strict=True):
            if request in GENERATED and want != GENERATED[request]:
                raise SystemExit(f"{request!r} constructed {GENERATED[request]!r}, Rust {want!r}")
            if want != got:
                raise SystemExit(f"{request!r} expected {want!r}, got {got!r}")
        if args.through >= 11:
            speed.run(COMPILER, args.engine, oracle)
        if args.through >= 12:
            refusals.run(COMPILER, Path(work))
        if args.through >= 13:
            workers.run(COMPILER, args.engine, oracle, Path(work))
        print(f"{args.engine} through {args.through} PASS {len(cases)} requests")


if __name__ == "__main__":
    main()
