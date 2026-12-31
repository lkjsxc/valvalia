"""Independent byte checks on the arm64 MH_OBJECT consumed by the linker."""
from pathlib import Path
from struct import unpack_from
import sys


def check(data):
    magic, cpu, subtype, kind, commands, size, flags, reserved = unpack_from("<8I", data)
    assert (magic, cpu, subtype, kind) == (0xFEEDFACF, 0x100000C, 0, 1)
    assert (commands, size, flags, reserved) == (4, 360, 0, 0)
    segment, build, symtab, dysymtab = 32, 264, 288, 312
    cmd, length, _, address, size, first, extent, _, _, nsec, _ = unpack_from("<II16s4Q4I", data, segment)
    assert (cmd, length, address, extent, nsec) == (0x19, 232, 0, size, 2)
    assert first >= dysymtab + 80 and first + extent <= len(data)
    assert unpack_from("<6I", data, build) == (0x32, 24, 1, 11 << 16, 0, 0)
    cursor = 0
    for i, (section, owner) in enumerate(((b"__text", b"__TEXT"), (b"__data", b"__DATA"))):
        name, segment_name, addr, n, start, align, rel, nrel, attr, *_ = unpack_from(
            "<16s16s2Q8I", data, segment + 72 + i * 80)
        assert (name.rstrip(b"\0"), segment_name.rstrip(b"\0")) == (section, owner)
        assert n and (addr, start) == (cursor, first + cursor)
        assert 2 <= align <= 14 and start % (1 << align) == 0
        if i == 0:
            records, count, code = rel, nrel, n
            assert attr == 0x400 and records >= first + extent and records % 8 == 0
        else:
            assert (attr, rel, nrel) == (0, 0, 0)
        cursor += n
    assert cursor == extent
    # Clang reference for _main's frame and separate argc, argv and envp.
    assert unpack_from("<7I", data, first) == (
        0xA9BD7BFD, 0x910003FD, 0x2A0003E0, 0xA90107E0, 0xF90013E2, 0x910043ED, 0xD51B441F)
    cmd, size, syms, nsym, names, nstr = unpack_from("<6I", data, symtab)
    assert (cmd, size, syms, names) == (2, 24, records + count * 8, syms + nsym * 16)
    assert names + nstr == len(data)
    cmd, size, local, nloc, defined, ndef, undefined, nundef = unpack_from("<8I", data, dysymtab)
    assert (cmd, size, local, defined, ndef, undefined, nsym) == (11, 80, 0, nloc, 1, nloc + 1, nloc + 1 + nundef)
    functions = {}
    for i in range(nsym):
        off, kind, section, desc, value = unpack_from("<IBBHQ", data, syms + i * 16)
        assert desc == 0 and 0 < off < nstr
        name = data[names + off:data.index(b"\0", names + off)].decode("ascii")
        if i < defined:
            assert kind == 0x0E and section == (1 if value < code else 2) and value <= extent
        elif i == defined:
            assert (name, kind, section, value) == ("_main", 0x0F, 1, 0)
        else:
            assert (kind, section, value) == (1, 0, 0)
            functions[i] = name
    assert sorted(functions.values()) == sorted([
        "_signal", "_write", "_read", "_mmap", "_munmap", "_mprotect", "__exit", "___error"])
    used = set()
    previous = code
    pair = None
    for i in range(count):
        site, record = unpack_from("<iI", data, records + 8 * i)
        kind, index = record >> 24, record & 0xFFFFFF
        assert 0 <= site < previous and site % 4 == 0
        previous = site
        word, = unpack_from("<I", data, first + site)
        if pair is not None:
            assert (kind, site, index) == (0x3D, pair[0] - 4, pair[1])
            assert word == 0x90000000 | pair[2]
            pair = None
        elif kind == 0x4C:
            register = word & 31
            assert register not in (18, 29, 31)
            assert index < nloc and word == 0x91000000 | register << 5 | register
            pair = site, index, register
        else:
            assert kind == 0x2D and word == 0x94000000 and index in functions
            used.add(index)
    assert pair is None and used == set(functions)
    return first, records, syms


if __name__ == "__main__":
    blob = Path(sys.argv[1]).read_bytes()
    first, records, symbols = check(blob)
    for offset in (4, 12, 156, 276 + 2, first, first + 24, records + 7, symbols + 4):
        changed = bytearray(blob)
        changed[offset] ^= 1
        try:
            check(changed)
        except AssertionError:
            continue
        raise AssertionError(f"mutation passed at file offset {offset}")
    print("ok arm64 Mach-O sections, entry, symbols, relocations and eight mutations")
