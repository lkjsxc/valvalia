"""Derive the first argmax read's loan from the exact main -> scan -> argmax trace."""

from copy import copy
from hashlib import sha256

import check
import layout
import slice
from slice import require
from x64 import Machine, Pointer, AX, BP, SP, DI, R8, R10, R11

N = 2048
ARRAY_BYTES = 4 * N


class Caller(Machine):
    base = None
    return_limit = None

    def step(self):
        old = self.reg[SP]
        super().step()
        # No frame may be released and reallocated in this prefix. The same
        # physical address would then be insufficient to identify the owner.
        limit = old.offset if self.return_limit is None else self.return_limit
        require(self.reg[SP].offset <= limit, "released frame")

    def store(self, addr, size, value):
        if self.base is not None:
            start = self.base.offset
            require(addr.offset + size <= start or start + ARRAY_BYTES <= addr.offset,
                    "write during shared loan")
        super().store(addr, size, value)

    def descriptor(self, base, reason):
        require(self.load(base, 8) == self.base and
                self.load(Pointer(base.offset + 8), 8) == N, reason)


def initialized(code):
    m = Caller(code, 0x3C97)
    m.until(0x3D0D)
    require(m.reg[DI] == 8192 and m.load(m.reg[SP], 8) == 0x3CF9, "main call")
    m.until(0x3D76)
    require(m.reg[BP].offset == m.ceiling - 8 and
            m.reg[SP].offset == m.reg[BP].offset - 0x20B0, "scan frame")
    m.until(0x3ED1, 32000)
    # scan local 3 ends at BP. Every cell must have been written in this
    # fresh frame. There is no pre-populated caller memory in the model.
    end = m.reg[BP].offset
    require(m.reg[SP].offset <= end - ARRAY_BYTES and end < m.ceiling, "owner extent")
    for i in range(N):
        expected = 0x41100000 if i in (317, 1900) else 0
        require(m.load(Pointer(end - ARRAY_BYTES + 4*i), 4) == expected, "array contents")
    m.base = Pointer(end - ARRAY_BYTES)
    return m


def first_read(prefix, code, delta):
    m = copy(prefix)
    m.reg, m.cells, m.reads, m.code = prefix.reg.copy(), prefix.cells.copy(), [], code
    bp = m.reg[BP].offset
    m.until(0x3EE2)
    require(m.load(Pointer(bp - 0x2008), 8) == m.base, "wrong owner")
    m.until(0x3F02)
    require(m.load(Pointer(bp - 0x2018), 8) == m.base, "wrong reborrow")
    m.until(0x3FBF)
    m.descriptor(Pointer(bp - 0x2030), "wrong range")
    m.until(0x3FF3)
    require(m.reg[DI] == Pointer(bp - 0x2040), "argument address")
    m.descriptor(m.reg[DI], "argument descriptor")
    m.step()
    require(m.pc == layout.START + delta and m.load(m.reg[SP], 8) == layout.CALL,
            "argmax call")
    m.until(0x4109 + delta)
    m.descriptor(Pointer(m.reg[BP].offset - 16), "parameter descriptor")
    m.until(0x423B + delta)
    require((m.reg[R10], m.reg[R11], m.reg[AX]) == (m.base, N, 1), "guard inputs")
    slice.check(code, m.pc, 0x42F6 + delta)
    m.until(0x426C + delta)
    accesses = [(pc - delta, loc.offset - m.base.offset, size) for pc, loc, size in m.reads
                if m.base.offset <= loc.offset < m.base.offset + ARRAY_BYTES]
    require(accesses == [(0x41B6, 0, 4), (0x4269, 4, 4)] and m.reg[R8] == 0,
            "element accesses")
    return m


def controls(prefix, code, delta):
    def patch(pc, data):
        replacement = bytes.fromhex(data)
        return code[:pc] + replacement + code[pc + len(replacement):]

    # MOV RAX,R10 in the opposite direction encoding.
    first_read(prefix, patch(0x3ED8, "49 8b c2"), delta)
    bad = [
        (0x3ED4, "04", "wrong owner"),
        (0x3ED8, "48 89 ec", "released frame"),
        (0x3F03, "ff 07", "wrong range"),
        (0x3FDA, "00 e0", "write during shared loan"),
        (0x3FE8, "c0", "argument descriptor"),
        (0x3FEF, "d0", "argument address"),
        (0x4108 + delta, "00", "parameter descriptor"),
        (0x4233 + delta, "00", "guard inputs"),
    ]
    for pc, data, reason in bad:
        try:
            first_read(prefix, patch(pc, data), delta)
        except slice.Refused as error:
            if str(error) == reason:
                continue
            raise
        raise AssertionError(f"accepted {reason}")
    # Shorten array_repeat. The two explicitly written winners remain
    # initialized. The old last element must still be available to the loan.
    try:
        initialized(patch(0x3D8E, "ff 07"))
    except slice.Refused as error:
        if str(error) != "uninitialized or expired":
            raise
    else:
        raise AssertionError("accepted an uninitialized final element")
    return len(bad) + 1


def inputs():
    ir = (check.ROOT / "driver.vvair").read_bytes()
    require(sha256(ir).hexdigest() == check.IR_HASH, "reviewed IR")
    functions = ir.split(b'\nfn ')[1:]
    ops = [[line for line in body.splitlines() if line.startswith(b'@')] for body in functions]
    require(ops[2][1] == b'@18:26 call 1 0 0' and ops[0][27:34] == [
        b'@11:31 borrow 18 shared 3', b'@11:31 int 19 0',
        b'@11:31 borrow 20 shared 18 deref', b'@11:31 intrinsic 21 "vec_len" 20',
        b'@11:31 view-range 22 shared exclusive 19 21 18 deref',
        b'@11:31 borrow 23 shared 22 deref', b'@11:18 call 24 3 23',
    ] and ops[3][20] == b'@10:12 read 15 copy 0 deref index 14', "IR sites")
    require([ops[3][i] for i in (3, 8, 13, 22, 26, 30, 31, 44, 50, 54, 59)] == [
        b'@7:26 read 4 copy 0 deref index 3', b'@9:5 loop', b'@9:11 binary 12 "<" 8 11',
        b'@10:12 binary 17 ">" 15 16', b'@11:13 assign 18 2',
        b'@12:26 read 21 copy 0 deref index 20', b'@12:13 assign 21 5',
        b'@14:9 binary 28 "+" 27 26', b'@9:5 continue',
        b'@16:5 read 32 copy 2', b'@5:5 return 32',
    ], "loop sites")
    code = check.witness()
    return [(layout.START, code), *layout.layouts(code)]


if __name__ == "__main__":
    refused = 0
    for start, image in inputs():
        prefix = initialized(image)
        first_read(prefix, image, start - layout.START)
        refused += controls(prefix, image, start - layout.START)
    require(refused == 27, "coverage")
    print("complete 3/3 caller loans, 3/3 alternate copies, 27/27 refusals")
