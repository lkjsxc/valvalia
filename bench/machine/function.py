"""Whole-function replay for the three reviewed copies of math::argmax."""

from enum import Enum, auto

import layout
import loan
import slice
from slice import require
from x64 import (Machine, Memory, Pointer, decode, AX, BX, SP, BP, DI, R11,
                 R12, R13, R14, R15)


class T(Enum):
    # 1 <= i <= n, 0 <= best < i. At a body step i < n. At exit i = n.
    N = auto()
    I = auto()
    BEST = auto()
    NEXT = auto()      # i + 1
    SCALE = auto()     # 4*i
    DESCRIPTOR = auto()
    BASE = auto()
    ELEMENT = auto()   # base + 4*i
    FIRST = auto()     # f32 bits at base
    CURRENT = auto()
    SAVED = auto()     # f32 bits at base + 4*best


GROW = 0x184B
PRESERVE = BP, BX, R12, R13, R14, R15


def boundaries(code, delta):
    # Decode the full body, including cold and unreachable instructions.
    first, end = layout.START + delta, layout.END + delta
    pc = first
    insns = {}
    while pc < end:
        insns[pc] = decode(code, pc)
        pc = insns[pc][0]
    require(pc == end, "extent")
    dead = 0x432F + delta
    for pc, (after, op, _, dst, src) in insns.items():
        require(op != "call", "unexpected call")
        if op in ("jmp", "jcc"):
            require(dst != dead, "dead entry")
            require(dst in insns or dst in (layout.TRAP, GROW), "branch boundary")
        if op == "code_address":
            require(src == 0x40B2 + delta, "growth continuation")
        if op not in ("jmp", "ret"):
            require(after in insns and after != dead, "fallthrough")
    require(insns[dead][1:] == ("jmp", 8, layout.LOOP + delta, None), "dead jump")
    layout.verify(code, first)
    return insns


class Proof(Machine):
    """Each term denotes all words satisfying the current path invariant."""

    def __init__(self, code, delta, insns, n=T.N, floor=-256):
        super().__init__(code, layout.START + delta)
        self.delta, self.insns = delta, insns
        self.visited = set()
        self.n = n
        self.reg[DI] = T.DESCRIPTOR
        self.reg[R13] = Pointer(floor)
        self.saved = {r: self.reg[r] for r in PRESERVE}
        self.continuation = object()
        self.cells = {0: (8, self.continuation)}
        self.outcome = None
        self.elements = []

    def step(self):
        require(self.pc in self.insns, "unexpected exit")
        old, at = self.reg[SP], self.pc - self.delta
        self.visited.add(self.pc)
        super().step()
        if at < 0x43AE:
            require(self.reg[SP].offset <= old.offset, "early release")
        require(self.reg[SP].offset >= -248, "unpaid frame")

    def read(self, arg, width):
        if isinstance(arg, Memory) and self.reg[arg.base] == T.DESCRIPTOR:
            require(width == 8 and arg.disp in (0, 8), "descriptor access")
            return T.BASE if not arg.disp else self.n
        if isinstance(arg, Memory) and self.reg[arg.base] in (T.BASE, T.ELEMENT):
            require(width == 4 and arg.disp == 0, "element size or offset")
            if self.reg[arg.base] == T.BASE:
                require(self.outcome is None and self.n == T.N, "empty first read")
                value = T.FIRST
            else:
                require(self.outcome in ("less", "equal", "greater", "unordered"),
                        "element outside body")
                value = T.CURRENT
            self.elements.append((self.pc - self.delta, value))
            return value
        return super().read(arg, width)

    def alu(self, op, x, y):
        if not (isinstance(x, T) or isinstance(y, T)):
            return super().alu(op, x, y)
        self.flags = {}
        if op == "cmp":
            if (x, y) == (T.N, 0):
                self.set_flags(False, False)
            elif (x, y) == (T.N, T.N):
                self.set_flags(False, True)
            elif (x, y) == (T.I, T.N):
                self.set_flags(self.outcome != "exit", self.outcome == "exit")
            else:
                require((x, y) in ((0, T.N), (T.BEST, T.N)), "comparison premise")
                self.set_flags(True, False)
            return
        require(self.outcome != "exit", "arithmetic after loop")
        if (op, x, y) == ("add", T.BASE, 0):
            return T.BASE
        # The caller supplies 4*n valid bytes, so neither 4*i nor i+1 wraps.
        require(self.outcome is not None, "missing body invariant")
        if (op, x, y) == ("mul", T.I, 4):
            return T.SCALE
        if (op, x, y) == ("add", T.BASE, T.SCALE):
            return T.ELEMENT
        require((op, x, y) == ("add", T.I, 1), "increment operands")
        self.set_flags(False, False)
        return T.NEXT

    def compare_float(self, left, right):
        require((left, right) == (T.CURRENT, T.SAVED), "comparison operands")
        # UCOMISS with exceptions masked. ZF, PF and CF are all set on unordered.
        self.set_flags(self.outcome in ("less", "unordered"),
                       self.outcome in ("equal", "unordered"))
        self.flags[11] = self.outcome != "unordered"

    def invariant(self, i, best, bits):
        require((self.reg[SP], self.reg[BP]) == (Pointer(-248), Pointer(-8)), "frame")
        require((self.reg[BX], self.reg[R14], self.reg[R15]) == (best, bits, i),
                "winner or index")
        require(all(self.reg[r] == self.saved[r] for r in (R12, R13)), "context")
        fields = {0: self.continuation, -8: self.saved[BP], -72: self.saved[BX],
                  -80: self.saved[R14], -88: self.saved[R15],
                  -24: T.BASE, -16: T.N, -184: T.N}
        require(all(self.load(Pointer(k), 8) == v for k, v in fields.items()), "live slots")
        return fields

    def arbitrary_header(self, outcome):
        # Keep only facts established at initialization and required back.
        fields = self.invariant(1, 0, T.FIRST)
        self.cells = {k: (8, v) for k, v in fields.items()}
        self.reg = {r: self.reg[r] for r in (SP, BP, R12, R13)}
        self.reg.update({BX: T.BEST, R14: T.SAVED, R15: T.I})
        self.flags, self.elements, self.outcome = {}, [], outcome
        self.invariant(T.I, T.BEST, T.SAVED)

    def verify_return(self):
        require(self.reg[AX] == T.BEST and self.reg[SP] == Pointer(8), "result or stack")
        require(all(self.reg[r] == self.saved[r] for r in PRESERVE), "restore")
        require(not self.elements, "read on exit")


def guard(code, delta, insns):
    # Check both unsigned branches and the charge, including arithmetic borrow.
    expected = [
        ("mov", 8, R11, SP), ("literal", 4, AX, 256), ("sub", 8, R11, AX),
        ("jcc", 8, 0x40BB + delta, 2), ("cmp", 8, R11, R13),
        ("jcc", 8, 0x40D1 + delta, 3),
        ("code_address", 8, AX, 0x40B2 + delta), ("jmp", 8, GROW, None),
        ("test", 8, AX, AX), ("jcc", 8, 0x40D1 + delta, 5)]
    pc = layout.START + delta
    for transfer in expected:
        after, *actual = insns[pc]
        require(tuple(actual) == transfer, "guard")
        pc = after
    require(pc == 0x40BB + delta, "stack trap")
    m = Proof(code, delta, insns)
    m.until(0x40D1 + delta)
    require(m.reg[R11] == m.reg[R13] and not m.reads, "equal credit")
    visited = m.visited
    for success in (False, True):
        m = Proof(code, delta, insns, floor=-255)
        m.until(GROW)
        require(m.reg[AX] == 0x40B2 + delta and not m.reads, "growth")
        # Sealed helper returns to the checked continuation. Only the zero
        # test of its reply matters. Success supplies at least 256 bytes.
        m.pc, m.reg[AX] = m.reg[AX], int(success)
        m.reg.pop(R11)
        m.flags = {}
        if success:
            m.reg[R13] = Pointer(-256)
            m.until(0x40D1 + delta)
            require(m.reg[DI] == T.DESCRIPTOR and m.reg[SP] == Pointer(0)
                    and all(m.reg[r] == m.saved[r] for r in PRESERVE if r != R13),
                    "grown entry")
        else:
            m.until(layout.TRAP)
            require((m.reg[R14], m.reg[R15], m.reg[AX]) == (6, 1, 8), "R0008")
        visited.update(m.visited)
    return visited


def admitted(code, delta, insns, n=T.N):
    # Common prologue entry for direct admission and successful growth.
    # No guard scratch survives. Keep the floor opaque after admission.
    m = Proof(code, delta, insns, n=n)
    m.pc = 0x40D1 + delta
    m.reg[R13] = m.saved[R13] = object()
    return m


def prove(code, delta):
    insns = boundaries(code, delta)
    visited = guard(code, delta, insns)
    slice.read(code, 0x4188 + delta, 7)
    slice.check(code, 0x423B + delta, 0x42F6 + delta)
    slice.read(code, 0x42BD + delta, 12)
    m = admitted(code, delta, insns, n=0)
    m.until(layout.TRAP)
    require((m.reg[R14], m.reg[R15], m.reg[AX]) == (3, 1, 9) and not m.elements, "requires")
    visited.update(m.visited)
    for outcome in ("less", "equal", "greater", "unordered", "exit"):
        m = admitted(code, delta, insns)
        m.until(layout.LOOP + delta)
        require(m.elements == [(0x41B6, T.FIRST)], "first read")
        m.arbitrary_header(outcome)
        m.step()
        if outcome == "exit":
            m.until(m.continuation)
            m.verify_return()
        else:
            m.until(layout.LOOP + delta)
            wins = outcome == "greater"
            m.invariant(T.NEXT, T.I if wins else T.BEST, T.CURRENT if wins else T.SAVED)
            loads = [(0x4269, T.CURRENT)]
            if wins:
                loads.append((0x42EB, T.CURRENT))
            require(m.elements == loads, "loop read trace")
        visited.update(m.visited)
    # Unreachable from the invariant. Inject best == n at the result guard.
    m = admitted(code, delta, insns)
    m.until(layout.LOOP + delta)
    m.arbitrary_header("exit")
    m.until(0x4334 + delta)
    m.reg[BX] = T.N
    m.until(layout.TRAP)
    require((m.reg[R14], m.reg[R15], m.reg[AX]) == (4, 1, 10), "ensures")
    # The four local rules above independently checked these terminal paths.
    cold = {pc for pc in insns for a in (0x4191, 0x4244, 0x42C6, 0x430E)
            if a <= pc - delta < a + 22}
    injected = {pc for pc in insns if 0x4384 <= pc - delta < 0x439A}
    require(injected <= m.visited and set(insns) - visited == cold | injected | {0x432F + delta},
            "path coverage")
    return len(insns), len(visited)


def concrete(code, delta):
    prefix = loan.initialized(code)
    m = loan.first_read(prefix, code, delta)
    # Release only the callee. Writes through aliases remain forbidden.
    m.return_limit = prefix.reg[SP].offset
    m.until(layout.CALL, 230000)
    require(m.reg[AX] == 317 and m.reg[SP] == prefix.reg[SP], "concrete return")
    require(all(m.reg[r] == prefix.reg[r] for r in PRESERVE), "concrete restore")
    reads = [(pc - delta, addr.offset - m.base.offset, size) for pc, addr, size in m.reads
             if m.base.offset <= addr.offset < m.base.offset + loan.ARRAY_BYTES]
    expected = [(0x41B6, 0, 4)]
    for i in range(1, loan.N):
        expected.append((0x4269, 4*i, 4))
        if i == 317:
            expected.append((0x42EB, 4*i, 4))
    require(reads == expected, "concrete trace")


def samples(code, delta):
    # Synthetic calls into the same decoded instructions.
    nan, one, two = 0x7FC00000, 0x3F800000, 0x40000000
    cases = [([one], 0), ([nan, one, two], 0), ([one, nan, two], 2),
             ([one, two, two], 1), ([0x80000000, 0], 0), ([0, 1], 1)]
    for words, winner in cases:
        m = Machine(code, layout.START + delta)
        m.ceiling = -64
        m.reg[SP], m.reg[DI] = Pointer(-64), Pointer(-56)
        m.cells = {-64: (8, layout.CALL), -56: (8, Pointer(-40)), -48: (8, len(words))}
        for i, bits in enumerate(words):
            m.cells[-40 + 4*i] = (4, bits)
        m.until(layout.CALL, 512)
        require(m.reg[AX] == winner, "sample result")
    return len(cases)


def controls(code, delta):
    def patch(pc, data):
        payload = bytes.fromhex(data)
        pc += delta
        return code[:pc] + payload + code[pc + len(payload):]

    prove(patch(0x42A7, "49 8b d8"), delta)  # opposite MOV direction encoding
    prove(patch(0x43AE, "48 8b e5"), delta)
    # Bypass the digest for all mutations. Each must reach its own objection.
    edits = [
        (0x4090, "01", "guard"),  # charge 257, excludes the legal exact fit
        (0x40A1, "87", "guard"),  # JA instead of JAE
        (0x40A9, "04", "growth continuation"),
        (0x40BD, "07", "R0008"),
        (0x40E8, "b8", "live slots"),
        (0x4157, "04", "requires"),
        (0x41BE, "02", "winner or index"),
        (0x41FF, "96", "unexpected exit"),  # visit i == n
        (0x4281, "c8", "comparison operands"),
        (0x4283, "93", "winner or index"),  # also replace on ties
        (0x4289, "94", "winner or index"),
        (0x42A9, "c0", "winner or index"),
        (0x432B, "97", "branch boundary"),
        (0x4386, "03", "ensures"),
        (0x439A, "4c 89 f0", "result or stack"),
        (0x43A9, "b0", "restore"),
        (0x43B2, "55", "fallthrough"),
    ]
    for pc, data, reason in edits:
        try:
            prove(patch(pc, data), delta)
        except slice.Refused as error:
            if str(error) == reason:
                continue
            raise
        raise AssertionError(f"accepted {pc:x} {reason}")
    return len(edits)


if __name__ == "__main__":
    cases = refused = 0
    for start, image in loan.inputs():
        delta = start - layout.START
        require(prove(image, delta) == (185, 164), "coverage")
        concrete(image, delta)
        cases += samples(image, delta)
        refused += controls(image, delta)
    require((cases, refused) == (18, 51), "controls")
    print("complete 3/3 functions, 3/3 concrete returns, 18/18 samples, "
          "6/6 alternate encodings, 51/51 refusals")
