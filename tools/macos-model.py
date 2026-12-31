"""Bind the Darwin imports in our LLD test executable to Linux ABI witnesses.

Use only the image produced by the accompanying test. This is neither a
loader for arbitrary files nor an implementation of the macOS kernel.
"""
import sys
from pathlib import Path
from struct import unpack_from

IMPORTS = {
    "_read", "_write", "_mmap", "_mprotect", "_munmap", "__exit", "___error", "_signal"
}


def require(condition, error):
    if not condition:
        raise ValueError(error)


def rebases(stream, segments):
    """Read LLD's LC_DYLD_INFO_ONLY pointer rebases as file offsets."""
    ops = iter(stream)

    def uleb():
        value = 0
        for shift in range(0, 64, 7):
            byte = next(ops)
            value |= (byte & 127) << shift
            if byte < 128:
                return value
        raise ValueError("invalid ULEB in dyld info")

    typed = False
    cursor = end = 0
    for byte in ops:
        op, arg = byte & 0xF0, byte & 15
        if byte == 0:
            require(not any(ops), "nonzero dyld info padding")
            return
        if byte == 0x11:  # SET_TYPE_IMM, pointer
            typed = True
        elif op == 0x20:  # SET_SEGMENT_AND_OFFSET_ULEB
            _, _, start, size, _ = segments[arg]
            cursor, end = start + uleb(), start + size
        elif op in (0x30, 0x40):  # ADD_ADDR
            cursor += uleb() if op == 0x30 else arg * 8
        else:
            require(typed and op in (0x50, 0x60, 0x70, 0x80), "unsupported dyld rebase")
            count = arg if op == 0x50 else 1 if op == 0x70 else uleb()
            stride = 8 + (uleb() if op in (0x70, 0x80) else 0)
            for _ in range(count):
                require(cursor % 8 == 0 and cursor + 8 <= end, "invalid dyld pointer site")
                yield cursor
                cursor += stride
    raise ValueError("missing dyld rebase terminator")


def image_pointers(obj):
    """Map object slots to their targets, relative to the constant section."""
    require(unpack_from("<4I", obj) == (0xFEEDFACF, 0x100000C, 0, 1), "arm64 object required")
    require(unpack_from("<I", obj, 32)[0] == 0x19, "expected object segment")
    count = unpack_from("<I", obj, 96)[0]
    if count == 2:
        return {}
    require(count == 3 and obj[184:192] == b"__const\0", "expected object constants")
    extent, start, _, records, nrel = unpack_from("<Q4I", obj, 224)
    require(nrel and start + extent <= len(obj), "invalid constant data")
    result = {}
    for i in range(nrel):
        slot, entry = unpack_from("<iI", obj, records + 8 * i)
        require(entry >> 24 == 0x0E and 0 <= slot <= extent - 8 and slot % 8 == 0, "bad UNSIGNED slot")
        target = unpack_from("<Q", obj, start + slot)[0]
        require(slot not in result and target < extent, "duplicate slot or invalid addend")
        result[slot] = target
    return result


def check_guest(elf, data, rx, writable, constants, pointers):
    """Bind the executed ELF to the linked bytes and the object addends."""
    phoff = unpack_from("<Q", elf, 32)[0]
    width, count = unpack_from("<HH", elf, 54)
    require(width == 56 and count == 4, "unexpected guest headers")
    code, const, state, stack = [unpack_from("<II6Q", elf, phoff + i * width) for i in range(count)]
    require([p[:2] for p in (code, const, state, stack)] ==
            [(1, 5), (1, 4), (1, 6), (0x6474E551, 6)], "unexpected guest protections")
    require(code[5] == code[6] and code[5] >= rx and const[5] == const[6] == writable - rx,
            "unexpected guest text or constant size")
    require(code[3] + code[6] == const[3] and const[3] + const[6] == state[3], "guest segment gap")
    base = const[3] - rx
    first = code[2] + code[5] - rx
    require(elf[first:first + rx] == data[:rx], "guest text differs from linked image")
    for slot, target in pointers.items():
        offset = const[2] + constants[0] - rx + slot
        actual = unpack_from("<Q", elf, offset)[0]
        require(actual == base + constants[0] + target, "guest pointer differs from object")


def assembly(data, obj, elf=None):
    magic, cpu, _, kind, commands, size, flags, _ = unpack_from("<8I", data)
    require((magic, cpu, kind) == (0xFEEDFACF, 0x100000C, 2), "arm64 MH_EXECUTE required")
    require(flags & 0x200000, "expected a position independent executable")
    start = text = slots = symbols = indirect = stream = None
    constants = None
    at = 32
    segments = {}
    for _ in range(commands):
        cmd, length = unpack_from("<II", data, at)
        require(length >= 8 and at + length <= 32 + size, "bad load command extent")
        if cmd == 0x19:
            name, address, n, offset, extent, _, prot, count = unpack_from("<16s4Q3I", data, at + 8)
            name = name.rstrip(b"\0")
            require(not (prot & 2 and prot & 4), "writable executable mapping")
            if name == b"__DATA_CONST":
                require(unpack_from("<I", data, at + 68)[0] & 16, "missing SG_READ_ONLY")
            require(name not in segments, "duplicate segment")
            segments[name] = (address, n, offset, extent, prot)
            for i in range(count):
                site = at + 72 + i * 80
                section = data[site:site + 16].rstrip(b"\0")
                if section == b"__la_symbol_ptr":
                    require(name == b"__DATA", "lazy symbols outside writable data")
                    _, nbytes, first = unpack_from("<QQI", data, site + 32)
                    index, = unpack_from("<I", data, site + 68)
                    slots = first, nbytes, index
                if section == b"__text":
                    _, extent, begin = unpack_from("<QQI", data, site + 32)
                    text = begin, begin + extent
                if section == b"__const":
                    require(name == b"__DATA_CONST" and constants is None, "bad constant section")
                    _, extent, begin = unpack_from("<QQI", data, site + 32)
                    constants = begin, begin + extent
        if cmd == 0x80000028:
            start, = unpack_from("<Q", data, at + 8)
        if cmd == 2:
            symbols = unpack_from("<4I", data, at + 8)
        if cmd == 11:
            indirect = unpack_from("<II", data, at + 56)
        if cmd == 0x80000022:
            offset, extent = unpack_from("<II", data, at + 8)
            stream = data[offset:offset + extent]
        at += length
    require(at == size + 32, "incomplete load commands")
    require(all(v is not None for v in (text, slots, symbols, indirect, start, stream)), "missing dynamic metadata")
    require(text[0] <= start < text[1] and start % 4 == 0, "entry outside text")
    base, rx, offset, n, prot = segments[b"__TEXT"]
    require(offset == 0 and n == rx and prot == 5 and rx % 16384 == 0, "bad text mapping")
    end = rx
    for name in (b"__DATA_CONST", b"__DATA"):
        addr, size, off, extent, prot = segments[name]
        require(addr == base + end and end == off and size == extent and prot & 1, "unexpected data layout")
        end += size
    first, length, index = slots
    writable = segments[b"__DATA"][2]
    require(writable <= first and first + length <= end <= len(data), "lazy pointer range outside data")
    require(length == 8 * len(IMPORTS), "unexpected imported symbol count")
    symoff, count, stroff, strsize = symbols
    indir, num = indirect
    require(index + len(IMPORTS) <= num, "truncated indirect symbols")
    output = [
        '.section .guest,"ax"', '.global guest_main', 'guest_base:', f'.set guest_main,.+{start}',
        f'.incbin "guest.macho",0,{rx}', '.section .constants,"a"',
    ]
    # Slide exactly the pointers the loader would adjust, then make the
    # whole constant segment read-only. Bind lazy imports separately below.
    cursor = rx
    lazy = set(range(first, first + length, 8))
    expected = image_pointers(obj)
    require(bool(expected) == (constants is not None), "object and linked constant sections disagree")
    if elf is not None:
        check_guest(elf, data, rx, writable, constants, expected)
    for slot in rebases(stream, list(segments.values())):
        if slot in lazy:
            lazy.remove(slot)
            continue
        require(constants and rx <= constants[0] <= slot and slot + 8 <= constants[1] <= writable,
                "rebase outside constant section")
        pointer = unpack_from("<Q", data, slot)[0] - base
        require(constants[0] <= pointer < constants[1], "pointer outside constant section")
        require(expected.pop(slot - constants[0], None) == pointer - constants[0],
                "linked pointer differs from object")
        require(slot >= cursor, "overlapping rebases")
        if slot > cursor:
            output.append(f'.incbin "guest.macho",{cursor},{slot-cursor}')
        output.append(f'.quad guest_base+{pointer}')
        cursor = slot + 8
    require(not lazy and not expected, "missing rebases")
    if cursor < writable:
        output.append(f'.incbin "guest.macho",{cursor},{writable-cursor}')
    output.append('.section .pages,"aw"')
    if writable < first:
        output.append(f'.incbin "guest.macho",{writable},{first-writable}')
    found = set()
    for i in range(len(IMPORTS)):
        entry, = unpack_from("<I", data, indir + 4 * (index + i))
        require(entry < count, "missing symbol")
        string, = unpack_from("<I", data, symoff + 16 * entry)
        symbol = data[stroff+string:stroff+strsize].split(b"\0", 1)[0].decode("ascii")
        require(symbol in IMPORTS and symbol not in found, "invalid or repeated import")
        found.add(symbol)
        output.append(f'.quad shim_{symbol}')
    output.append(f'.incbin "guest.macho",{first + length},{end - first - length}')
    return "\n".join(output) + "\n"


if __name__ == "__main__":
    args = sys.argv[1:]
    verify = args[-1:] == ["--verify"]
    if verify:
        args.pop()
    if args[1:] == ["--effects"]:
        IMPORTS.update({"_clock_gettime", "_getentropy"})
    elif args[1:] == ["--clock"]:
        IMPORTS.add("_clock_gettime")
    else:
        require(len(args) == 1, "expected object and optional test option")
    guest = Path("model").read_bytes() if verify else None
    result = assembly(Path("guest.macho").read_bytes(), Path(args[0]).read_bytes(), guest)
    if not verify:
        print(result, end="")
