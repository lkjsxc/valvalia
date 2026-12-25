"""Local x86-64 rules for two argmax paths. No input bytes are executed here."""

import struct

from layout import TRAP, destination, relative_edges

MOD = 1 << 64


class Refused(ValueError):
    pass


def require(ok, reason):
    if not ok:
        raise Refused(reason)


def exits(code, pc, line, error):
    # Short vocabulary: Jcc rel32 over three MOV r32,imm32 and a JMP rel32.
    require(code[pc] == 0x0F and code[pc + 1] in (0x82, 0x83, 0x86, 0x87), "Jcc")
    require(destination(code, pc + 6) == pc + 28, "normal target")
    p = pc + 6
    writes = {}
    for _ in range(3):
        high = code[p] == 0x41
        p += int(high)
        require(0xB8 <= code[p] <= 0xBF, "mov32")
        reg = 8 * high + code[p] - 0xB8
        writes[reg] = int.from_bytes(code[p + 1:p + 5], "little")
        p += 5
    require(writes == {14: line, 15: 1, 0: error}, "trap arguments")
    require(code[p] == 0xE9 and destination(code, p + 5) == TRAP, "trap target")
    return code[pc + 1]


def taken(cc, cf, zf):
    return {0x82: cf, 0x83: not cf, 0x86: cf or zf, 0x87: not cf and not zf}[cc]


def read(code, a, line=10):
    # Inputs RAX=i, R11=n, R10=base. CMP computes flags of i-n.
    if code[a:a + 3] == bytes.fromhex("44 39 d8"):
        # CMP eax,r11d. Even the old valid i=0, n=2^32 takes the trap.
        i, n = 0, 1 << 32
        cf = (i & 0xFFFFFFFF) < (n & 0xFFFFFFFF)
        require(taken(exits(code, a + 3, line, 3), cf, True) == (i < n), "narrow guard")
    require(code[a:a + 3] in (b'\x4c\x39\xd8', b'\x49\x3b\xc3'), "cmp64")
    cc = exits(code, a + 3, line, 3)
    # All unsigned word pairs belong to exactly one row.
    for less, equal in [(True, False), (False, True), (False, False)]:
        require(taken(cc, less, equal) == less, "bounds predicate")

    # MOV ecx,step; IMUL rax,rcx; ADD r10,rax; MOV rsi,r10; MOV r8[d],[rsi].
    p = a + 31
    require(code[p] == 0xB9, "scale")
    step = int.from_bytes(code[p + 1:p + 5], "little")
    require(code[p + 5:p + 15] == bytes.fromhex("48 0f af c1 49 01 c2 4c 89 d6"), "address")
    require(code[p + 15] in (0x44, 0x4C) and code[p + 16:p + 18] == b'\x8b\x06', "load")
    width = 8 if code[p + 15] == 0x4C else 4
    # Match coefficients of the address base + step*i and the read extent.
    # With base + 4*n <= 2^64 and i<n, the low product and sum are exact.
    require(step == 4, "wrong stride")
    require(width == 4, "wrong width")


def increment(code, a):
    # R15=x. MOV r8d,k; MOV r9,r15; MOV rax,r9; MOV rcx,r8; ADD rax,rcx.
    require(code[a:a + 2] == b'\x41\xb8', "mov constant")
    k = int.from_bytes(code[a + 2:a + 6], "little")
    require(code[a + 6:a + 15] == bytes.fromhex("4d 89 f9 4c 89 c8 4c 89 c1"), "operand")
    require(code[a + 15:a + 18] in (b'\x48\x01\xc8', b'\x48\x03\xc1'), "add64")
    cc = exits(code, a + 18, 14, 1)
    # MOV r8,rax; MOV r15,r8 on success.
    require(code[a + 46:a + 52] == bytes.fromhex("49 89 c0 4d 89 c7"), "result register")
    # Cut at both wrap points and isolate each possible zero. Flags are
    # constant per half-open interval and the result is affine with slope 1.
    cuts = sorted({0, 1, MOD - k, min(MOD, MOD - k + 1), MOD - 1, MOD})
    for lo in cuts[:-1]:
        carry = lo + k >= MOD
        delta = k - MOD * carry
        normal = taken(cc, carry, lo + delta == 0)
        require(normal == (lo < MOD - 1), "overflow predicate")
        if normal:
            require(delta == 1, "wrong result")


def check(code, r, a):
    require(0 <= r < r + 49 <= a and a + 52 <= len(code), "extent")
    read(code, r)
    increment(code, a)
    edges = {(src, dst) for src, dst in relative_edges(code)
             if r <= dst < r + 49 or a <= dst < a + 52}
    require(edges == {(r + 3, r + 31), (a + 18, a + 46),
                      (a - 0x58, a), (a - 5, a)}, "entry")


def run(code, delta):
    r, a = 0x423B + delta, 0x42F6 + delta
    check(code, r, a)
    # Equivalent direction encodings and an independent trap setup ordering.
    alt = bytearray(code)
    alt[r:r + 3] = bytes.fromhex("49 3b c3")
    alt[a + 15:a + 18] = bytes.fromhex("48 03 c1")
    alt[r + 9:r + 21] = code[r + 15:r + 21] + code[r + 9:r + 15]
    check(alt, r, a)
    mutations = [
        (r, 8, "narrow guard"), (r + 4, 4, "bounds predicate"),  # JB -> JBE
        (r + 5, 1, "normal target"), (r + 11, 1, "trap arguments"),
        (r + 17, 1, "trap arguments"), (r + 22, 1, "trap arguments"),
        (r + 27, 1, "trap target"), (r + 32, 12, "wrong stride"),
        (r + 42, 1, "address"), (r + 46, 8, "wrong width"),
        (a + 2, 2, "wrong result"), (a + 8, 1, "operand"),
        (a + 15, 8, "add64"), (a + 19, 1, "overflow predicate"),
        (a + 51, 1, "result register"), (None, 0, "entry"),
    ]
    for offset, mask, reason in mutations:
        mutant = bytearray(code)
        if offset is None:
            # A second edge into the guard past its flag producer.
            struct.pack_into("<Bi", mutant, 0x200, 0xE9, r + 3 - 0x205)
        else:
            mutant[offset] ^= mask
        try:
            check(mutant, r, a)
        except Refused as error:
            if str(error) == reason:
                continue
            raise
        raise AssertionError(f"missed {reason}")
    print(f"2/2 site checks, alternate accepted, {len(mutations)}/{len(mutations)} refused")
