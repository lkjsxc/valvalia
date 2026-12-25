"""Closed x86-64 subset for the pinned Llama fixture, with checked stack accesses."""

from dataclasses import dataclass
from functools import lru_cache
import math
import struct

from slice import MOD, require

AX, CX, DX, BX, SP, BP, SI, DI, R8, R9, R10, R11, R12, R13, R14, R15 = range(16)


@dataclass(frozen=True)
class Memory:
    base: int
    disp: int


@dataclass(frozen=True)
class Pointer:
    """Byte offset relative to entry RSP in one nonwrapping stack mapping."""
    offset: int


@dataclass(frozen=True)
class Low:
    """Only the low byte of the register is known after SETcc."""
    byte: int


@lru_cache(maxsize=1024)
def decode(code, pc):
    """Return next PC, operation, width in bytes, destination and source."""
    p = pc

    def take(n=1, signed=False):
        nonlocal p
        require(0 <= p and p + n <= len(code), "truncated instruction")
        p += n
        return int.from_bytes(code[p-n:p], "little", signed=signed)

    op = take()
    if op == 0x55:
        return p, "push", 8, BP, None
    if op == 0x5D:
        return p, "pop", 8, BP, None
    if op == 0xC3:
        return p, "ret", 8, None, None
    if op == 0x66:
        require(take(3) == 0x6E0F48, "MOVQ prefix")
        modrm = take()
        require(modrm in (0xC0, 0xC9), "MOVQ operands")
        return p, "mov", 8, 16 + (modrm & 7), modrm & 7
    if op in (0xE8, 0xE9):
        rel = take(4, True)
        return p, "call" if op == 0xE8 else "jmp", 8, p + rel, None
    rex = 0
    if 0x40 <= op <= 0x4F:
        rex, op = op, take()
        require(not rex & 2, "unexpected REX.X")
    width = 8 if rex & 8 else 4
    if 0xB8 <= op <= 0xBF:
        value = take(width)
        return p, "literal", width, (op & 7) + 8 * (rex & 1), value
    if op == 0x0F:
        op = 0x100 + take()
        if 0x180 <= op <= 0x18F:
            rel = take(4, True)
            return p, "jcc", 8, p + rel, op & 15

    modrm = take()
    mod, reg, rm = modrm >> 6, (modrm >> 3) & 7, modrm & 7
    reg += 8 * ((rex >> 2) & 1)
    operand = rm + 8 * (rex & 1)
    if op == 0x8D and width == 8 and mod == 0 and rm == 5 and rex == 0x48:
        rel = take(4, True)
        return p, "code_address", 8, reg, p + rel
    if op == 0x12E:
        require(mod == 3 and not rex, "UCOMISS form")
        return p, "ucomiss", 4, 16 + reg, 16 + rm
    if mod != 3:
        require(rm != 4 and (mod != 0 or rm != 5), "unsupported addressing")
        operand = Memory(operand, take((0, 1, 4)[mod], True))
    if 0x190 <= op <= 0x19F or op == 0x1B6:
        require(mod == 3 and (rex or rm < 4), "high byte register")
        if op == 0x1B6:
            return p, "extend", width, reg, operand
        require(reg == 0, "SETcc form")
        return p, "set", 1, operand, op & 15
    if op == 0x8D:
        require(mod != 3 and width == 8, "LEA form")
        return p, "lea", width, reg, operand
    if op == 0x8B:
        return p, "mov", width, reg, operand
    if op == 0x89:
        return p, "mov", width, operand, reg
    require(mod == 3 and width == 8, "ALU form")
    if op == 0x1AF:
        return p, "mul", width, reg, operand
    names = {1: "add", 0x21: "and", 0x29: "sub", 0x39: "cmp", 0x31: "xor", 0x85: "test"}
    require(op in names, f"unknown opcode at {pc:x}")
    return p, names[op], width, operand, reg


class Machine:
    def __init__(self, code, pc):
        self.code, self.pc = code, pc
        self.reg = {r: object() for r in (BP, BX, R12, R14, R15)}
        self.reg.update({SP: Pointer(0), R13: Pointer(-16384)})
        self.cells = {}
        self.ceiling = 0
        self.flags = {}
        self.reads = []

    def address(self, m):
        ptr = self.reg[m.base]
        require(isinstance(ptr, Pointer), "not a stack address")
        return Pointer(ptr.offset + m.disp)

    def load(self, addr, size):
        k = addr.offset
        require(k >= self.reg[SP].offset and k in self.cells, "uninitialized or expired")
        width, value = self.cells[k]
        require(width == size, "load width")
        return value

    def store(self, addr, size, value):
        k = addr.offset
        require(self.reg[SP].offset <= k and k + size <= self.ceiling, "outside frame")
        require(k % size == 0, "unaligned cell")
        # Aligned slots are four or eight bytes. Forget any overlapping value.
        if k % 8 and self.cells.get(k - 4, (0,))[0] == 8:
            del self.cells[k - 4]
        if size == 8:
            self.cells.pop(k + 4, None)
        self.cells[k] = size, value

    def read(self, arg, width):
        if isinstance(arg, Memory):
            loc = self.address(arg)
            self.reads.append((self.pc, loc, width))
            return self.load(loc, width)
        v = self.reg[arg]
        if width == 1 and isinstance(v, Low):
            return v.byte
        require(not isinstance(v, Low), "undefined upper bits")
        if width == 8:
            return v
        require(type(v) is int, "truncated address or unknown word")
        return v & ((1 << (8 * width)) - 1)

    def condition(self, cc):
        require(cc in self.flags, "undefined condition")
        return self.flags[cc]

    def set_flags(self, cf, zf):
        self.flags = {2: cf, 3: not cf, 4: zf, 5: not zf,
                      6: cf or zf, 7: not cf and not zf}

    def alu(self, op, x, y):
        self.flags = {}
        if op == "cmp" and isinstance(x, Pointer) and isinstance(y, Pointer):
            self.set_flags(x.offset < y.offset, x == y)
            return
        if op == "add" and isinstance(y, Pointer):
            x, y = y, x
        if op in ("add", "sub") and isinstance(x, Pointer):
            require(type(y) is int and y < 16384, "stack displacement")
            off = x.offset + (y if op == "add" else -y)
            require(-16384 <= off <= 0, "stack wrap")
            self.set_flags(False, False)
            return Pointer(off)
        require(type(x) is int and type(y) is int, "invalid operands")
        if op == "mul":
            return x * y % MOD
        z = {"add": x + y, "sub": x - y, "cmp": x - y,
             "xor": x ^ y, "test": x & y, "and": x & y}[op]
        self.set_flags(not 0 <= z < MOD, z % MOD == 0)
        return z % MOD

    def push(self, value):
        self.reg[SP] = Pointer(self.reg[SP].offset - 8)
        self.store(self.reg[SP], 8, value)

    def compare_float(self, left, right):
        x, y = struct.unpack("<ff", struct.pack("<II", left, right))
        unordered = math.isnan(x) or math.isnan(y)
        self.set_flags(unordered or x < y, unordered or x == y)
        self.flags[11] = not unordered

    def pop(self):
        value = self.load(self.reg[SP], 8)
        self.reg[SP] = Pointer(self.reg[SP].offset + 8)
        return value

    def step(self):
        pc, op, width, dst, src = decode(self.code, self.pc)
        r = self.reg
        if op in ("literal", "code_address"):
            r[dst] = src
        elif op == "lea":
            r[dst] = self.address(src)
        elif op == "mov":
            val = self.read(src, width)
            if isinstance(dst, Memory):
                self.store(self.address(dst), width, val)
            else:
                r[dst] = val
        elif op == "push":
            self.push(r[dst])
        elif op == "pop":
            r[dst] = self.pop()
        elif op == "ret":
            pc = self.pop()
        elif op == "ucomiss":
            self.compare_float(r[dst], r[src])
        elif op == "call":
            self.push(pc)
            self.ceiling = r[SP].offset
            pc = dst
        elif op == "jmp" or op == "jcc" and self.condition(src):
            pc = dst
        elif op == "set":
            r[dst] = Low(int(self.condition(src)))
        elif op == "extend":
            r[dst] = self.read(src, 1)
        elif op != "jcc":
            result = self.alu(op, self.read(dst, width), self.read(src, width))
            if op not in ("cmp", "test"):
                r[dst] = result
        self.pc = pc

    def until(self, stop, fuel=256):
        for _ in range(fuel):
            if self.pc == stop:
                return
            self.step()
        raise ValueError("no progress within instruction budget")
