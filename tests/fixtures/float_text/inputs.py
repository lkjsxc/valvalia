# Writes parse inputs: exact midpoints between adjacent floats, their
# neighbours one unit in the last decimal place away, and random decimals.
import random, struct, sys
from decimal import Decimal, getcontext
getcontext().prec = 2000
random.seed(int(sys.argv[1]))
def f64(bits): return struct.unpack('<d', struct.pack('<Q', bits))[0]
def f32(bits): return struct.unpack('<f', struct.pack('<I', bits))[0]
out = []
def midpoint_strings(lo, hi):
    mid = (Decimal(lo) + Decimal(hi)) / 2
    text = format(mid, 'f')
    out.append(text)
    # Nudge the last digit both ways.
    digits = text.rstrip('0')
    out.append(digits + '1')
    s = format(mid - Decimal(10) ** (-(len(digits.split('.')[1]) + 5) if '.' in digits else -5), 'f')
    out.append(s)
for _ in range(60):
    e = random.choice([0, 1, 2, random.randrange(1, 2046), 2045, 2046])
    m = random.randrange(0, 1 << 52) if random.random() < .7 else random.choice([0, 1, (1 << 52) - 1])
    bits = (e << 52) | m
    if bits + 1 >= 0x7ff0000000000000: continue
    midpoint_strings(f64(bits), f64(bits + 1))
for _ in range(40):
    e = random.choice([0, 1, random.randrange(1, 254), 253, 254])
    m = random.randrange(0, 1 << 23)
    bits = (e << 23) | m
    if bits + 1 >= 0x7f800000: continue
    midpoint_strings(f32(bits), f32(bits + 1))
for _ in range(150):
    n = random.randrange(1, 25)
    digits = ''.join(random.choice('0123456789') for _ in range(n))
    point = random.randrange(0, n + 1)
    text = digits[:point] + '.' + digits[point:] if random.random() < .7 else digits
    if random.random() < .6: text += random.choice('eE') + random.choice(['', '+', '-']) + str(random.randrange(0, 340))
    if random.random() < .3: text = random.choice('+-') + text
    out.append(text)
out += ['1e309', '1.7976931348623157e308', '1.7976931348623158e308', '1.7976931348623159e308',
        '2.4703282292062327e-324', '2.4703282292062328e-324', '4.9406564584124654e-324', '1e-400',
        '3.4028235677973366e38', '3.4028235e38', '3.402823567797337e38', '7.006492321624085e-46', '7.006492321624086e-46',
        '0.000000000000000000000000000000000000000000000000000000000000000000001', '1' + '0' * 400 + 'e-400',
        '9007199254740993', '9007199254740992.5', '16777217', '0.1', '.5', '5.', '-0', '+0.0e0',
        'inf', '-Infinity', 'NaN', '-nan', 'INFINITY', '', '.', 'e5', '1e', '1e+', '+', '-', '1_0', ' 1', '1 ', '0x10', 'nan(1)',
        '1.5e3.0', '--1', '1..2', 'infinit', 'in', '1e99999999999999999999', '1e-99999999999999999999', '0e99999999999']
for line in out: print(line)
