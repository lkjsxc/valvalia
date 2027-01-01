"""Compare a valvalia arm64 object with its Apple Clang link.

Read only the test's own unstripped, single-object executables. This
witness expects fixed-width import stubs and unrelaxed ADRP/ADD pairs.
"""
from collections import Counter
from struct import unpack_from
import subprocess


def word(data, at):
    return unpack_from("<I", data, at)[0]


def signed(value, width):
    sign = 1 << (width - 1)
    return (value ^ sign) - sign


class Section:
    def __init__(self, data, at):
        (name, segment, self.address, self.size, self.offset, _, relocations, count, _,
         self.first, self.stride, _) = unpack_from("<16s16s2Q8I", data, at)
        self.key = (segment.rstrip(b"\0"), name.rstrip(b"\0"))
        self.data = data[self.offset:self.offset + self.size]
        self.records = [unpack_from("<iI", data, relocations + i * 8) for i in range(count)]


class Image:
    def __init__(self, data, kind):
        self.data = data
        magic, cpu, subtype, filetype, count, extent, flags, reserved = unpack_from("<8I", data)
        assert (magic, cpu, subtype, filetype, reserved) == (0xFEEDFACF, 0x100000C, 0, kind, 0)
        self.sections = {}
        self.ordered = [None]  # One-based section numbers in the symbol table.
        segments = {}
        at = 32
        for _ in range(count):
            command, length = unpack_from("<II", data, at)
            assert 8 <= length <= len(data) - at and length % 8 == 0
            if command == 0x19:  # LC_SEGMENT_64
                name, _, _, _, _, _, prot, n, attrs = unpack_from("<16s4Q4I", data, at + 8)
                segments[name.rstrip(b"\0")] = prot, attrs
                assert length == 72 + 80 * n
                for i in range(n):
                    section = Section(data, at + 72 + i * 80)
                    assert section.key not in self.sections
                    self.sections[section.key] = section
                    self.ordered.append(section)
            elif command == 0x80000028:  # LC_MAIN
                entry, = unpack_from("<Q", data, at + 8)
            elif command == 2:  # LC_SYMTAB
                symbols, total, strings, size = unpack_from("<4I", data, at + 8)
            elif command == 11:  # LC_DYSYMTAB
                self.indirect, self.length = unpack_from("<II", data, at + 56)
            at += length
        assert at == 32 + extent and strings + size <= len(data)
        self.symbols = []
        for i in range(total):
            offset, tag, index, _, value = unpack_from("<IBBHQ", data, symbols + 16 * i)
            start = strings + offset
            name = data[start:data.index(0, start, strings + size)]
            self.symbols.append((name, tag, index, value))
        self.text = self.sections[b"__TEXT", b"__text"]
        self.constants = self.sections.get((b"__DATA_CONST", b"__const"))
        if kind == 2:  # MH_EXECUTE
            assert flags & 0x200000 and entry == self.text.offset  # PIE
            assert segments[b"__TEXT"][0] == 5 and segments[b"__DATA"][0] == 3
            if self.constants:
                assert segments[b"__DATA_CONST"][1] & 0x10  # SG_READ_ONLY

    def import_name(self, target):
        stubs = self.sections[b"__TEXT", b"__stubs"]
        offset = target - stubs.address
        assert 0 <= offset < stubs.size and offset % stubs.stride == 0
        slot = stubs.first + offset // stubs.stride
        assert slot < self.length
        return self.symbols[word(self.data, self.indirect + slot * 4)][0]


def compare(obj, exe, rebases):
    old, new = obj.text, exe.text
    assert old.size == new.size == len(old.data) == len(new.data)
    restored = bytearray(new.data)
    counts = Counter()
    used = set()
    records = iter(reversed(old.records))
    end = 0
    for site, record in records:
        index = record & 0xFFFFFF
        name, tag, section, value = obj.symbols[index]
        assert end <= site < new.size and site % 4 == 0
        pc = new.address + site
        insn = word(new.data, site)
        if record >> 24 == 0x2D:  # BRANCH26 to an imported symbol
            assert (tag, section, value) == (1, 0, 0)
            assert word(old.data, site) == 0x94000000 and insn >> 26 == 0b100101
            target = pc + 4 * signed(insn & 0x3FFFFFF, 26)
            assert exe.import_name(target) == name
            counts["calls"] += 1
            used.add(name)
            end = site + 4
        else:  # PAGE21 and PAGEOFF12 name the same local symbol.
            assert record >> 24 == 0x3D
            companion = next(records)
            assert companion == (site + 4, 0x4C000000 | index)
            reg = insn & 31
            assert reg not in (18, 29, 31)
            # Only the immediate fields may have changed. Both instructions
            # must keep the register named by the original pair.
            assert word(old.data, site) == (insn & 0x9F00001F) == (0x90000000 | reg)
            add = word(new.data, site + 4)
            template = 0x91000000 | (reg << 5) | reg
            assert word(old.data, site + 4) == (add & ~(4095 << 10)) == template
            destination = obj.ordered[section]
            offset = value - destination.address
            assert tag == 14 and 0 <= offset <= destination.size
            expected = exe.sections[destination.key].address + offset
            # ADRP uses 4 KiB units even on a host with 16 KiB pages.
            high, low = (insn >> 5) & 0x7FFFF, (insn >> 29) & 3
            pages = signed((high << 2) | low, 21)
            target = (pc & -4096) + (pages << 12) + ((add >> 10) & 4095)
            assert target == expected, (site, name, hex(target), hex(expected))
            counts["addresses"] += 1
            end = site + 8
        restored[site:end] = old.data[site:end]
    # Compare every other byte, including internal branches and jump tables.
    assert restored == old.data
    assert used == {name for name, tag, _, _ in obj.symbols if tag == 1}

    old, new = obj.constants, exe.constants
    assert bool(old) == bool(new)
    expected = {}
    if old:
        assert old.size == new.size == len(old.data) == len(new.data)
        restored = bytearray(new.data)
        for site, record in old.records:
            assert record >> 24 == 0x0E and site % 8 == 0 and 0 <= site <= old.size - 8
            assert obj.symbols[record & 0xFFFFFF] == (b"l_vva_image", 14, 2, old.address)
            offset, = unpack_from("<Q", old.data, site)
            assert offset < old.size and new.address + site not in expected
            expected[new.address + site] = new.address + offset
            restored[site:site + 8] = old.data[site:site + 8]
        assert restored == old.data
        counts["pointers"] = len(expected)
    assert rebases == expected
    return counts


def reject_changes(source, linked, rebases):
    # choice.vva.o contains the static slice ["ab", "c"]. Change only
    # in-memory copies of the observations, never the executable on disk.
    base = linked.constants.address
    assert rebases == {base: base + 16, base + 16: base + 48, base + 32: base + 50}

    def reject(image, pointers):
        try:
            compare(source, image, pointers)
        except AssertionError:
            return
        raise AssertionError("accepted a changed link result")

    def change(offset, bit):
        data = bytearray(linked.data)
        data[offset] ^= bit
        reject(Image(bytes(data), 2), rebases)

    # Flip one immediate bit each in BL, ADRP and ADD.
    for kind, byte, bit in ((0x2D, 0, 1), (0x3D, 0, 32), (0x4C, 1, 4)):
        site = next(site for site, record in source.text.records if record >> 24 == kind)
        change(linked.text.offset + site + byte, bit)
    change(linked.text.offset, 1)
    change(linked.constants.offset + 48, 1)
    reject(linked, {})
    reject(linked, {**rebases, base: base + 17})


def check(obj, executable, *, controls=False):
    if not __debug__:
        raise ValueError("link checks require Python assertions")
    source = Image(obj.read_bytes(), 1)
    linked = Image(executable.read_bytes(), 2)
    # Apple's tool resolves both classic and chained fixups into address pairs.
    rebases = {}
    if linked.constants:
        report = subprocess.check_output(["xcrun", "dyld_info", "-fixups", executable],
                                         text=True, timeout=30)
        for row in map(str.split, report.splitlines()):
            if row[:2] == ["__DATA_CONST", "__const"]:
                assert len(row) == 5 and row[3] == "rebase"
                address = int(row[2], 16)
                assert address not in rebases
                rebases[address] = int(row[4], 16)
    counts = compare(source, linked, rebases)
    if controls:
        reject_changes(source, linked, rebases)
    return counts


if __name__ == "__main__":
    from pathlib import Path
    import sys
    import tempfile

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from macos_hardware import verify

    if len(sys.argv) != 2:
        sys.exit("usage: macos_link.py SMOKE_DIRECTORY")
    folder = Path(sys.argv[1]).resolve()
    verify(folder, "macos-smoke.sh")
    objects = sorted(folder.glob("*.o"))
    if len(objects) != 6 or folder / "choice.vva.o" not in objects:
        sys.exit("expected the six smoke objects including choice.vva.o")
    host = subprocess.check_output(["sw_vers", "-productVersion"], text=True).strip()
    with tempfile.TemporaryDirectory() as temp:
        guest = Path(temp) / "guest"
        for minimum in dict.fromkeys(("11.0", host)):
            totals = Counter()
            for obj in objects:
                subprocess.run(["clang", "-arch", "arm64", f"-mmacosx-version-min={minimum}",
                                "-Wl,-dead_strip", obj, "-o", guest], check=True, timeout=90)
                totals.update(check(obj, guest, controls=obj.name == "choice.vva.o"))
            print(f"target={minimum}, {totals['addresses']} addresses, {totals['calls']} imported "
                  f"calls, {totals['pointers']} constant pointers, rejected seven changes")
