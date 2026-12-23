#!/usr/bin/env python3
"""Print the two byte tables of library/float_math.vva.

usage: float-tables.py POW_DATA_C EXP_DATA_C
The inputs are src/math/pow_data.c and src/math/exp_data.c of musl 1.2.5,
which are the tables of Arm's optimized-routines (MIT).
"""
import re
import struct
import sys

HEX = r"-?0x[0-9a-f.]+p[+-]?\d+"
pow_text, exp_text = (open(path).read() for path in sys.argv[1:3])
rows = re.findall(rf"^A\(({HEX}|-?0x[0-9a-f.]+), ({HEX}|0x0p0), ({HEX}|0x0p0)\)", pow_text, re.M)
assert len(rows) == 128, len(rows)
log = b"".join(struct.pack("<d", float.fromhex(value)) for row in rows for value in row)
body = exp_text[exp_text.index(".tab = {"):]
words = re.findall(r"0x[0-9a-f]+|(?<=\n)0x0", body)
assert len(words) == 256, len(words)
exp = b"".join(struct.pack("<Q", int(word, 16)) for word in words)


def literal(data):
    return 'b"' + "".join(f"\\x{byte:02x}" for byte in data) + '"'


print("/// 1/c, then log(c) as a rounded head and its tail, for 128 intervals.")
print(f"static LOG_TABLE: &[u8] = {literal(log)};")
print("/// The relative tail and the scale bits of 2^(k/128).")
print(f"static EXP_TABLE: &[u8] = {literal(exp)};")
