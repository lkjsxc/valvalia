#!/usr/bin/env python3
"""Inputs and wide references for the functions of library/float_math.vva.

usage: float-functions-witness.py inputs SEED > INPUTS
       float-functions-witness.py check INPUTS RESULTS RUST_RESULTS

An input is an operation byte and two little-endian binary64 operands; a
result is one 64-bit word. Operations from 64 on are the binary32 methods,
whose operands are exact binary32 values. References come from decimal
arithmetic with 70 digits, so each error is a real distance in ulps and not a
difference from another libm.
"""
import decimal
import math
import random
import struct
import sys
from decimal import Decimal

decimal.getcontext().prec = 70
decimal.getcontext().Emax = 10**9
decimal.getcontext().Emin = -(10**9)
NAMES = ["exp", "exp2", "exp_m1", "ln", "ln_1p", "log2", "log10", "powf", "hypot", "cbrt",
         "tan", "atan", "sinh", "cosh", "tanh", "asinh", "acosh", "atanh", "sin", "cos", "asin", "acos", "atan2"]
# Table-driven kernels with a two-part result: a rounding error and very little more.
PRECISE = ("exp", "exp2", "ln", "log2", "powf", "hypot", "cbrt")
LN2, LN10 = Decimal(2).ln(), Decimal(10).ln()


def arctangent(x):
    if x < 0:
        return -arctangent(-x)
    halvings = 0
    while x > Decimal("0.1"):
        x = x / (1 + (1 + x * x).sqrt())
        halvings += 1
    total, power, k = Decimal(0), x, 0
    while power and (total == 0 or abs(power) > abs(total) * Decimal(10) ** -72):
        total += power / (2 * k + 1) * (-1 if k & 1 else 1)
        power *= x * x
        k += 1
    return total * 2**halvings


PI = 4 * arctangent(Decimal(1))


def wide_pi():
    """Pi to 420 digits by Machin's formula, for reducing large arguments."""
    unity = 10**430

    def inverse(n):
        total = power = unity // n
        k, sign = 3, -1
        while power:
            power //= n * n
            total += sign * (power // k)
            k += 2
            sign = -sign
        return total
    return 4 * (4 * inverse(5) - inverse(239)), unity


PI_INTEGER, PI_UNITY = wide_pi()


def sine_cosine(x):
    numerator, denominator = abs(x).as_integer_ratio()
    # Quadrant and remainder from exact integers; 430 digits cover 2^1024.
    scaled = numerator * PI_UNITY * 2
    quadrant, rest = divmod(scaled, PI_INTEGER * denominator)
    r = Decimal(rest) / Decimal(PI_UNITY * denominator * 2)
    r /= 16
    s, c, term, k = Decimal(0), Decimal(0), Decimal(1), 0
    while abs(term) > Decimal(10) ** -90 or k < 4:
        if k % 2 == 0:
            c += term if k % 4 == 0 else -term
        else:
            s += term if k % 4 == 1 else -term
        k += 1
        term *= r / k
        if not term:
            break
    for _ in range(4):
        s, c = 2 * s * c, c * c - s * s
    s, c = [(s, c), (c, -s), (-s, -c), (-c, s)][quadrant % 4]
    return (-s if x < 0 else s), c


def small_exp_m1(x):
    if abs(x) > Decimal("0.01"):
        return x.exp() - 1
    total, term, k = Decimal(0), x, 1
    while term and abs(term) > abs(total) * Decimal(10) ** -72:
        total += term
        k += 1
        term *= x / k
    return total


def small_ln_1p(x):
    if abs(x) > Decimal("0.01"):
        return (1 + x).ln()
    return 2 * hyperbolic_arctangent(x / (2 + x))


def hyperbolic_arctangent(x):
    if abs(x) > Decimal("0.1"):
        return ((1 + x) / (1 - x)).ln() / 2
    total, power, k = Decimal(0), x, 1
    while power and (total == 0 or abs(power) > abs(total) * Decimal(10) ** -72):
        total += power / k
        power *= x * x
        k += 2
    return total


def reference(name, xf, yf):
    """The exact value of a finite in-domain case, or None for a special one."""
    if not math.isfinite(xf) or not math.isfinite(yf):
        return None
    x, y = Decimal(xf), Decimal(yf)
    if name in ("exp", "exp2", "sinh", "cosh") and abs(xf) > 1200 or name == "exp_m1" and xf > 1200:
        return None
    if name == "exp":
        return x.exp()
    if name == "exp2":
        return (x * LN2).exp()
    if name == "exp_m1":
        return small_exp_m1(max(x, Decimal(-200))) if x else None
    if name in ("ln", "log2", "log10"):
        return x.ln() / {"ln": 1, "log2": LN2, "log10": LN10}[name] if xf > 0 and xf != 1 else None
    if name == "ln_1p":
        return small_ln_1p(x) if xf > -1 and x else None
    if name == "powf":
        if xf == 0 or yf == 0 or abs(xf) == 1 or xf < 0 and yf != math.trunc(yf):
            return None
        exponent = y * abs(x).ln()
        if abs(exponent) > 1200:
            return None
        return exponent.exp() * (-1 if xf < 0 and int(yf) & 1 else 1)
    if name == "hypot":
        return (x * x + y * y).sqrt() if x or y else None
    if name == "cbrt":
        return (abs(x).ln() / 3).exp().copy_sign(x) if x else None
    if name in ("sin", "cos", "tan"):
        if not x:
            return None
        s, c = sine_cosine(xf)
        return {"sin": s, "cos": c, "tan": s / c}[name]
    if name == "atan":
        return arctangent(x) if x else None
    if name == "atan2":
        if not x or not y:
            return None
        angle = arctangent(abs(x) / abs(y))
        return (PI - angle if yf < 0 else angle).copy_sign(x)
    if name in ("asin", "acos"):
        if abs(xf) >= 1 or not x:
            return None
        angle = arctangent(x / ((1 - x) * (1 + x)).sqrt())
        return angle if name == "asin" else PI / 2 - angle
    if name == "sinh":
        return (small_exp_m1(x) - small_exp_m1(-x)) / 2 if x else None
    if name == "cosh":
        return (x.exp() + (-x).exp()) / 2
    if name == "tanh":
        if not x or abs(xf) > 400:
            return None
        t = small_exp_m1(2 * x)
        return t / (t + 2)
    if name == "asinh":
        return small_ln_1p(abs(x) + x * x / (1 + (1 + x * x).sqrt())).copy_sign(x) if x else None
    if name == "acosh":
        return small_ln_1p((x - 1) + ((x - 1) * (x + 1)).sqrt()) if xf > 1 else None
    return hyperbolic_arctangent(x) if 0 < abs(xf) < 1 else None


def inputs(seed):
    rng = random.Random(seed)
    edges = [0.0, -0.0, 1.0, -1.0, 2.0, -2.0, 0.5, -0.5, 3.0, -3.0, 1.0 + 2**-52, 1.0 - 2**-53, 1e-300, -1e-300,
             5e-324, -5e-324, 2.2250738585072014e-308, 1.7976931348623157e308, -1.7976931348623157e308,
             math.inf, -math.inf, math.nan, 709.78, 709.79, 710.4, 710.5, -745.13, -745.14, 1023.9999, 1024.0,
             -1074.5, -1075.0, -1022.5, 1e16, 9007199254740993.0, 0.1, 10.0, 1e22, 1e-20, -1e-20]

    def wide():
        return math.ldexp(rng.uniform(1, 2), rng.randint(-1070, 1022)) * rng.choice((1, -1))

    def near(limit):
        return rng.uniform(-limit, limit)
    pairs = {name: [(x, 0.0) for x in edges] for name in NAMES}
    for name in ("powf", "hypot", "atan2"):
        pairs[name] = [(x, y) for x in edges for y in edges]
    for _ in range(500):
        for name in NAMES:
            pairs[name].append((abs(wide()) if name in ("ln", "log2", "log10", "acosh") else wide(),
                                wide() if name in ("powf", "hypot", "atan2") else 0.0))
        for name in ("exp", "exp_m1", "sinh", "cosh"):
            pairs[name] += [(near(740), 0.0), (near(2), 0.0), (near(0.4), 0.0)]
        pairs["exp2"] += [(near(1074), 0.0), (near(2), 0.0)]
        pairs["tanh"] += [(near(22), 0.0), (near(1), 0.0)]
        for name in ("ln", "log2", "log10"):
            pairs[name] += [(rng.uniform(0.5, 2), 0.0), (1 + near(0.01), 0.0), (rng.uniform(0, 1000), 0.0)]
        pairs["ln_1p"] += [(rng.uniform(-1, 3), 0.0), (near(0.3), 0.0), (10.0 ** near(15), 0.0)]
        pairs["powf"] += [(rng.uniform(0, 10), near(20)), (rng.uniform(0.5, 1.5), near(900)),
                          (float(rng.randint(-40, 40)), float(rng.randint(-20, 20))), (rng.uniform(0, 300), 0.5),
                          (rng.uniform(0, 1), 2.2), (rng.uniform(0, 100), 1 / 3)]
        pairs["hypot"] += [(near(100), near(100)), (float(rng.randint(-99, 99)), float(rng.randint(-99, 99)))]
        pairs["cbrt"] += [(near(1000), 0.0), (float(rng.randint(-50, 50) ** 3), 0.0)]
        for name in ("tan", "sin", "cos"):
            pairs[name] += [(near(32), 0.0), (near(0.78), 0.0), (rng.randint(-99, 99) * math.pi / 4, 0.0)]
        pairs["atan"] += [(near(10), 0.0), (near(1), 0.0)]
        pairs["atan2"] += [(near(10), near(10))]
        pairs["asinh"] += [(near(10), 0.0), (near(1), 0.0)]
        pairs["acosh"] += [(rng.uniform(1, 2), 0.0), (rng.uniform(1, 100), 0.0)]
        for name in ("atanh", "asin", "acos"):
            pairs[name] += [(near(1), 0.0), (near(0.1), 0.0)]
    out = bytearray()
    for operation, name in enumerate(NAMES):
        for x, y in pairs[name]:
            out += struct.pack("<Bdd", operation, x, y)
    single = lambda x: struct.unpack("<f", struct.pack("<I", struct.unpack("<I", struct.pack("<f", x))[0]))[0]
    for operation, name in enumerate(NAMES):
        for x, y in pairs[name][:: 3]:
            x, y = (math.copysign(math.fmod(v, 1e30), v) if math.isfinite(v) and abs(v) > 1e38 else v for v in (x, y))
            out += struct.pack("<Bdd", 64 + operation, single(x), single(y))
    sys.stdout.buffer.write(out)


def check(paths):
    data, results, rust = (open(path, "rb").read() for path in paths)
    count = len(data) // 17
    assert count and len(results) == len(rust) == 8 * count, (count, len(results), len(rust))
    table, failed = {}, 0
    for i in range(count):
        operation, x, y = struct.unpack_from("<Bdd", data, 17 * i)
        got, host = (struct.unpack_from("<Q", words, 8 * i)[0] for words in (results, rust))
        single = operation >= 64
        name = NAMES[operation & 63]
        layout, width, digits, low = ("<f", "<I", 24, -149) if single else ("<d", "<Q", 53, -1074)
        value, wanted = (struct.unpack(layout, struct.pack(width, word))[0] for word in (got, host))
        row = table.setdefault(("f32::" if single else "f64::") + name, [0, 0, 0, 0.0, 0.0, None])
        row[0] += 1
        row[1] += got == host or value != value and wanted != wanted
        exact = reference(name, x, y)
        limit = Decimal(2) ** (128 if single else 1024)
        if exact is None or abs(exact) >= limit * (1 - Decimal(2) ** -(digits + 1)) or not exact:
            # Specials and overflow have one right answer, and the host has it.
            if not (got == host or value != value and wanted != wanted):
                failed += 1
                print(f"FAIL {name} single={single} x={x!r} y={y!r}: {value!r}, Rust {wanted!r}")
            continue
        exponent = max(math.frexp(float(exact))[1] - digits if float(exact) else low, low)
        ulp = Decimal(2) ** exponent
        if not math.isfinite(value):
            failed += 1
            print(f"FAIL {name} single={single} x={x!r} y={y!r}: {value!r}, exact {exact:.20g}")
            continue
        error = float(abs(Decimal(value) - exact) / ulp)
        row[2] += 1
        if math.isfinite(wanted):
            row[4] = max(row[4], float(abs(Decimal(wanted) - exact) / ulp))
        if error > row[3]:
            row[3], row[5] = error, (x, y)
    print("function      cases  equal to Rust  max ulp  Rust max ulp  worst input")
    for name, (total, same, _, error, host_error, worst) in sorted(table.items()):
        print(f"{name:12} {total:6} {100 * same / total:12.2f}% {error:9.4f} {host_error:9.4f}      {worst}")
        # Some of Rust's own formulas (atanh, tanh, log10) exceed 1.5 ulp. The library
        # uses the same ones, so it may be as far off but no further.
        bound = 0.55 if name.split("::")[-1] in PRECISE else max(1.5, host_error)
        if error > bound:
            failed += 1
            print(f"FAIL {name}: {error:.4f} ulp exceeds {bound:.4f}; Rust's largest is {host_error:.4f}")
    if failed:
        sys.exit(f"float-functions-witness: {failed} failures")


if sys.argv[1] == "inputs":
    inputs(int(sys.argv[2]))
else:
    check(sys.argv[2:5])
