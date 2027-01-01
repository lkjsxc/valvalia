"""Position-dependent bytes and hand-checked bounds for prefix planning."""
import struct

from images import Volume


def fill(v, clusters, salt):
    """Place a distinct sector number before the patterned bytes in every sector."""
    for c in clusters:
        for i in range(v.stride):
            at = v.offset(c) + i*512
            sector = at // 512
            tag = struct.pack("<II", sector, salt)
            v.raw[at:at+512] = tag + bytes([(sector + salt) % 251]) * 504


def cards():
    for stride in (1, 2):
        v = Volume(stride=stride, copies=2, slots=32)
        unit = stride * 512
        examples = [
            ("ZERO", 0, (), 0, 0),
            ("LESS", unit-1, (2,), 65535, unit-1),
            ("EXACT", unit, (3,), 65535, unit),
            ("MORE", unit+1, (4, 5), 65535, unit+1),
            ("FRAG", 3*unit+13, (6, 7, 12, 11), 65535, 3*unit+13),
            ("EARLY", 3*unit, (20, 21), 65535, 2*unit),
            ("SURPLUS", 5, (22, 23), 65535, 5),
            ("EMPTY", 0, (24,), 65535, 0),
            ("BAD", 3*unit, (30, 31, 32), 0xfff7, 2*unit),
            ("RESERVE", 2*unit, (33, 34), 1, unit),
            ("FREE", 1, (35,), 0, 0),
            ("INVALID", 2*unit, (36, 37), 4098, unit),
            ("LOOP", 4*unit, (40, 41, 42), 41, unit),
            ("SELF", 10, (43,), 43, 0),
            ("HEAD", 3*unit, (50, 51, 52), 65535, unit),
            ("TAIL", unit+2, (51, 52), 65535, 0),
            ("MIRROR", 2*unit, (60, 61), 65535, unit),
            ("FAR", 20, (4097,), 65535, 20),
            ("MISSING", 13, (), 0, 0),
        ]
        expected = {}
        for index, (name, length, chain, end, readable) in enumerate(examples):
            v.put(index, name, chain[0] if chain else 0, length)
            if chain:
                v.chain(*chain, end=end)
                fill(v, chain, stride)
            expected[v.root+index*32] = readable
        v.raw[v.tables[1] + 2*61] ^= 1
        yield f"prefix-{unit}", v.raw, expected


def audit(data, text):
    """Evaluate the stop rule over physical claims and verify maximal clipped ranges."""
    from owners import claims
    from reports import expand, fields, records
    from orphans import word_tables

    unit = data[13] * 512
    start = next(int(entry[1]) for entry in fields(text, "map") if entry[0] == "data")
    tables = word_tables(data)
    groups, _, _ = claims(data, text)
    slot = {row[0]: int(row[1]) for row in fields(text, "slot")}
    lengths = {}
    expected = []
    for uid, kind, _, size, runs, status in records(text):
        if kind != "F":
            continue
        blocks = expand(runs)
        if status.split("+")[0] == "loop":
            blocks = blocks[:blocks.index(tables[0][blocks[-1]])]
        spans = []
        left = int(size)
        for cluster in blocks:
            word = tables[0][cluster]
            if (left == 0 or word != tables[-1][cluster] or len(groups[cluster]) != 1
                    or not (2 <= word < len(tables[0]) or word >= 65528)):
                break
            offset = start + (cluster - 2) * unit
            length = min(left, unit)
            if spans and sum(spans[-1]) == offset:
                spans[-1][1] += length
            else:
                spans.append([offset, length])
            left -= length
        amount = int(size) - left
        lengths[slot[uid]] = amount
        expected.append([str(slot[uid]), size, str(amount),
                         ",".join(f"{a}+{b}" for a, b in spans) or "-"])
    if fields(text, "plan") != expected:
        raise AssertionError("wrong numeric extents")
    return lengths


def exercise(replay):
    files = amount = 0
    for label, data, expected in cards():
        text = replay.inventory(label, data, shift=label == "prefix-512")
        lengths = audit(data, text)
        if lengths != expected:
            raise AssertionError(f"prefix lengths {lengths.items() ^ expected.items()}")
        files += len(lengths)
        amount += sum(lengths.values())
    if files != 38:
        raise AssertionError("prefix population")
    print(f"prefix_files={files} reconstructed_bytes={amount}")
