"""Independent pixels, legal QOI chunks and descriptor errors for the C witness."""
import io
from itertools import chain, product
import random
import struct
from zipfile import ZipFile

from PIL import Image

from inputs import pinned

OFFICIAL = ("dice", "edgecase", "kodim10", "kodim23", "qoi_logo", "testcard",
            "testcard_rgba", "wikipedia_008")
RUNS = (1, 2, 61, 62, 63, 64, 123, 124, 125, 255)
SEED = 0x51C0DEC
END = bytes(7) + b"\x01"


def header(shape):
    return struct.pack(">4sIIBB", b"qoif", *shape)


def pictures(directory):
    with ZipFile(io.BytesIO(pinned(directory, "qoi_test_images.zip"))) as archive:
        names = [name for name in archive.namelist() if not name.endswith("/")]
        expected = [f"qoi_test_images/{name}.{ext}" for name in OFFICIAL for ext in ("png", "qoi")]
        if sorted(names) != sorted(expected):
            raise ValueError("expected the eight official PNG/QOI pairs")
        for name in OFFICIAL:
            base = "qoi_test_images/" + name
            stream = archive.read(base + ".qoi")
            shape = struct.unpack(">IIBB", stream[4:14])
            with Image.open(io.BytesIO(archive.read(base + ".png"))) as png:
                if png.size != shape[:2] or shape[2] not in (3, 4):
                    raise ValueError(f"{name} has unexpected dimensions or channels")
                raw = png.convert("RGBA" if shape[2] == 4 else "RGB").tobytes()
            yield name, shape, raw, stream


def field_pixels():
    # Compute the all-tags pixels directly from the ranges in qoi.h.
    # The 64 empty slots include slot 53, the hash of the initial opaque
    # previous pixel. Each INDEX therefore yields transparent black.
    raw = bytearray(64 * 4)
    rgb = (0, 0, 0)
    diff = product(range(-2, 2), repeat=3)
    luma = ((g + rg, g, g + bg)
            for g, rg, bg in product(range(-32, 32), range(-8, 8), range(-8, 8)))
    for change in chain(diff, luma):
        rgb = tuple((value + delta) % 256 for value, delta in zip(rgb, change))
        raw.extend((*rgb, 0))
    raw.extend(bytes((*rgb, 0)) * sum(range(1, 63)))
    raw.extend(bytes.fromhex("10203000 10203040"))
    return bytes(raw)


def generated():
    for n in RUNS:
        yield f"run-{n}", (n, 1, 3, 0), bytes(n * 3), None

    # One run crosses rows and must flush before the last pixel changes.
    yield "rows", (9, 7, 4, 1), b"\0\0\0\xff" * 61 + b"\x01\x02\x03\xff" * 2, None
    # A and B map to the same slot. C preserves that slot between visits.
    a, b, c = (bytes.fromhex(color) for color in ("0a141e", "4a141e", "0b141e"))
    yield "collision", (6, 1, 3, 1), a + c + a + b + c + a, None
    # RGB (r, 1, 2) has slot (3*r + 8) % 64. The first row fills the
    # table with distinct colors. The next visits slots 0 to 63 in order.
    row = [bytes((r, 1, 2)) for r in range(64)]
    ordered = sorted(row, key=lambda pixel: (3 * pixel[0] + 8) % 64)
    yield "slots", (64, 2, 3, 0), b"".join(row + ordered), None
    yield "alpha", (5, 1, 4, 0), bytes.fromhex("00000000 11223344 112233ff 11223344 00000000"), None
    yield "wrap", (4, 1, 3, 0), bytes.fromhex("ffffff 000000 fefefe ffffff"), None
    yield "luma", (3, 1, 3, 1), bytes.fromhex("d8e0e7 fefffe d8e0e7"), None
    rng = random.Random(SEED)
    for channels in (3, 4):
        shape = (128, 128, channels, channels - 3)
        yield f"noise-{channels}", shape, rng.randbytes(128 * 128 * channels), None

    # Drive every INDEX, DIFF, LUMA and RUN field directly, independently of
    # which representation the encoder chooses.
    chunks = bytes(range(128)) + b"".join(struct.pack(">H", n) for n in range(0x8000, 0xc000))
    chunks += bytes(range(0xc0, 0xfe)) + bytes.fromhex("fe 102030 ff 10203040")
    shape = (128 + 16384 + sum(range(1, 63)) + 2, 1, 4, 1)
    yield "all-tags", shape, field_pixels(), header(shape) + chunks + END


def damaged():
    valid = header((1, 1, 3, 0)) + b"\xc0" + END
    yield "short", valid[:21]
    yield "magic", b"!" + valid[1:]
    for name, shape in (
        ("width", (0, 1, 3, 0)), ("height", (1, 0, 3, 0)),
        ("channels", (1, 1, 2, 0)), ("colorspace", (1, 1, 3, 2)),
        ("bound", (3, 400000000 // 3, 3, 0)),
    ):
        yield name, header(shape) + valid[14:]
