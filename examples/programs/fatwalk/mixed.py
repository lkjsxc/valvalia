"""Fragmented, partly damaged cards with reproducible payloads and ownership."""
from random import Random
import struct

from images import Volume
from longnames import slots
from payloads import fill

FIRST = 641000
COUNT = 128


def make(seed, maximum=False):
    rng = Random(seed)
    n = 8157 if maximum else rng.randrange(4085, 5120)
    v = Volume(clusters=n, stride=2, copies=2, reserved=2 if maximum else rng.randrange(1, 6),
               slots=33, wide=True)
    # One declared sector left after the final complete cluster.
    v.raw.extend(b"\x7f" * 512)
    struct.pack_into("<I", v.raw, 32, len(v.raw) // 512)
    if maximum:
        assert len(v.raw) == 8 << 20
    pool = rng.sample(range(40, n), 20)
    a, b, c, d, e, f, g, h, j, k, m, p, q, r, s = pool[:15]
    v.put(0, "ALBUM", 2, attr=16)
    v.put(1, "ALIAS", 2, attr=16)
    v.chain(2, 7)
    v.deleted(2, 32)
    v.put(0, "SNAP.JPG", a, 2033, parent=7)
    v.chain(a, b)
    v.put(2, "ALSO.JPG", c, 1500)
    v.link(c, b)
    v.put(3, "MIRROR", d, 1500)
    v.chain(d, e)
    v.raw[v.tables[seed % 2]+2*e] = 0xf7
    v.put(4, "BROKEN", f, 1555)
    v.chain(f, g, end=0)
    v.put(5, "SMALL", h, rng.randint(1, 1024))
    v.link(h)
    v.put(6, "LAST", n+1, 1024)
    v.link(n+1)
    v.chain(j, k, m, end=j)
    v.chain(p, q, end=b)
    v.link(r, 0xfff7)
    v.link(s, 0xfff4)
    for slot in range(7, 15):
        v.raw[v.root + slot*32] = 229
    seq = slots(b"TRIP~1  RAW", f"0123456789ab🌙-trip-{seed}.raw")
    for i, entry in enumerate(seq):
        at = v.root + (15+i)*32
        v.raw[at:at+32] = entry
    v.put(15+len(seq), "TRIP~1.RAW", 10, 2048+rng.randint(1, 1024))
    v.chain(10, 11, 30)
    fill(v, [a, b, c, d, e, f, g, h, 10, 11, 30, n+1], seed)
    return v.raw


def longest():
    # Minimum overhead with 512-byte clusters, one FAT and one root sector.
    v = Volume(clusters=16318, slots=16)
    v.put(0, "LAST", 16319, 512)
    v.link(16319)
    v.chain(*range(2, 16319))
    fill(v, [16319], 99)
    assert len(v.raw) == 8 << 20
    return v.raw


def audit(seed, data, text):
    import copies
    import longnames
    import orphans
    import payloads
    import regions
    from reports import fields

    n = len(orphans.word_tables(data)[0]) - 2
    start = int.from_bytes(data[14:16], "little")
    width = int.from_bytes(data[22:24], "little")
    root = start + width * 2
    geometry = [("reserved", 0, start), ("fat0", start, width), ("fat1", start+width, width),
                ("root", root, 3), ("data", root+3, 2*n), ("slack", root+3+2*n, 1)]
    regions.boundaries(regions.intervals(text), geometry)
    if copies.audit(data, text) != 1:
        raise AssertionError("mixed disagreement count")
    slots = longnames.audit(data, text)
    expected = f"0123456789ab🌙-trip-{seed}.raw"
    if [name for _, _, name in slots.values() if name] != [expected]:
        raise AssertionError("mixed long name")
    totals, reasons = orphans.partition(data, text)
    if totals != [14, 5, n-21, 1, 1, 0, 3] or reasons != {"cycle": 1, "claimed": 1}:
        raise AssertionError(f"mixed partition {totals} {reasons}")
    plans = payloads.audit(data, text)
    if len(plans) != 7 or plans[root*512 + 2*32] != 1024:
        raise AssertionError("mixed prefixes")
    if fields(text, "work") != [["8", str(6 * 512 + 4 * (n+2))]]:
        raise AssertionError("mixed metadata work")
    return sum(plans.values())


def exercise(replay):
    from orphans import partition
    from reports import fields
    from payloads import audit as plans

    amount = 0
    for seed in range(FIRST, FIRST + COUNT):
        data = make(seed)
        text = replay.inventory(f"mixed-{seed}", data, shift=seed == FIRST)
        amount += audit(seed, data, text)
    data = make(FIRST + COUNT, True)
    text = replay.inventory("limit-mixed", data, measure=True)
    audit(FIRST + COUNT, data, text)
    print("limit_mixed work", fields(text, "work"))
    data = longest()
    text = replay.inventory("limit-chain", data, measure=True)
    totals, terminals = partition(data, text)
    if (totals != [1, 16317, 0, 0, 0, 0, 0] or terminals != {"end": 1}
            or list(plans(data, text).values()) != [512]
            or fields(text, "work") != [["3", "33664"]]):
        raise AssertionError("limit accounting")
    print("limit_chain work", fields(text, "work"))
    print(f"mixed={COUNT} reconstructed_bytes={amount} seeds={FIRST}..{FIRST+COUNT-1} limits=2")
