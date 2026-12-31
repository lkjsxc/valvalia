"""Authored VFAT runs, including crossings between nonadjacent clusters."""
import struct

from images import Volume

OFFSETS = (*range(1, 11, 2), *range(14, 26, 2), 28, 30)


def slots(alias, name):
    checksum = 0
    for octet in alias:
        checksum = (((checksum & 1) << 7) + (checksum >> 1) + octet) % 256
    raw = name.encode("utf-16-le", errors="surrogatepass")
    if len(raw) % 26:
        raw += b"\0\0"
        raw += b"\xff" * (-len(raw) % 26)
    entries = []
    for index in range(0, len(raw), 26):
        entry = bytearray(32)
        entry[0] = 1 + index // 26
        entry[11] = 15
        entry[13] = checksum
        for j, pos in enumerate(OFFSETS):
            entry[pos:pos+2] = raw[index+2*j:index+2*j+2]
        entries.append(entry)
    entries[-1][0] |= 0x40
    return entries[::-1]


def run(alias, n):
    valid = ["one", "a" * 13, "d" * 26, "e" * 12 + "🌙.bin", "雪景色 04.jpg",
             "z" * 255, "cafe\u0301—raw", "🌿" * 6 + "𐐷" + "B" * 20]
    if n < len(valid):
        return slots(alias, valid[n]), valid[n]
    malformed = {8: "\ud800", 9: "x\udc42", 10: "a" * 256,
                 11: "a/b", 12: "tab\tname", 13: "bad\ufffftail"}
    if n in malformed:
        return slots(alias, malformed[n]), None
    seq = slots(alias, "A" * 29)
    if n == 14:
        seq[1][0] = 1                 # missing ordinal 2
    elif n == 15:
        seq[1][0] = 229               # deleted
    elif n == 16:
        seq[0][0] &= 31               # missing LAST
    elif n == 17:
        seq[1][13] ^= 1               # inconsistent checksum
    elif n == 18:
        for e in seq:
            e[13] ^= 1                # wrong alias checksum
    elif n == 19:
        seq[2][12] = 1                # type
    elif n == 20:
        seq[0][26] = 1                # cluster field
    elif n == 21:
        seq[0][30] = 0                # malformed padding
    elif n == 22:
        seq[0][7:9] = b"\xff\xff"    # padding before NUL
    elif n == 23:
        seq[2][1:3] = b"\0\0"        # interior NUL
    else:
        raise ValueError(n)
    return seq, None


def corpus():
    for nested in (False, True):
        v = Volume(slots=16 if nested else 24*48+1)
        parents = [2 + i * 7 for i in range(24*3 + 1)]
        if nested:
            v.put(0, "ALBUM", parents[0], attr=16)
            v.chain(*parents)

        def offset(slot):
            if nested:
                return v.offset(parents[slot // 16]) + (slot % 16) * 32
            return v.root + slot * 32

        for i in range(24*48):
            v.raw[offset(i)] = 229
        expected = {}
        for i in range(24):
            alias = f"REC{i + 24 * nested:05}JPG".encode()
            seq, valid = run(alias, i)
            slot = 48 * i + 15
            for j, raw in enumerate(seq):
                at = offset(slot + j)
                v.raw[at:at+32] = raw
            for duplicate in (False, True):
                at = offset(slot + len(seq) + duplicate)
                struct.pack_into("<11sB", v.raw, at, alias, 32)
                name = None if duplicate else valid
                expected[at] = (alias[:8].decode()+".JPG", offset(slot) if name else None, name)
        yield "nested" if nested else "root", v.raw, expected


def audit(data, text):
    from reports import expand, fields, records

    rows = records(text)
    slots = fields(text, "slot")
    if len(rows) != len(slots):
        raise AssertionError("missing physical alias")
    result = {}
    directories = {}
    root = (int.from_bytes(data[14:16], "little")
            + data[16]*int.from_bytes(data[22:24], "little")) * 512
    roots = int.from_bytes(data[17:19], "little")
    base = root + ((roots+15)//16)*512
    width = data[13]*512
    for row, metadata in zip(rows, slots, strict=True):
        uid, offset, parent, first, start, name = metadata
        at, directory = int(offset), int(parent)
        if directory:
            if directory not in directories or at < base:
                raise AssertionError("missing directory")
            prefix, clusters = directories[directory]
            if (at-base)//width + 2 not in clusters:
                raise AssertionError("slot outside parent chain")
        else:
            prefix = ""
            if not root <= at < root + roots*32:
                raise AssertionError("slot outside declared root")
        raw = data[at:at+32]
        alias = raw[:8].decode("ascii").rstrip()
        ext = raw[8:11].decode("ascii").rstrip()
        if ext:
            alias += "." + ext
        if (uid != row[0] or row[2] != prefix + "/" + alias or at in result or at % 32
                or int(first) != struct.unpack_from("<H", raw, 26)[0]
                or int(row[3]) != struct.unpack_from("<I", raw, 28)[0]
                or row[1] != ("D" if raw[11]&16 else "F")):
            raise AssertionError("physical identity differs from short slot")
        if row[1] == "D":
            directories[at] = row[2], set(expand(row[4]))
        if start == "-":
            if name != "-":
                raise AssertionError("long name without a run")
            result[at] = (alias, None, None)
        else:
            if data[int(start)] & 0xc0 != 0x40 or not name:
                raise AssertionError("invalid long-name anchor")
            result[at] = (alias, int(start), name)
    return result


def exercise(replay):
    named = total = 0
    for label, data, expected in corpus():
        text = replay.inventory("lfn-" + label, data)
        observed = audit(data, text)
        if label == "nested":
            first = min(observed)
            if observed.pop(first) != ("ALBUM", None, None):
                raise AssertionError("lost directory")
        if observed != expected:
            raise AssertionError(f"{label} alias or long name {observed.items() ^ expected.items()}")
        total += len(expected)
        named += sum(name is not None for _, _, name in observed.values())
        if label == "root":
            replay.reject("physical identity", audit, data, text.replace(b"REC00000", b"ERR00000", 1))
    if (total, named) != (96, 16):
        raise AssertionError("name population")
    print("name_runs=48 accepted=16 rejected=32 following_aliases=48")
