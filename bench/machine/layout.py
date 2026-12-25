"""Move only the called argmax in one reviewed native test image."""

from hashlib import sha256
import struct

ELF_HASH = "90bb649620d002ec21f51fff9eeac062222517b6f0bb3bb716d2b6afcd5b21b9"
START, END, LOOP = 0x408C, 0x43B3, 0x41C5
CALL = 0x3FF8  # next-IP of the sole direct caller
# External jumps, keyed by next-IP. The internal RIP-relative LEA and the
# direct branches inside the function keep their displacements.
TRAP = 0x11DA
EXTERNAL = {
    0x40B2: 0x184B,
    0x40D1: TRAP, 0x416B: TRAP, 0x41A7: TRAP, 0x425A: TRAP,
    0x42DC: TRAP, 0x4324: TRAP, 0x439A: TRAP,
}
BASE = 0x400 + START % 64
VARIANTS = {
    BASE: "11b61f32744093f904b3d933fcb4ad0557cc819d7f5b44ccbc4bec7cebf64119",
    BASE + (-LOOP % 64): "e7426a6d3ee1a07a963eca09ca4103f18463582f9c7a53778d46b42b10be614d",
}


def destination(image, after):
    return after + struct.unpack_from("<i", image, after - 4)[0]


def relative_edges(image):
    # Conservative byte scan of this reviewed RX segment. The caller must
    # account separately for short, indirect, fallthrough and return edges.
    for pc in range(0x6000 - 4):
        if image[pc] in (0xE8, 0xE9):
            yield pc, destination(image, pc + 5)
        elif image[pc] == 0x0F and 0x80 <= image[pc + 1] <= 0x8F and pc + 6 <= 0x6000:
            yield pc, destination(image, pc + 6)


def verify(image, start):
    if image[CALL - 5] != 0xE8 or destination(image, CALL) != start:
        raise ValueError("caller changed")
    end = start + END - START
    incoming = [(pc, dst) for pc, dst in relative_edges(image)
                if start <= dst < end and not start <= pc < end]
    if incoming != [(CALL - 5, start)]:
        raise ValueError("unexpected entry")
    for pc, target in EXTERNAL.items():
        after = pc + start - START
        if image[after - 5] != 0xE9 or destination(image, after) != target:
            raise ValueError("lost external target")


def place(image, start):
    end = start + END - START
    if not (232 <= start < end <= 4096) or any(image[start:end]):
        raise ValueError("placement overlaps header, entry or occupied bytes")
    out = bytearray(image)
    out[start:end] = image[START:END]
    struct.pack_into("<i", out, CALL - 4, start - CALL)
    for pc, target in EXTERNAL.items():
        after = pc + start - START
        struct.pack_into("<i", out, after - 4, target - after)
    verify(out, start)
    return bytes(out)


def layouts(image):
    if sha256(image).hexdigest() != ELF_HASH:
        raise ValueError("re-audit this native image before moving instructions")
    verify(image, START)
    for start, expected in VARIANTS.items():
        data = place(image, start)
        if sha256(data).hexdigest() != expected:
            raise ValueError("unreviewed placement")
        wrong = bytearray(data)
        wrong[0x425A + start - START - 4] ^= 1
        try:
            verify(wrong, start)
        except ValueError as error:
            if str(error) != "lost external target":
                raise
        else:
            raise AssertionError("stale bounds-trap displacement accepted")
        yield start, data
