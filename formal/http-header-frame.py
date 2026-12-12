"""Check writes and the cleanup order from the Row 21 native header-loop entry."""

import argparse
from collections import defaultdict, deque
from dataclasses import dataclass, field
import hashlib
import os
from pathlib import Path
import re
import runpy
import shutil
import struct
import subprocess
import tempfile

elf = runpy.run_path(str(Path(__file__).with_name("http-name-status-bytes.py")))
require = elf["require"]

PARSER, START, END = 0x693a, 0x7acb, 0x9b73
TRAP, GROW = 0x122C, 0x17DD
DROP, RESIZE, RELEASE = 0xc4db, 0x15210, 0x14f85
SLOTS = (-2384, -2352, -2320)
# Caller-visible words, relative to parser RBP, including saved RBP and PC.
SAVED = (-9784, -9776, -9768, -9912, 0, 8)
FLAGS = (-2385, -2386)
FLAG_WRITES = {0x7b34: FLAGS[0], 0x7b45: FLAGS[1], 0x9af8: FLAGS[0], 0x9b25: FLAGS[1]}
# These are cuts in the checked error-return witness, in file offsets.
COPIES = {
    0x7c91: -0xAA8, 0x7e43: -0xBD0, 0x801d: -0xD30, 0x81de: -0xE40,
    0x834d: -0xF58, 0x8501: -0x1080, 0x8680: -0x1198, 0x87e7: -0x12A8,
    0x8aec: -0x1420, 0x8ddf: -0x1568, 0x8fd6: -0x16A0, 0x92c9: -0x17E8,
    0x94c0: -0x1920, 0x97b3: -0x1A68, 0x9a31: -0x1BB8,
}
# Entry and exclusive end, including nested helpers. Resize, release and
# stack growth use the linked runtime contracts described in the specimen.
BODIES = {
    0x4866: 0x4b16, 0x66ce: 0x6739, 0x6739: 0x67b4, PARSER: 0xac53,
    0xac53: 0xad08, 0xafcd: 0xb0cd, 0xb0cd: 0xb1cd, DROP: 0xc57b,
    0xc6a0: 0xc96b, 0xc96b: 0xceba, 0xceba: 0xd63d, 0xd63d: 0xdce0,
    0xdce0: 0xdf16, 0xdf16: 0xe30f, 0xe30f: 0xe876, 0xe876: 0xf3eb,
    0xf3eb: 0xf72d, 0xfea0: 0x106b4, 0x1090b: 0x10b30, 0x10b30: 0x10c2d,
    0x10c2d: 0x10d2d, 0x10dec: 0x10e57, 0x10e57: 0x10f61, 0x10f61: 0x11029,
    0x11029: 0x111e4, 0x111e4: 0x118ec, 0x1552d: 0x15a04, 0x15a04: 0x15a86,
}
RESULT_WIDTH = {
    0xfea0: 40, 0xd63d: 40, 0xceba: 16, 0xe30f: 16, 0x4866: 24,
    0x1090b: 32, 0xf3eb: 32, 0x111e4: 32, 0xdf16: 16,
}
# The prior vector and allocator witnesses bind the exceptional heap store,
# resize, release, guard, and trap to the linked image. Refuse different code
# in their shared helpers as well as at the caller's cut.
PRIMITIVES = (
    (0x4866, 0x4b16), (0x122c, 0x124a), (0x17dd, 0x1a6f), (0x14076, 0x1552d),
)
WIDTH = {"BYTE": 1, "WORD": 2, "DWORD": 4, "QWORD": 8, "XMMWORD": 16}
MEM = re.compile(r"\[(\w+)([+-]0x[0-9a-f]+)?\]")
BRANCH = {"jmp", "ja", "jae", "jb", "jbe", "je", "jne"}
SAVED_REGS = ("rbx", "r12", "r14", "r15")
VOLATILE = ("rax", "rcx", "rdx", "rdi", "rsi", "r8", "r9", "r10", "r11", "df")
REGS = {}
for names in ("rax eax ax al ah", "rbx ebx bx bl bh", "rcx ecx cx cl ch",
              "rdx edx dx dl dh", "rsi esi si sil", "rdi edi di dil",
              "rbp ebp bp bpl", "rsp esp sp spl"):
    aliases = names.split()
    REGS.update(dict.fromkeys(aliases, aliases[0]))
for i in range(8, 16):
    REGS.update({f"r{i}{suffix}": f"r{i}" for suffix in ("", "d", "w", "b")})


def separate(a, n, b, w):
    return a + n <= b or b + w <= a


def address(arg, state):
    match = MEM.fullmatch(arg)
    if match:
        return plus(state.get(match[1]), int(match[2] or "0", 0))


def plus(value, offset):
    if value is not None:
        base, old = value
        return base, old + offset


def immediate(arg):
    return int(arg, 16) if arg.startswith("0x") else None


def read(arg, state):
    if arg in state:
        return state[arg]
    if arg == "ax":
        reg = state.get("rax")
        if reg and reg[0] == "lit":
            return "lit", reg[1] & 0xffff
    literal = immediate(arg)
    if literal is not None:
        return "lit", literal
    if arg.startswith(("QWORD PTR ", "WORD PTR ")):
        addr = address(arg.split()[-1], state)
        if addr and addr[0] == "frame":
            return state.get(addr[1] if arg.startswith("QWORD") else ("word", addr[1]))


@dataclass
class Effects:
    # Only writes through the hidden first argument escape a helper frame.
    output: set = field(default_factory=set)
    calls: dict = field(default_factory=dict)
    writes: dict = field(default_factory=dict)
    cuts: set = field(default_factory=set)


def frame_size(fn, code, pcs):
    size = immediate(code[fn+3][1][1])
    guard = [
        ("mov", ["r11", "rsp"]), ("mov", ["eax", hex(size)]), ("sub", ["r11", "rax"]),
        ("jb", [hex(fn+47)]), ("cmp", ["r11", "r13"]), ("jae", [hex(fn+69)]),
        ("lea", ["rax", "[rip+0x5]"]), ("jmp", [hex(GROW)]), ("test", ["rax", "rax"]),
        ("jne", [hex(fn+69)]),
    ]
    require([code[p] for p in pcs[:10]] == guard and pcs[8] == pcs[7]+5 == fn+38
            and pcs[10] == fn+47, "guard continuation")
    for p, reg in zip(pcs[10:12], ("r14d", "r15d")):
        op, args = code[p]
        require(op == "mov" and len(args) == 2 and args[0] == reg
                and immediate(args[1]) is not None, "guard trap location")
    require(code[pcs[12]] == ("mov", ["eax", "0x8"])
            and code[pcs[13]] == ("jmp", [hex(TRAP)]), "guard trap")
    frame = size - 16
    require(frame > 0 and pcs[14] == fn+69 and [code[p] for p in pcs[14:18]] == [
        ("push", ["rbp"]), ("mov", ["rbp", "rsp"]), ("mov", ["eax", hex(frame)]),
        ("sub", ["rsp", "rax"]),
    ], "guard/frame size")
    return frame


class Audit:
    def __init__(self, path, name_status):
        self.data = path.read_bytes()
        self.path = path
        self.name_status = name_status
        self.first, self.limit, bias = elf["executable_segment"](self.data)
        # The three program headers are the entire mapping. Adjacent, aligned
        # loads prevent both virtual and file aliases after page rounding.
        phoff, = struct.unpack_from("<Q", self.data, 32)
        _, count = struct.unpack_from("<HH", self.data, 54)
        require(count == 3 and self.first == 0 and bias == 0x400000
                and self.limit % 4096 == 0, "unexpected image layout")
        rx, rw, stack = [struct.unpack_from("<IIQQQQQQ", self.data, phoff + 56*i)
                         for i in range(count)]
        require(rx == (1, 5, 0, bias, bias, self.limit, self.limit, 4096)
                and rw == (1, 6, self.limit, bias+self.limit, bias+self.limit, rw[5], rw[5], 4096)
                and 0 < rw[5] <= 2**64-bias-self.limit
                and stack == (0x6474e551, 6, 0, 0, 0, 0, 0, 16), "unexpected load or stack")
        self.checked = {}
        self.active = set()

    def decode(self, lo, hi):
        require(self.first <= lo < hi <= self.limit, "function outside RX bytes")
        listing = subprocess.check_output([
            "objdump", "-D", "-z", "-b", "binary", "-m", "i386:x86-64", "-Mintel",
            "--no-show-raw-insn", "--start-address=" + hex(lo), "--stop-address=" + hex(hi),
            self.path,
        ], text=True)
        code = {}
        for line in listing.splitlines():
            row = re.match(r"\s*([0-9a-f]+):\s+(\S+)\s*(.*)", line)
            if row:
                args = row[3].split("#")[0].strip()
                code[int(row[1], 16)] = (row[2], args.split(",") if args else [])
        require(lo in code, "missing function entry")
        return code

    def check_primitives(self):
        require(all(self.first <= lo < hi <= self.limit for lo, hi in PRIMITIVES),
                "runtime outside executable segment")
        linked = b"".join(self.data[lo:hi] for lo, hi in PRIMITIVES)
        require(hashlib.sha256(linked).hexdigest() ==
                "027a187e91d3f6b677b35242329dc35f9a681239f102cc06e379aff3fb072a23",
                "vector append or linked runtime differs from qualified bytes")

    def function(self, fn):
        if fn in self.checked:
            return self.checked[fn]
        require(fn in BODIES and fn not in self.active, f"unknown or recursive call {fn:#x}")
        self.active.add(fn)
        code = self.decode(fn, BODIES[fn])
        pcs = list(code)
        fall = dict(zip(pcs, pcs[1:] + [BODIES[fn]]))
        # Check both guard continuations before treating the function as having
        # a stable frame. The slow guard returns to the test through RAX.
        frame = frame_size(fn, code, pcs)
        if fn == DROP:
            # None and other tags reach the epilogue. Only Some (1) drops
            # the String stored at offset eight of this exact Option.
            expected = [
                "mov QWORD PTR [rbp-0x8],rdi", "mov rdi,QWORD PTR [rbp-0x8]",
                "mov rax,QWORD PTR [rdi]", "mov ecx,0x0", "cmp rax,rcx",
                "jne 0xc54a", "jmp 0xc571", "mov rdi,QWORD PTR [rbp-0x8]",
                "mov rax,QWORD PTR [rdi]", "mov ecx,0x1", "cmp rax,rcx",
                "jne 0xc571", "mov rdi,QWORD PTR [rbp-0x8]", "lea rdi,[rdi+0x8]",
                "call 0x66ce", "jmp 0xc571", "mov eax,0x0",
            ]
            require((pcs[25], pcs[34]) == (0xc54a, 0xc571)
                    and [op + " " + ",".join(args) for op, args in
                     (code[p] for p in pcs[18:-3])] == expected, "option tag dispatch")
        entry = START if fn == PARSER else pcs[18]
        initial = {"rbp": ("frame", 0)}
        if fn != PARSER:
            initial.update({r: (r, 0) for r in (*SAVED_REGS, "rdi")})
        else:
            require(frame == 9920, "parser frame size")
            for pc, (op, args) in code.items():
                if op in BRANCH and not START <= pc < END:
                    require(not START < int(args[0], 16) < END, "external edge into header loop")
        effects = Effects()
        preds = defaultdict(set)
        states = {entry: initial}
        pending = deque([entry])

        def step(pc, incoming):
            state = incoming.copy()
            op, args = code[pc]
            dst = args[0] if args else ""
            src = args[1] if len(args) == 2 else ""
            after = fall[pc]

            def store(addr, n, value=None, via_call=False):
                require(addr is not None, f"unresolved write at {pc:#x}")
                origin, off = addr
                if origin == "rdi" and fn != PARSER:
                    require(0 <= off and off+n <= 224, "out-of-range aggregate return")
                    effects.output.add((off, n))
                    return
                require(origin == "frame" and -frame <= off and off+n <= 0,
                        f"write outside local frame at {pc:#x}")
                if fn == PARSER:
                    require(all(separate(off, n, x, 8) for x in SAVED), "saved word overwritten")
                    if pc in FLAG_WRITES and not via_call:
                        require((off, n) == (FLAG_WRITES[pc], 1), "flag store width or address")
                    else:
                        require(all(separate(off, n, x, 1) for x in FLAGS), "flag overwritten")
                    if via_call:
                        require(all(separate(off, n, x, 32) for x in SLOTS), "owner overwritten")
                    effects.writes.setdefault(pc, set()).add((off, n))
                    for base in COPIES.values():
                        if not separate(off, n, base+8, 2):
                            key = ("payload", base)
                            state.pop(key, None)
                            if not via_call and (off, n) == (base+8, 2) and args == ["WORD PTR [rdi]", "ax"]:
                                state[key] = ("store", pc)
                for key in list(state):
                    if isinstance(key, int) and not separate(off, n, key, 8):
                        del state[key]
                    elif isinstance(key, tuple) and key[0] == "word" and not separate(off, n, key[1], 2):
                        del state[key]
                if n == 8 and value is not None:
                    state[off] = value
                if n == 2 and value is not None:
                    state["word", off] = value

            if fn == PARSER and pc in COPIES:
                require((op, args) == ("mov", ["rdi", "QWORD PTR [rbp-0x26b8]"])
                        and code[after] == ("lea", ["rsi", f"[rbp-{hex(-COPIES[pc])}]"]),
                        "result copy operands")
                require(state.get(COPIES[pc]) == ("lit", 1) and ("payload", COPIES[pc]) in state,
                        "error tag or payload missing on incoming path")
                if pc == 0x81de:
                    require(state.get(("word", COPIES[pc]+8)) == ("lit", self.name_status),
                            "invalid-name status spill or payload")
                effects.cuts.add(pc)
                return [], state
            if op in BRANCH:
                target = int(dst, 16)
                return ([target] if op == "jmp" else [after, target]), state
            if op == "call":
                target = int(dst, 16)
                effects.calls[pc] = (target, state.get("rdi"))
                if target in (RESIZE, RELEASE, 0x14076):
                    require((pc, target) in {(0x4a3a, RESIZE), (0x67a5, RELEASE)} or
                            (fn == 0x1552d and target == 0x14076), "unexpected primitive call")
                else:
                    child = self.function(target)
                    for off, n in child.output:
                        store(plus(incoming.get("rdi"), off), n, via_call=True)
                if fn == DROP and target == 0x66ce:
                    require(state.get("rdi") == ("rdi", 8), "option payload projection")
                if fn in (0x66ce, 0x10dec) and target == 0x6739:
                    require(state.get("rdi") == ("rdi", 0), "descriptor projection")
                if target == RELEASE:
                    require(state.get("rdi") == ("descriptor word", 0), "release pointer origin")
                for register in VOLATILE:
                    state.pop(register, None)
            elif op == "mov" and args == ["rsp", "rbp"]:
                require(fn != PARSER and code[after] == ("pop", ["rbp"])
                        and code[fall[after]] == ("ret", [])
                        and fall[fall[after]] == BODIES[fn], "unexpected epilogue")
                require(all(state.get(r) == (r, 0) for r in SAVED_REGS), "callee-save restore")
                effects.cuts.add(pc)
                return [], state
            elif op in ("cmp", "test"):
                pass
            elif op in ("cld", "std"):
                state["df"] = ("lit", int(op == "std"))
            elif op == "rep":
                require(args == ["movs BYTE PTR es:[rdi]", "BYTE PTR ds:[rsi]"], "string operation")
                count, direction = state.get("rcx"), state.get("df")
                require(count and count[0] == "lit" and direction and 0 < count[1] <= 224,
                        "unresolved string copy")
                store(plus(state.get("rdi"), (1-count[1]) * direction[1]), count[1])
                for r in ("rsi", "rdi", "rcx"):
                    state.pop(r, None)
            elif " PTR " in dst:
                width, operand = dst.split(" PTR ")
                require(op in ("mov", "movdqu") and width in WIDTH, "unexpected memory instruction")
                if pc == 0x4a68:
                    # The joined byte-vector resize/push contract supplies the
                    # exclusive heap byte for this one dynamic destination.
                    require(fn == 0x4866 and (op, args) == ("mov", ["BYTE PTR [rdi]", "al"]),
                            "vector byte store")
                else:
                    store(address(operand, state), WIDTH[width], read(src, state))
            elif op == "movdqu" and re.fullmatch(r"xmm[0-9]+", dst):
                pass  # XMM contents are never used to resolve a write address.
            elif op == "mul" and len(args) == 1:
                state.pop("rax", None)
                state.pop("rdx", None)
            else:
                reg = REGS.get(dst)
                require(reg and reg not in ("rsp", "rbp", "r13"), f"unexpected destination at {pc:#x}")
                value = None
                if op in ("mov", "movabs") or (op == "movzx" and src.startswith("WORD PTR ")):
                    value = read(src, state)
                    if fn == 0x6739 and src.startswith("QWORD PTR "):
                        loc = address(src.split()[-1], state)
                        if loc and loc[0] == "rdi":
                            value = ("descriptor word", loc[1])
                elif op == "lea":
                    value = address(src, state)
                elif op in ("add", "sub"):
                    amount = read(src, state)
                    if amount and amount[0] == "lit":
                        value = plus(state.get(dst), amount[1] if op == "add" else -amount[1])
                elif op not in ("movzx", "xor", "or", "imul", "shl", "seta", "setae",
                                "setb", "setbe", "sete", "setne"):
                    raise ValueError(f"unexpected instruction {op} at {pc:#x}")
                require(len(args) == (1 if op.startswith("set") else 2), "unexpected implicit effects")
                if dst != reg and not (dst.startswith("e") and value and value[0] == "lit"):
                    value = None
                if value is None:
                    state.pop(reg, None)
                else:
                    state[reg] = value
            return [after], state

        while pending:
            pc = pending.popleft()
            edges, state = step(pc, states[pc])
            for target in edges:
                if target == TRAP or (fn == PARSER and target == END):
                    continue
                require(target in code and pcs[18] <= target and
                        (fn != PARSER or START <= target < END), f"unqualified edge at {pc:#x}")
                preds[target].add(pc)
                if target in states:
                    old = states[target]
                    state_at_join = {k: v for k, v in old.items() if state.get(k) == v}
                    if state_at_join == old:
                        continue
                else:
                    state_at_join = state
                states[target] = state_at_join
                pending.append(target)

        if fn == PARSER:
            require(effects.cuts == set(COPIES), "missing error return")
            drops = {0x8e8c: SLOTS[2], 0x9376: SLOTS[1], 0x9860: SLOTS[0]}
            for pc in COPIES:
                # Walk the reached incoming edges, including alternative field
                # paths. Every copy must follow the complete three-drop suffix.
                for slot in reversed(SLOTS):
                    for expected in (("call", [hex(DROP)]), ("mov", ["rdi", "r10"]),
                                     ("lea", ["r10", f"[rbp-{hex(-slot)}]"])):
                        require(len(preds[pc]) == 1, "cleanup predecessor")
                        pc, = preds[pc]
                        require(code[pc] == expected, "cleanup order or slot")
                        if expected[0] == "call":
                            drops[pc] = slot
            require({p: arg for p, (target, arg) in effects.calls.items() if target == DROP}
                    == {p: ("frame", off) for p, off in drops.items()}, "option drop argument")
            self.check_returns(code, pcs, effects)
        else:
            require(len(effects.cuts) == 1, "missing callee return")
            changed = {i for start, n in effects.output for i in range(start, start+n)}
            require(changed == set(range(RESULT_WIDTH.get(fn, 0))), f"aggregate return layout at {fn:#x}")
        self.active.remove(fn)
        self.checked[fn] = effects
        return effects

    @staticmethod
    def check_returns(code, pcs, effects):
        epilogue = [
            "mov rbx,QWORD PTR [rbp-0x2628]", "mov r14,QWORD PTR [rbp-0x2630]",
            "mov r15,QWORD PTR [rbp-0x2638]", "mov rsp,rbp", "pop rbp", "ret",
        ]
        def instructions(start, count):
            index = pcs.index(start)
            return [f"{op} {','.join(args)}".rstrip() for op, args in
                    (code[p] for p in pcs[index:index+count])]
        require(instructions(0xac39, len(epilogue)) == epilogue, "parser epilogue")
        for pc, base in COPIES.items():
            seq = [
                "mov rdi,QWORD PTR [rbp-0x26b8]", f"lea rsi,[rbp-{hex(-base)}]",
                "cmp rdi,rsi", f"jbe {hex(pc+66)}", "mov rax,rsi", "mov ecx,0xe0",
                "add rax,rcx", "cmp rdi,rax", f"jae {hex(pc+66)}", "add rdi,rcx",
                "add rsi,rcx", "lea rdi,[rdi-0x1]", "lea rsi,[rsi-0x1]", "std",
                "rep movs BYTE PTR es:[rdi],BYTE PTR ds:[rsi]", "cld", f"jmp {hex(pc+74)}",
                "mov ecx,0xe0", "cld", "rep movs BYTE PTR es:[rdi],BYTE PTR ds:[rsi]",
                "mov eax,0x0", "jmp 0xac39",
            ]
            index = pcs.index(pc)
            require(instructions(pc, len(seq)) == seq and pcs[index+17] == pc+66
                    and pcs[index+20] == pc+74, "224-byte result transport")
            require(-9920 <= base and base+224 <= 0, "result outside parser frame")
        temporary_drops = set()
        for maker, base, drops in [(0x8b93, -5224, (0x8c66, 0x8d6c)),
                                  (0x907d, -5864, (0x9150, 0x9256)),
                                  (0x9567, -6504, (0x963a, 0x9740))]:
            require(effects.calls[maker] == (0xf3eb, ("frame", base))
                    and all(effects.calls[p] == (0x66ce, ("frame", base+8)) for p in drops),
                    "temporary must drop its own returned payload")
            temporary_drops.update(drops)
        require(temporary_drops == {pc for pc, (target, _) in effects.calls.items() if target == 0x66ce},
                "unexpected temporary drop")


def quote(effects):
    """Use the same caller-relative origin for direct, return-address and aggregate stores."""
    all_stores = set()
    call_stores = set()
    for pc in effects.calls:
        call_stores.add((pc, 0, 8))
    for pc, writes in effects.writes.items():
        for offset, size in writes:
            row = pc, offset+9928, size
            all_stores.add(row)
            if pc in effects.calls:
                call_stores.add(row)
    all_stores.update(call_stores)
    lines = ["import HttpHeaderFrame", "namespace HeaderFrameSites", "open Vva.HttpRejection.HeaderFrame"]
    headers = ", ".join(f"⟨{off+9928},10⟩" for off in COPIES.values())
    copies = ", ".join(f"(0x{pc:x},{-off})" for pc, off in COPIES.items())
    lines += [f"def headers : List Area := [{headers}]",
              f"def copies : List (Nat × Nat) := [{copies}]",
              "def acrossCalls := saved ++ ownersAndFlags ++ headers"]
    for label, stores, cells in (("body", all_stores, "saved"), ("calls", call_stores, "acrossCalls")):
        rows = sorted(stores)
        parts = []
        for at in range(0, len(rows), 12):
            part = f"{label}{at}"
            parts.append(part)
            literals = ", ".join(f"(0x{pc:x}, ⟨{off},{n}⟩)" for pc, off, n in rows[at:at+12])
            lines += [f"def {part} : List Store := [{literals}]",
                      f"theorem {part}OK : {part}.all (safe {cells}) = true := by decide"]
        lines += [f"def {label} := " + " ++ ".join(parts),
                  f"theorem {label}OK : {label}.all (safe {cells}) = true := by",
                  f"  simp [{label}, " + ", ".join(p+"OK" for p in parts) + "]"]
    lines += ["theorem fits : acrossCalls.all (fun c => decide (c.stop ≤ 9944)) = true := by decide",
              "end HeaderFrameSites", ""]
    return "\n".join(lines)


def controls(image, scratch, name_status):
    # Static controls are read as data by objdump. Each rejection identifies
    # the failed semantic check, independently of the full-image identity.
    cases = [
        (0x7b87, "60f6ffff", "b0f6ffff", "owner overwritten"),
        (0xdcb3, "f30f7f4f10", "f30f7f4f20", "aggregate return layout"),
        (0xc551, "b901000000", "b902000000", "option tag dispatch"),
        (0x67a1, "488b7df0", "488b7de8", "release pointer origin"),
        (0xf721, "488b9d50ffffff", "488b9d58ffffff", "callee-save restore"),
        (0x81bb, "e81b430000", "e80ee5ffff", "cleanup order or slot"),
        (0x8d2c, "0f846c000000", "0f848f000000", "cleanup predecessor"),
        (0x817e, "0f84b3000000", "0f842d000000", "error tag or payload missing"),
        (0x81a7, "0fb785a4f2ffff", "0fb785a2f2ffff", "invalid-name status spill or payload"),
        (0x8218, "f3a4fc", "f3a4fd", "224-byte result transport"),
    ]
    changed = scratch / "control"
    for pc, old, new, reason in cases:
        old, new = bytes.fromhex(old), bytes.fromhex(new)
        require(len(old) == len(new) and image[pc:pc+len(old)] == old, "control preimage")
        changed.write_bytes(image[:pc] + new + image[pc+len(old):])
        try:
            audit = Audit(changed, name_status)
            audit.check_primitives()
            audit.function(PARSER)
        except ValueError as err:
            require(reason in str(err), f"control at {pc:#x} expected {reason}, got {err}")
        else:
            raise ValueError(f"accepted control at {pc:#x}")
    return len(cases)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("image", type=Path)
    cli.add_argument("--lean", default="lean")
    cli.add_argument("--name-status", type=int, default=400, help="expected invalid-name status")
    cli.add_argument("--emit-sites", type=Path, help="save the kernel-checked site table")
    args = cli.parse_args()
    lean = shutil.which(args.lean)
    if lean is None:
        cli.error(f"cannot find Lean executable {args.lean!r}")
    lean = os.path.abspath(lean)
    source = Path(__file__).with_name("HttpHeaderFrame.lean").resolve()
    image = args.image.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        path = scratch / "image"
        path.write_bytes(image)
        audit = Audit(path, args.name_status)
        audit.check_primitives()
        effects = audit.function(PARSER)
        require(len(effects.calls) == 83 and set(audit.checked) == set(BODIES), "incomplete call graph")
        sites = quote(effects)
        (scratch / source.name).write_bytes(source.read_bytes())
        (scratch / "HeaderFrameSites.lean").write_text(sites)
        for module in ("HttpHeaderFrame", "HeaderFrameSites"):
            subprocess.run([lean, "-DwarningAsError=true", "-o", module+".olean", module+".lean"],
                           check=True, cwd=scratch, env={**os.environ, "LEAN_PATH": tmp})
        n = controls(image, scratch, args.name_status)
        if args.emit_sites:
            args.emit_sites.write_text(sites)
    print(f"{hashlib.sha256(image).hexdigest()}  {args.image.name}")
    print(f"{len(effects.calls)} header calls, {len(audit.checked)-1} helper bodies, "
          f"{len(effects.cuts)} ordered cleanups and result copies, name status {args.name_status}, "
          f"{n} refused controls")
    print(f"{hashlib.sha256(sites.encode()).hexdigest()}  HeaderFrameSites.lean")


if __name__ == "__main__":
    main()
