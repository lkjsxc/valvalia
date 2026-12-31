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


def assembly(data):
    magic, cpu, _, kind, commands, size, flags, _ = unpack_from("<8I", data)
    require((magic, cpu, kind) == (0xFEEDFACF, 0x100000C, 2), "arm64 MH_EXECUTE required")
    require(flags & 0x200000, "expected a position independent executable")
    start = text = slots = symbols = indirect = None
    at = 32
    segments = {}
    for _ in range(commands):
        cmd, length = unpack_from("<II", data, at)
        require(length >= 8 and at + length <= 32 + size, "bad load command extent")
        if cmd == 0x19:
            name, address, n, offset, extent, _, prot, count = unpack_from("<16s4Q3I", data, at + 8)
            name = name.rstrip(b"\0")
            require(not (prot & 2 and prot & 4), "writable executable mapping")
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
        if cmd == 0x80000028:
            start, = unpack_from("<Q", data, at + 8)
        if cmd == 2:
            symbols = unpack_from("<4I", data, at + 8)
        if cmd == 11:
            indirect = unpack_from("<II", data, at + 56)
        at += length
    require(at == size + 32, "incomplete load commands")
    require(all(v is not None for v in (text, slots, symbols, indirect, start)), "missing dynamic metadata")
    require(text[0] <= start < text[1] and start % 4 == 0, "entry outside text")
    base, rx, offset, n, prot = segments[b"__TEXT"]
    require(offset == 0 and n == rx and prot == 5 and rx % 16384 == 0, "bad text mapping")
    end = rx
    for name in (b"__DATA_CONST", b"__DATA"):
        addr, size, off, extent, prot = segments[name]
        require(addr == base + end and end == off and size == extent and prot & 1, "unexpected data layout")
        end += size
    first, length, index = slots
    require(rx <= first and first + length <= end <= len(data), "lazy pointer range outside data")
    require(length == 8 * len(IMPORTS), "unexpected imported symbol count")
    symoff, count, stroff, strsize = symbols
    indir, num = indirect
    require(index + len(IMPORTS) <= num, "truncated indirect symbols")
    output = [
        '.section .guest,"ax"', '.global guest_main', f'.set guest_main,.+{start}',
        f'.incbin "guest.macho",0,{rx}', '.section .pages,"aw"',
    ]
    if rx < first:
        output.append(f'.incbin "guest.macho",{rx},{first-rx}')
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
    if sys.argv[1:] == ["--effects"]:
        IMPORTS.update({"_clock_gettime", "_getentropy"})
    else:
        require(len(sys.argv) == 1, "unexpected test option")
    print(assembly(Path("guest.macho").read_bytes()), end="")
