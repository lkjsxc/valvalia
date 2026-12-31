"""Single-word FAT copy edits, with independently known offsets and classifications."""
import random
import struct

from images import Volume

SEED = 640300
EDITS = 64
WORDS = [
    (0, "free"), (1, "reserved"), (2, "link"), (4097, "link"), (4098, "invalid"),
    (0xffef, "invalid"), (0xfff0, "reserved"), (0xfff6, "reserved"),
    (0xfff7, "bad"), (0xfff8, "end"), (0xfffe, "end"),
]


def variants():
    twin = Volume(copies=2, reserved=2)
    twin.link(2)
    twin.put(0, "POST.JPG", 2, 500)
    yield "equal", bytes(twin.raw), None
    # The first unused word is raw table padding, not a data cluster.
    twin.raw[twin.tables[1] + 2*4098] ^= 1
    yield "padding", twin.raw, None
    for i in range(EDITS):
        rng = random.Random(SEED + i)
        n = i // 2
        cluster = [2, 4097, 255, 256, 257, 0, 1][n] if n < 7 else rng.randrange(2, 4098)
        v = Volume(copies=2, reserved=rng.randrange(1, 5))
        if cluster >= 2:
            v.link(cluster)
            if n % 4 != 3:
                v.put(0, "POST.JPG", cluster, 500)
        word, kind = WORDS[n % len(WORDS)]
        copy = i % 2
        offsets = [table + cluster * 2 for table in v.tables]
        original = 0xfff8 if cluster == 0 else 0xffff
        assert word != original
        assert all(struct.unpack_from("<H", v.raw, at)[0] == original for at in offsets)
        struct.pack_into("<H", v.raw, offsets[copy], word)
        fields = ["diff", str(cluster)]
        for k, at in enumerate(offsets):
            fields.extend([str(at), str(word if k == copy else original), kind if k == copy else "end"])
        if cluster < 2:
            fields += ["-", "0"]
        else:
            fields += [str(v.offset(cluster)), "512"]
        yield f"copy-{SEED + i}", v.raw, ("\t".join(fields), offsets[copy],
                                            cluster >= 2 and n % 4 != 3)


def audit(data, text):
    """Recount the words directly, including discrepancies outside any walk."""
    from collections import Counter

    sector, stride, reserved, copies, roots, small, width, big = struct.unpack_from(
        "<HBHBHHxH8xI", data, 11)
    base = reserved + copies*width + (roots+15)//16
    end = 2 + ((small or big) - base) // stride

    def classify(word):
        if word < 2:
            return ("free", "reserved")[word]
        if word < end:
            return "link"
        if word < 65520:
            return "invalid"
        if word < 65527:
            return "reserved"
        if word == 65527:
            return "bad"
        return "end"

    offset = [(reserved + k*width) * sector for k in range(copies)]
    tables = [struct.unpack_from(f"<{end}H", data, at) for at in offset]
    classes = ["free", "link", "end", "bad", "reserved", "invalid"]
    records = []
    for k, table in enumerate(tables):
        counts = Counter(map(classify, table[2:]))
        records.append("\t".join(["fat", str(k), *(str(counts[c]) for c in classes)]))
    if copies == 2:
        for c, (left, right) in enumerate(zip(*tables)):
            if left == right:
                continue
            span = ((base + (c - 2) * stride) * sector, stride * sector) if c >= 2 else ("-", 0)
            records.append("\t".join(map(str, ["diff", c, offset[0] + 2*c, left, classify(left),
                                               offset[1] + 2*c, right, classify(right), *span])))
    observed = [line for line in text.decode().split("\n") if line.startswith(("fat\t", "diff\t"))]
    if observed != records:
        raise AssertionError("FAT census or disagreement incorrect")
    return len(records) - copies


def exercise(replay):
    found = [0, 0]
    negatives = set()
    for label, data, edit in variants():
        text = replay.inventory(label, data)
        diffs = [line for line in text.decode().split("\n") if line.startswith("diff\t")]
        if edit is None:
            if diffs or b"/POST.JPG\t500\t2+1\tok\n" not in text:
                raise AssertionError("equal copies")
            negatives.add(label)
            continue
        expected, at, claimed = edit
        if diffs != [expected]:
            raise AssertionError(f"incorrect FAT edit at {at}")
        copy = int(at == int(expected.split("\t")[5]))
        found[copy] += 1
        if claimed and (b"\tmirror\n" not in text or b"\tok\n" in text):
            raise AssertionError("disputed allocation marked intact")
        if sum(found) == 1:
            replay.reject("FAT census", audit, data, text.replace(expected.encode(), b""))
    if found != [32, 32] or negatives != {"equal", "padding"}:
        raise AssertionError("edit coverage")
    print(f"copy_edits={sum(found)} per_copy={found} equal=1 padding=1 seeds={SEED}..{SEED+EDITS-1}")
