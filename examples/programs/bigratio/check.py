"""Deterministic batch oracle. Keep both sides under target for replay."""
import argparse
from fractions import Fraction
from constants import references
import math
import os
from pathlib import Path
import random
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
WORK = ROOT / "target" / "bigratio"
BASE = 10**9
if hasattr(sys, "set_int_max_str_digits"):
    sys.set_int_max_str_digits(50000)


def limbs(x):
    parts = []
    while x:
        x, digit = divmod(x, BASE)
        parts.append(str(digit))
    return ",".join(parts) or "0"


def diagnostics(stage):
    rng = random.Random(422030)
    values = [0, 1, BASE-1, BASE, BASE**17-1, BASE**17]
    pairs = [(a, b) for a in values for b in values]
    pairs.extend((rng.getrandbits(i), rng.getrandbits(513-i)) for i in range(0, 513, 13))
    for a, b in pairs:
        yield f"limbs {limbs(a)} {limbs(b)}", f"{limbs(a+b)} {limbs(abs(a-b))}"
    if stage < 2:
        return
    for size in [1, 7, 8, 9, 10, 33, 102, 5000]:
        n = rng.randrange(10**(size-1), 10**size)
        for s in (str(n), hex(n).upper()):
            yield "text " + s, f"{n} {n:#x}"
    for s in ["000", "0x00000", "00000123", "0X000FE"]:
        n = int(s, 16 if "X" in s.upper() else 10)
        yield "text " + s, f"{n} {n:#x}"
    yield "text 0x", "digit 2"
    yield "text 001z", "digit 3"
    if stage < 3:
        return
    operands = [(0, 17), (BASE**25-1, BASE**25-1), (BASE**47, BASE**48+1)]
    for m, n in [(23, 23), (24, 24), (25, 24), (50, 51), (49, 24)]:
        operands.append((rng.randrange(BASE**(m-1), BASE**m),
                         rng.randrange(BASE**(n-1), BASE**n)))
    for a, b in operands:
        for op in ("school", "mul"):
            yield f"{op} {a} {b}", str(a*b)
    if stage < 4:
        return
    correction = (HERE / "fixtures/correction.txt").read_text().split()
    for a, b in [tuple(map(int, correction)), (0, 1), (1, 2), (BASE, BASE),
                 (BASE**7-1, BASE**2+1), (BASE**8, BASE-1),
                 (BASE**3-2, BASE**2-1)] + [
                     (rng.randrange(BASE**(i+3)), rng.randrange(1, BASE**i))
                     for i in range(1, 24)]:
        q, r = divmod(a, b)
        yield f"divrem {a} {b}", f"{q} {r}"
    yield "divrem 18 0", "zero"
    if stage < 5:
        return
    for i, (a, b) in enumerate([(0, -1), (-1, 3), (21, -7), (-21, -5),
                                (BASE**5+1, BASE**2-7), (1-BASE**5, 13),
                                (-BASE**4, -BASE), (45, -200), (-17, 5)]):
        k = [0, 1, 28, 29, 30, 75, 150, 60, 2][i]
        t = abs(a)//abs(b) * (-1 if a*b < 0 else 1)
        values = [a+b, a-b, a*b, a//b, a%b, a<<k, a>>k, t, a-b*t, -a]
        yield f"int {a} {b} {k}", " ".join(map(str, values))
    yield "int 0 0 1", "zero"
    yield "int 5 1 4294967296", "width"
    yield "int 5 1 -1", "width"
    if stage < 6:
        return
    for a, b in [(0, 0), (0, -7), (-9, 0), (18, 27), (-21, -13),
                 (34 << 80, -75 << 80), (BASE**5-1, BASE**3-1),
                 (9876543210123456789, -123456789)]:
        u, v = abs(a), abs(b)
        x, y, s, t = 1, 0, 0, 1
        while v:
            q, r = divmod(u, v)
            u, v, x, y, s, t = v, r, s, t, x-q*s, y-q*t
        x *= -1 if a < 0 else 1
        y *= -1 if b < 0 else 1
        assert a*x+b*y == math.gcd(a, b) == u
        yield f"gcd {a} {b}", f"{u} {x} {y}"
    if stage < 7:
        return
    for p, q, r, s, k in [(2, -6, 6, 9, 23), (0, 2, 0, 1, 10), (-4, -2, 8, 4, 0),
                           (-7, 3, 1, 2, 1), (1, -101, 0, -4, 2),
                           (BASE**3+3, 9, BASE**2, -21, 15)]:
        a, b = Fraction(p, q), Fraction(r, s)
        scaled = int(a*10**k)
        digits = str(abs(scaled)).zfill(k+1)
        fixed = ("-" if scaled < 0 else "") + (digits[:-k]+"."+digits[-k:] if k else digits)
        result = [a, b, (a>b)-(a<b), a+b, a-b, a*b, a/b if b else "zero", fixed]
        yield f"ratio {p}/{q} {r}/{s} {k}", " ".join(map(str, result))
    yield "ratio 1/0 2/3 4", "zero"
    if stage < 8:
        return
    for a, e, m in [(-4, 0, 1), (0, 0, 8), (2, -3, 17), (12, -2, 18),
                    (-31, 13, 65), (BASE**4-71, 123, BASE**3+9), (19, 10001, 29)]:
        unit = math.gcd(a, m) == 1
        inv = pow(a, -1, m) if unit else "none"
        power = pow(a, e, m) if e >= 0 or unit else "none"
        yield f"mod {a} {e} {m}", f"{(a+e)%m} {a*e%m} {inv} {power}"
    yield "mod 3 5 0", "modulus"
    for a, b, e in [(3, 2, -4), (0, -4, -1), (5, 3, 7), (-1, 7, -3), (0, 1, 0)]:
        f = Fraction(a, b)
        i = a**e if e >= 0 else (int(a**e) if abs(a)==1 else "none")
        z = f**e if a or e >= 0 else "zero"
        yield f"power {a} {b} {e}", f"{a+b} {a*b} {f+b} {f*b} {i} {z}"


def cases(stage):
    for line, expected in diagnostics(stage):
        yield ":" + line, expected
    if stage < 9:
        return
    x = Fraction(13, 7)
    for line, expected in [
            ("x = (0xA + 3) / 7", x), ("y = x", x),
            ("x = x * x", x*x), ("x - y", x*x-x),
            ("int = 12", 12), ("int + 0Xf", 27),
            ("-2^2", -4), ("2 ** 3 ^ 2", 512),
            ("-2^-3", Fraction(-1, 8)), ("(-2)^2", 4),
            ("double(triple(y))", 6*x), ("floor(-y)", -2),
            ("-y // (4/3)", -x//Fraction(4, 3)),
            ("y % (-4/3)", x%Fraction(-4, 3)),
            ("decimal 4 -1/3", "-0.3333"), ("decimal 3 2", "2.000")]:
        yield line, str(expected)
    # The vertical bar marks the first offending byte, including EOF.
    for marked, error in [
            ("y = 42 |/ (2 - 2)", "zero"), ("|missing + 1", "name"),
            ("x = 1 |2", "trailing"), (" |2 = 3", "target"),
            ("a = 0xF|G", "digit"), ("(2+5|", "close"), ("3 + |)", "operand"),
            ("1 |@ 3", "character"), ("3|^(1/2)", "exponent"),
            ("0 |** -2", "zero"), ("|sqrt(4)", "function"),
            ("decimal 10 3 |/ 0", "zero"), ("decimal |x 1", "precision"),
            ("  12 + |", "operand"), ("1 + |λ", "character")]:
        before, after = marked.split("|")
        yield before + after, f"error {error} {len(before.encode())}"
    yield "x", str(x*x)
    yield "y", str(x)
    if stage < 10:
        return
    for name, expected in references(2000).items():
        fixture = (HERE / "fixtures" / (name+".txt")).read_text()
        assert fixture == expected+"\n"
        for k in [0, 9, 36, 2000]:
            yield f":{name} {k}", expected[:k+2] if k else expected[0]
        yield f":{name} 4001", "precision"
    if stage < 13:
        return
    for line, value in [
            ("factorial(0)", 1), ("factorial(37)", math.factorial(37)),
            ("product(13,18)", math.prod(range(13,19))), ("product(5,4)", 1),
            ("factorial(24)/factorial(20)", math.prod(range(21,25))),
            ("gcd(-100, 35)", math.gcd(-100,35)),
            ("lcm(-28, 42)", math.lcm(-28,42)), ("lcm(0,0)", 0),
            ("invmod(-7, 31)", pow(-7,-1,31)),
            ("powmod(2, -3, 17)", pow(2,-3,17)),
            ("powmod(gcd(28, 18), 100, 739)", pow(2,100,739)),
            ("abs(-y)", x), ("ceil(-y)", math.ceil(-x)), ("trunc(-y)", int(-x)),
            ("numerator(-y)", (-x).numerator), ("denominator(y)", x.denominator),
            ("compare(-1/2, -4/7)", 1), ("compare(y,y)", 0),
            ("compare(1, 2)", -1), ("shl(-7,48)", -7<<48), ("shr(-31,3)", -31>>3),
            ("quot(-19,7)", -2), ("rem(-19,7)", -5),
            (":limbs 1000000000 1", "argument 1"),
            (":mul 5 0xZ", "argument 2"), (":gcd 2", "arity"),
            (":int a b c", "argument 1"), (":power 1 0 1", "zero"),
            (":pi -1", "argument 1"), (":notacommand", "unknown")]:
        yield line, str(value)
    for marked, error in [
            ("invmod(|14,21)", "nonunit"), ("powmod(3,4,|0)", "modulus"),
            ("powmod(|2,-1,4)", "nonunit"), ("rem(1, |0)", "zero"),
            ("gcd(4,|1/3)", "integer"), ("|abs()", "arity"),
            ("|compare(5,6,7)", "arity"), ("factorial(|-1)", "width"),
            ("gcd(12, |)", "operand"), ("shl(1,|4294967296)", "width")]:
        before, after = marked.split("|")
        yield before+after, f"error {error} {len(before.encode())}"
    for factors, product in [
            ("", 1), ("-7", -7), ("1..=512", math.factorial(512)),
            ("3..=20,0x11 -5,8..=15", math.prod(range(3, 21))*17*-5*math.prod(range(8, 16))),
            ("0x1000000000000000 -0xAB,0,13", 0),
            ("4294967294..=4294967295", (2**32-2)*(2**32-1)),
            ("3,bar 42,oops", "factor 1"), ("2..=5 7..=3", "factor 4")]:
        for name in ["tree", "serial"]:
            yield f":{name} {factors}", str(product)


def batch(engine, stage):
    WORK.mkdir(exist_ok=True, parents=True)
    tests = list(cases(stage))
    data, expected = (("".join(row[i] + "\n" for row in tests)).encode() for i in (0, 1))
    (WORK / "input.txt").write_bytes(data)
    (WORK / "expected.txt").write_bytes(expected)
    cmd = [os.environ["VALVALIA_COMPILER"], "run", str(HERE / "main.vva"),
           "--engine", engine, "--grant", "input", "--grant", "out"]
    if stage >= 13:
        cmd.extend(["--grant", "threads=2"])
    result = subprocess.run(cmd, cwd=ROOT, input=data, stdout=subprocess.PIPE, timeout=300)
    (WORK / f"{engine}.txt").write_bytes(result.stdout)
    result.check_returncode()
    if result.stdout != expected:
        actual = result.stdout.splitlines(keepends=True)
        for i, line in enumerate(expected.splitlines(keepends=True)):
            if i >= len(actual) or line != actual[i]:
                raise ValueError((i+1, tests[i][0][:90], line[:120], actual[i:i+1][0][:120] if i < len(actual) else None))
        raise ValueError("extra output")
    print(f"{engine} through {stage} values complete {len(tests)}/{len(tests)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 14), default=13)
    parser.add_argument("--part", choices=["values", "timings", "controls", "threads"])
    args = parser.parse_args()
    parts = {"values": 1, "timings": 11, "controls": 12, "threads": 13}
    if args.part and parts[args.part] > args.through:
        parser.error("the selected part is outside the stage range")
    if args.part in (None, "values"):
        batch(args.engine, args.through)
    if args.through >= 11 and args.part in (None, "timings"):
        from speed import measure
        measure(args.engine)
    if args.through >= 12 and args.part in (None, "controls"):
        from mistakes import verdicts
        verdicts(args.engine)
    if args.through >= 13 and args.engine == "native" and args.part in (None, "threads"):
        from threads import probe
        probe()
    elif args.part == "threads" and args.engine != "native":
        parser.error("thread observation needs native execution")
