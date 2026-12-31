"""Independent byte checks on the arm64 MH_OBJECT consumed by the linker."""
from pathlib import Path
from struct import unpack_from
import sys


def check(data, static_slice):
    magic, cpu, subtype, kind, commands, size, flags, reserved = unpack_from("<8I", data)
    assert (magic, cpu, subtype, kind) == (0xFEEDFACF, 0x100000C, 0, 1)
    extra = 80 if static_slice else 0
    assert (commands, size, flags, reserved) == (4, 360 + extra, 0, 0)
    segment, build, symtab, dysymtab = 32, 264 + extra, 288 + extra, 312 + extra
    cmd, length, _, address, size, first, extent, _, _, nsec, _ = unpack_from("<II16s4Q4I", data, segment)
    sections = [(b"__text", b"__TEXT"), (b"__data", b"__DATA")]
    if static_slice:
        sections.insert(1, (b"__const", b"__DATA_CONST"))
    assert (cmd, length, address, extent, nsec) == (0x19, 232 + extra, 0, size, len(sections))
    assert first >= dysymtab + 80 and first + extent <= len(data)
    assert unpack_from("<6I", data, build) == (0x32, 24, 1, 11 << 16, 0, 0)
    cursor = 0
    changes = []
    for i, (section, owner) in enumerate(sections):
        name, segment_name, addr, n, start, align, rel, nrel, attr, *_ = unpack_from(
            "<16s16s2Q8I", data, segment + 72 + i * 80)
        assert (name.rstrip(b"\0"), segment_name.rstrip(b"\0")) == (section, owner)
        assert n and (addr, start) == (cursor, first + cursor)
        assert align == 4 and start % (1 << align) == 0
        if i == 0:
            records, count, code = rel, nrel, n
            assert attr == 0x400 and records >= first + extent and records % 8 == 0
        elif section == b"__const":
            assert (attr, rel, nrel) == (0, records + count * 8, 3)
            # NAMES: &[&str] = &["ab", "c"]. Each pointer is a byte
            # offset from the linker symbol at the head of this section.
            assert n >= 51 and unpack_from("<6Q3s", data, start) == (16, 2, 48, 2, 50, 1, b"abc")
            pointers = rel
            changes.extend((200, 244, start, start + 16, start + 47, start + 50, rel, rel + 7, rel + 12))
        else:
            writable = addr
            assert (attr, rel, nrel) == (0, 0, 0)
        cursor += n
    assert cursor == extent
    # Clang reference for _main's frame and separate argc, argv and envp.
    assert unpack_from("<7I", data, first) == (
        0xA9BD7BFD, 0x910003FD, 0x2A0003E0, 0xA90107E0, 0xF90013E2, 0x910043ED, 0xD51B441F)
    cmd, size, syms, nsym, names, nstr = unpack_from("<6I", data, symtab)
    assert (cmd, size, syms, names) == (2, 24, records + count * 8 + (24 if static_slice else 0), syms + nsym * 16)
    assert names + nstr == len(data)
    cmd, size, local, nloc, defined, ndef, undefined, nundef = unpack_from("<8I", data, dysymtab)
    assert (cmd, size, local, defined, ndef, undefined, nsym) == (11, 80, 0, nloc, 1, nloc + 1, nloc + 1 + nundef)
    functions = {}
    for i in range(nsym):
        off, kind, section, desc, value = unpack_from("<IBBHQ", data, syms + i * 16)
        assert desc == 0 and 0 < off < nstr
        name = data[names + off:data.index(b"\0", names + off)].decode("ascii")
        if i < defined:
            expected = 1 if value < code else 2 if value < writable else nsec
            assert kind == 0x0E and section == expected and value <= extent
            if static_slice and i == nloc - 1:
                assert (name, section, value) == ("l_vva_image", 2, code)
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
    if static_slice:
        assert nloc > 0
        for i, slot in enumerate((32, 16, 0)):
            assert unpack_from("<iI", data, pointers + 8 * i) == (slot, 0x0E000000 | (nloc - 1))
    changes.extend((4, 12, 156, 278 + extra, first, first + 24, records + 7, syms + 4))
    return changes


if __name__ == "__main__":
    blob = Path(sys.argv[1]).read_bytes()
    assert sys.argv[2:] in ([], ["--static-slice"])
    static_slice = bool(sys.argv[2:])
    changes = check(blob, static_slice)
    for offset in changes:
        changed = bytearray(blob)
        changed[offset] ^= 1
        try:
            check(changed, static_slice)
        except AssertionError:
            continue
        raise AssertionError(f"mutation passed at file offset {offset}")
    print(f"ok arm64 Mach-O sections, entry, symbols, relocations and {len(changes)} mutations")
