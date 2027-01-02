"""Synthetic raw volumes. No image imports or filesystem tooling."""
import random
import struct

SEED_FIRST = 630100
SEED_COUNT = 112


def golden():
    # Direct sector transcription independent of the builder below.
    # 4103 sectors, FAT at 1, root at 17, data at 18. Cluster 4 is sector 20.
    raw = bytearray(4103 * 512)
    raw[11:24] = bytes.fromhex("00 02 01 01 00 01 10 00 07 10 f8 10 00")
    raw[510:512] = b"\x55\xaa"
    raw[512:532] = bytes.fromhex("f8ff ffff 0300 0900 ffff 0900 0000 f8ff 0000 ffff")
    root = 17 * 512
    raw[root:root+12] = b"FIRST   JPG\x20"
    raw[root+26:root+32] = bytes.fromhex("0200 00050000")
    raw[root+32:root+44] = b"DCIM       \x10"
    raw[root+58] = 4
    raw[root+64:root+76] = b"SECOND  JPG\x20"
    raw[root+90:root+96] = bytes.fromhex("0500 58020000")
    raw[root+96:root+108] = b"EMPTY      \x20"
    raw[root+160:root+172] = b"IGNORED JPG\x20"
    at = 20 * 512
    raw[at:at+12] = b".          \x10"
    raw[at+32:at+44] = b"..         \x10"
    raw[at+64:at+76] = b"\xe5ELETED JPG\x20"
    raw[at+96:at+108] = b"LONGNAMEJPG\x0f"
    raw[at+128:at+140] = b"VOLUME     \x08"
    raw[at+160:at+172] = b"SHOT    RAW\x20"
    raw[at+186:at+192] = bytes.fromhex("0700 01000000")
    return raw


GOLD = (
    "1\tF\t/FIRST.JPG\t1280\t2+2,9+1\tok+shared=4\n"
    "2\tD\t/DCIM\t0\t4+1\tok\n"
    "3\tF\t/DCIM/SHOT.RAW\t1\t7+1\tok\n"
    "4\tF\t/SECOND.JPG\t600\t5+1,9+1\tok+shared=1\n"
    "5\tF\t/EMPTY\t0\t-\tok\n"
)


class Volume:
    def __init__(self, clusters=4096, stride=1, copies=1, reserved=1, slots=32, wide=False):
        self.stride = stride
        self.width = (clusters + 257) // 256
        self.tables = [(reserved + i * self.width) * 512 for i in range(copies)]
        self.root = (reserved + copies * self.width) * 512
        self.base = self.root + ((slots + 15) // 16) * 512
        total = self.base // 512 + clusters * stride
        self.raw = bytearray(total * 512)
        struct.pack_into("<HBHBHHBH", self.raw, 11, 512, stride, reserved, copies,
                         slots, 0 if wide else total, 248, self.width)
        if wide:
            struct.pack_into("<I", self.raw, 32, total)
        self.raw[510:512] = bytes.fromhex("55aa")
        self.link(0, 0xfff8)
        self.link(1, 0xffff)

    def link(self, c, value=0xffff):
        for at in self.tables:
            struct.pack_into("<H", self.raw, at + 2*c, value)

    def chain(self, *clusters, end=0xffff):
        for c, following in zip(clusters, (*clusters[1:], end)):
            self.link(c, following)

    def offset(self, parent):
        return self.base + (parent - 2) * self.stride * 512 if parent else self.root

    def put(self, slot, name, first, size=0, attr=32, parent=0):
        base, _, ext = name.partition(".")
        assert 1 <= len(base) <= 8 and len(ext) <= 3
        encoded = f"{base:8}{ext:3}".encode("ascii")
        at = self.offset(parent) + slot * 32
        struct.pack_into("<11sB14xHI", self.raw, at, encoded, attr, first, size)

    def deleted(self, parent, slots):
        start = self.offset(parent)
        for i in range(slots):
            self.raw[start + i * 32] = 229


def varied(seed):
    r = random.Random(seed)
    clusters = r.randint(4085, 4700)
    stride = r.choice([1, 2])
    v = Volume(clusters, stride, r.choice([1, 2]), r.randint(1, 4),
               r.randint(18, 50), r.choice([False, True]))
    pool = r.sample(range(32, clusters + 2), 100)
    v.put(0, "PHOTOS", 2, attr=16)
    v.chain(2, 5)
    v.deleted(2, 16*stride)
    v.put(0, "SUB", 3, attr=16, parent=5)
    v.link(3)
    unit = stride * 512
    used = []
    for i in range(15):
        parent = (0, 5, 3)[i % 3]
        chain = [pool.pop() for _ in range(r.randint(1, 5))]
        terminal = r.choice([0xffff, 0xfff8, 0, 1, 0xfff7, 0xfff1, clusters + 2,
                             r.choice(chain), r.choice(used or chain)])
        v.chain(*chain, end=terminal)
        used.extend(chain)
        size = r.choice([0, r.getrandbits(32), len(chain) * unit,
                         len(chain) * unit - 1, len(chain) * unit + 1])
        v.put(i//3 + (parent != 3), f"P{seed}{i:X}.JPG", chain[0], size, parent=parent)
        if len(v.tables) == 2 and r.randrange(10) == 0:
            v.raw[v.tables[1] + chain[0] * 2] ^= 1
    return v.raw


def controls():
    # Yield (name, bytes or missing, hand expectation or fatal error code).
    raw = golden()
    raw[17*512 + 64] = 0
    yield "before-second", raw, (
        "1\tF\t/FIRST.JPG\t1280\t2+2,9+1\tok\n"
        "2\tD\t/DCIM\t0\t4+1\tok\n"
        "3\tF\t/DCIM/SHOT.RAW\t1\t7+1\tok\n"
    )
    yield "golden", golden(), GOLD
    v = Volume()
    for i, (first, size) in enumerate([(2, 513), (3, 513), (4, 1), (8, 1), (9, 1)]):
        v.put(i, f"F{i}", first, size)
    v.chain(2, 4)
    v.link(3, 4)
    v.link(8, 9)
    v.link(9, 8)
    yield "owner-groups", v.raw, (
        "1\tF\t/F0\t513\t2+1,4+1\tok+shared=2,3\n"
        "2\tF\t/F1\t513\t3+2\tok+shared=1,3\n"
        "3\tF\t/F2\t1\t4+1\tok+shared=1,2\n"
        "4\tF\t/F3\t1\t8+2\tloop+shared=5\n"
        "5\tF\t/F4\t1\t9+1,8+1\tloop+shared=4\n"
    )
    v = Volume(copies=2, stride=2, wide=True, reserved=3, slots=17)
    v.deleted(0, 16)
    v.put(16, "ALBUM", 2, attr=16)
    v.put(17, "PADDING", 0)
    v.chain(2, 10)
    v.deleted(2, 32)
    v.put(0, "BACK", 2, attr=16, parent=10)
    v.put(1, "PHOTO", 4097, 1024, parent=10)
    v.link(4097, 0xfff8)
    v.put(2, "ALIAS", 10, 1, parent=10)
    v.put(3, "MIRROR", 6, 1, parent=10)
    v.link(6)
    v.raw[v.tables[1]+12] = 3
    yield "directory-cycle", v.raw, (
        "1\tD\t/ALBUM\t0\t2+1,10+1\tok+shared=2,4\n"
        "2\tD\t/ALBUM/BACK\t0\t2+1,10+1\tok+shared=1,4\n"
        "3\tF\t/ALBUM/PHOTO\t1024\t4097+1\tok\n"
        "4\tF\t/ALBUM/ALIAS\t1\t10+1\tok+shared=1,2\n"
        "5\tF\t/ALBUM/MIRROR\t1\t6+1\tmirror\n"
    )
    v = Volume()
    for i, end in enumerate([0, 1, 0xfff6, 0xfff7, 4100, 0xfff8, 0xffff]):
        v.link(i+2, end)
        v.put(i, f"Z{i}", i+2, 0 if i == 6 else 0xffffffff)
    v.put(7, "NO", 0, 1)
    v.put(8, "OUT", 4098, 1)
    v.put(9, "BADDIR", 10, 1, attr=16)
    v.link(10)
    yield "damage", v.raw, (
        "1\tF\t/Z0\t4294967295\t2+1\tfree\n"
        "2\tF\t/Z1\t4294967295\t3+1\treserved\n"
        "3\tF\t/Z2\t4294967295\t4+1\treserved\n"
        "4\tF\t/Z3\t4294967295\t5+1\tbad\n"
        "5\tF\t/Z4\t4294967295\t6+1\tinvalid\n"
        "6\tF\t/Z5\t4294967295\t7+1\tshort\n"
        "7\tF\t/Z6\t0\t8+1\tlong\n"
        "8\tF\t/NO\t1\t-\tinvalid\n"
        "9\tF\t/OUT\t1\t-\tinvalid\n"
        "10\tD\t/BADDIR\t1\t10+1\tdir-size\n"
    )
    yield "missing", None, "io"
    yield "boot-short", b"\0"*511, "truncated"
    yield "last-short", golden()[:-1], "truncated"
    yield "oversize", bytes((8 << 20)+1), "oversize"
    for name, at, change in [
        ("boot", 510, 0), ("sector", 12, 4), ("stride", 13, 0), ("copies", 16, 3),
        ("roots", 17, 0), ("fat12", 19, 6), ("tiny-fat", 22, 15),
        ("totals", 32, 10), ("layout", 14, 254), ("fat32", 22, 0),
    ]:
        raw = golden()
        raw[at] = change
        yield name, raw, "unsupported"
    raw = golden()
    raw[17*512] = ord("/")
    yield "bad-name", raw, "name"
    for depth in (16, 17):
        v = Volume()
        for i in range(depth):
            v.put(0, "D", 2+i, attr=16, parent=1+i if i else 0)
            v.link(2+i)
        yield f"depth-{depth}", v.raw, "depth-limit" if depth == 17 else None
    for n in (128, 129):
        v = Volume(slots=n)
        for i in range(n):
            v.put(i, f"E{i}", 0)
        yield f"entries-{n}", v.raw, "entry-limit" if n == 129 else None
    for n in (4096, 4097):
        v = Volume(slots=n)
        v.deleted(0, n)
        yield f"slots-{n}", v.raw, "slot-limit" if n == 4097 else ""
    for n in (8192, 8193):
        v = Volume(clusters=n)
        v.chain(*range(2, n+2))
        v.put(0, "FULL", 2, n*512)
        yield f"claims-{n}", v.raw, "claim-limit" if n == 8193 else (
            "1\tF\t/FULL\t4194304\t2+8192\tok\n"
        )
