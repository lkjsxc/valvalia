"""Independent numeric fixtures and byte oracles for PNG Stream."""
import argparse
from contextlib import contextmanager
import binascii
import hashlib
import io
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import zlib

from PIL import Image

HERE = Path(__file__).resolve().parent
BUILD = Path("target/pngstream")
SIGNATURE = b"\x89PNG\r\n\x1a\n"
GRANTS = ["args", "input", "out", "errors", "status"]


def chunk(tag, payload=b""):
    return (struct.pack(">I", len(payload)) + tag + payload
            + struct.pack(">I", binascii.crc32(tag + payload)))


def header(w, h, color):
    return chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, color, 0, 0, 0))


def stored(rows):
    data = bytearray(b"\x78\x01")
    for pos in range(0, len(rows), 65535):
        block = rows[pos:pos + 65535]
        last = pos + len(block) == len(rows)
        data += struct.pack("<BHH", last, len(block), 65535 - len(block))
        data += block
    return bytes(data) + struct.pack(">I", zlib.adler32(rows))


def unpack(png):
    assert png.startswith(SIGNATURE)
    pos = len(SIGNATURE)
    while pos < len(png):
        n, tag = struct.unpack_from(">I4s", png, pos)
        end = pos + 12 + n
        data = png[pos + 8:end - 4]
        assert png[pos:end] == chunk(tag, data)
        yield pos, tag, data
        pos = end
    assert pos == len(png)


def pillow(png, mode):
    with Image.open(io.BytesIO(png)) as image:
        if image.mode == "P":
            image = image.convert("RGBA")
        assert image.mode == mode
        return image.tobytes()


def inflate_exact(body):
    reader = zlib.decompressobj()
    data = reader.decompress(body) + reader.flush()
    assert reader.eof and reader.unused_data == reader.unconsumed_tail == b""
    assert body[-4:] == struct.pack(">I", zlib.adler32(data))
    return data


def verify(png, w, h, mode, samples, filtered, split=262144):
    stream = stored(filtered)
    pieces = [stream[i:i + split] for i in range(0, len(stream), split)]
    want = (SIGNATURE + header(w, h, 2 if mode == "RGB" else 6)
            + b"".join(chunk(b"IDAT", p) for p in pieces) + chunk(b"IEND"))
    assert png == want, (len(png), len(want))
    chunks = list(unpack(png))
    assert [t for _, t, _ in chunks] == [b"IHDR"] + [b"IDAT"] * len(pieces) + [b"IEND"]
    body = b"".join(p for _, _, p in chunks[1:-1])
    assert inflate_exact(body) == filtered
    assert pillow(png, mode) == samples


def compile_ir(compiler, root, entry, grants):
    # Reuse the same emission across engines only for identical inputs.
    key = hashlib.sha256(Path(compiler).read_bytes())
    key.update(repr(grants).encode() + b"\0")
    key.update(os.fsencode((root / entry).resolve()) + b"\0")
    for path in sorted(root.glob("*.vva")):
        key.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    BUILD.mkdir(parents=True, exist_ok=True)
    dest = BUILD / (key.hexdigest() + ".vvair")
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
            ir = Path(tmp) / "main.vvair"
            subprocess.run([compiler, "ir", root / entry, "-o", ir],
                           check=True, timeout=55)
            ir.replace(dest)
    return dest


class Runner:
    def __init__(self, engine, root=HERE, entry='main.vva'):
        self.compiler = os.environ["VALVALIA_COMPILER"]
        self.root, self.entry = root, entry
        self.cache = {}
        self.parallel = entry == 'main.vva'
        self.engine = engine
        self.built = {}

    def __call__(self, data, *args, threads=1, error=None):
        grants = GRANTS + ([f"threads={threads}"] if self.parallel else [])
        if threads not in self.cache:
            self.cache[threads] = compile_ir(self.compiler, self.root, self.entry, grants)
        ir = self.cache[threads]
        cmd = [self.compiler, "run", ir, "--engine", self.engine]
        for grant in grants:
            cmd.extend(["--grant", grant])
        if self.engine == "native":
            # Emit once per IR and grant set in this run. Every case still
            # receives fresh streams, arguments, exit status and heap.
            if threads not in self.built:
                dest = ir.with_suffix(f".{threads}.elf")
                subprocess.run([self.compiler, "build", ir, "--no-store",
                                "-o", dest, *cmd[5:]], check=True, timeout=100)
                self.built[threads] = dest
            cmd = [self.built[threads]]
        else:
            cmd.append("--")
        cmd.extend(map(str, args))
        p = subprocess.run(cmd, input=data, capture_output=True, timeout=300)
        if error is None:
            assert (p.returncode, p.stderr) == (0, b""), (args, p.returncode, p.stderr[:600])
        else:
            assert (p.returncode, p.stdout, p.stderr) == (1, b"", (error + "\n").encode()), (
                args, error, p.returncode, len(p.stdout), p.stderr[:600])
        return p.stdout


SAMPLE = {"encode RGBA 1x1", "encode RGB 7x3", "short input"}


def encodes(run, selected=None):
    for w, h, mode in [(1, 1, "RGB"), (1, 1, "RGBA"), (7, 3, "RGB"), (128, 128, "RGBA")]:
        if selected is not None and f"encode {mode} {w}x{h}" not in selected:
            continue
        row = w * len(mode)
        data = bytes((i * 71 + i // 17 + 43) % 256 for i in range(row * h))
        filtered = b"".join(b"\0" + data[j:j + row] for j in range(0, len(data), row))
        png = run(data, "encode", mode.lower(), w, h)
        verify(png, w, h, mode, data, filtered)
        yield f"encode {mode} {w}x{h}"
    run(b"\0\1", "encode", "rgb", 1, 1, error="raw.size 2")
    yield "short input"


def residuals(row, prev, stride, kind):
    result = bytearray([kind])
    for i, value in enumerate(row):
        a = row[i - stride] if i >= stride else 0
        b = prev[i] if prev else 0
        c = prev[i - stride] if prev and i >= stride else 0
        paeth = min([a, b, c], key=lambda x: abs(a + b - c - x))
        predicted = (0, a, b, (a + b) // 2, paeth)[kind]
        result.append((value - predicted) & 255)
    return bytes(result)


def force(data, row, stride, kinds):
    lines = [data[i:i + row] for i in range(0, len(data), row)]
    assert len(lines) == len(kinds)
    return b"".join(residuals(line, lines[i - 1] if i else b"", stride, kinds[i])
                    for i, line in enumerate(lines))


def fixture(w, h, color, parts, before=b"", after=b""):
    return (SIGNATURE + header(w, h, color) + before
            + b"".join(chunk(b"IDAT", part) for part in parts) + after + chunk(b"IEND"))


def listing(png, w, h, color, kinds):
    row = w * {2: 3, 3: 1, 6: 4}[color]
    compressed = 0
    lines = [f"image {w} {h} {color}"]
    for pos, tag, data in unpack(png):
        lines.append(f"chunk {pos} {tag.decode()} {len(data)}")
        if tag == b"IDAT":
            compressed += len(data)
    lines.append(f"sizes {compressed} {h * (1 + row)} {h * row}")
    for i, kind in enumerate(kinds):
        lines.append(f"row {i} {i * (1 + row)} {i * row} {kind}")
    lines.append("filters " + " ".join(str(kinds.count(k)) for k in range(5)))
    return ("\n".join(lines) + "\n").encode()


def sub_oracle(run):
    raw = bytes([10, 20, 30, 11, 22, 33])
    filtered = bytes([1, 10, 20, 30, 1, 2, 3])
    png = fixture(2, 1, 2, [zlib.compress(filtered)])
    assert pillow(png, "RGB") == raw
    actual = run(png, "decode")
    assert actual == raw, (list(actual), list(raw))


def decodes(run):
    sub_oracle(run)
    yield "Sub [10, 20, 30, 11, 22, 33]"
    for mode, color, kinds, level in [("RGB", 2, [0, 1, 2, 3, 4], 0),
                                      ("RGBA", 6, [4, 3, 2, 1, 0], 9)]:
        w, h = 5, len(kinds)
        row = w * len(mode)
        data = bytes((i * 63 + 211 + i // 3) % 256 for i in range(row * h))
        filtered = force(data, row, len(mode), kinds)
        stream = zlib.compress(filtered, level)
        png = fixture(w, h, color, [stream[:3], stream[3:]], chunk(b"tEXt", b"Key\0abc"))
        assert pillow(png, mode) == data
        assert run(png, "decode") == data
        assert run(png, "decode", 1) == data
        assert run(png, "inspect", 3) == listing(png, w, h, color, kinds)
        yield f"{mode} five filters, split fields, inspect"
    # A nonuniform alphabet long enough for zlib to choose a dynamic tree.
    data = bytes(i % 11 for i in range(32 * 3 * 8))
    stream = zlib.compress(force(data, 96, 3, [0] * 8))
    assert (stream[2] >> 1) & 3 == 2
    png = fixture(32, 8, 2, [stream])
    assert run(png, "decode") == pillow(png, "RGB") == data
    yield "dynamic tree"
    raw = bytes([0, 12, 27, 33])
    good = zlib.compress(raw)
    for stream, error in [
        (good[:1] + bytes([good[1] ^ 1]) + good[2:], "zlib.check 1"),
        (b"\x78\x20" + good[2:], "zlib.dictionary 1"),
        (good[:-4] + b"\x00" + good[-4:], f"deflate.trailing {len(good) - 4}"),
        (good[:-1] + bytes([good[-1] ^ 1]), f"zlib.adler {len(good) - 4}"),
        (zlib.compress(raw[:-1]), "rows.short 3"),
        (zlib.compress(b"\x05" + raw[1:]), "row.filter 0"),
    ]:
        run(fixture(1, 1, 2, [stream]), "decode", error=error)
        yield error


def controls(run):
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        root = Path(tmp)
        for path in HERE.glob("*.vva"):
            (root / path.name).write_bytes(path.read_bytes())
        source = root / "scanlines.vva"
        original = source.read_text()
        line = "let stride = layout.stride;"
        assert original.count(line) == 1
        source.write_text(original.replace(line,
            "let stride = if filter == 1 && layout.stride == 3 { 1 } else { layout.stride };"))
        mutant = Runner(run.engine, root)
        try:
            sub_oracle(mutant)
        except AssertionError as exc:
            assert exc.args == (([10, 30, 60, 61, 63, 66], [10, 20, 30, 11, 22, 33]),), exc
            yield f"wrong stride rejected by Sub oracle {exc}"
        else:
            raise AssertionError("oracle missed the wrong stride")
        source.write_text(original)
        source = root / "encode.vva"
        line = "out.place(length);"
        original = source.read_text()
        assert original.count(line) == 1
        source.write_text(original.replace(line, line + "\n    if payload.is_empty() { return; }"))
        p = subprocess.run([run.compiler, "check", root / "main.vva"],
                           capture_output=True, text=True, timeout=55)
        assert p.returncode != 0 and "E_OBLIGATION cannot drop hole" in p.stderr, p.stderr
        yield "skipped length"


def indexed_fixture():
    # Two alpha bytes leave entry 2 at its implicit opaque default.
    rgb = bytes([41, 81, 121, 33, 1, 255, 192, 193, 194])
    palette = chunk(b"PLTE", rgb) + chunk(b"tRNS", bytes([0, 103]))
    indices = bytes([0, 1, 2, 2, 0, 1, 2, 1, 0])
    kinds = [1, 4, 2]
    stream = zlib.compress(force(indices, 3, 1, kinds))
    parts = [stream[:1], b"", stream[1:-2], stream[-2:]]
    source = fixture(3, 3, 3, parts, palette)
    raw = b"".join(rgb[3*i:3*i+3] + bytes([[0, 103, 255][i]]) for i in indices)
    return source, raw, kinds


def palettes(run):
    png, raw, kinds = indexed_fixture()
    files = HERE / "fixtures"
    assert (files / "samples.rgba").read_bytes() == raw
    pinned = (files / "indices.png").read_bytes()
    assert run(pinned, "decode", 1) == pillow(pinned, "RGBA") == raw
    assert pillow(png, "RGBA") == raw
    assert run(png, "decode") == raw
    assert run(png, "decode", 1) == raw
    assert run(png, "inspect", 7) == listing(png, 3, 3, 3, kinds)
    yield "indexed alpha, hidden RGB, default opacity, IDAT splits and empty IDAT"
    colors = bytes(range(256)) * 3
    stream = zlib.compress(bytes([0, 255, 0]))
    for alpha in [b"", chunk(b"tRNS", bytes(range(256)))]:
        png = fixture(2, 1, 3, [stream], chunk(b"PLTE", colors) + alpha)
        raw = colors[-3:] + b"\xff" + colors[:3] + (b"\x00" if alpha else b"\xff")
        assert run(png, "decode", 17) == raw == pillow(png, "RGBA")
        yield f"256 entries, transparency bytes {256 if alpha else 0}"
    rgba = bytes([251, 47, 0, 0, 133, 5, 12, 255])
    png = fixture(2, 1, 6, [zlib.compress(b"\0" + rgba)], chunk(b"PLTE", b"abc"))
    assert run(png, "decode") == rgba == pillow(png, "RGBA")
    yield "truecolor suggested PLTE and hidden RGB"


def malformed():
    rgb = header(1, 1, 2)
    rows = b"\x00\x11\x22\x33"
    stream = stored(rows)
    body = chunk(b"IDAT", stream)
    end = chunk(b"IEND")
    first = SIGNATURE + rgb
    base = first + body
    # Each changed inner field is enclosed in a freshly checksummed chunk.
    yield b"", "signature.short 0"
    yield SIGNATURE[:6], "signature.short 4"
    yield b"?" + first[1:], "signature 0"
    yield SIGNATURE + b"\0", "chunk.length 8"
    yield SIGNATURE + rgb[:6], "chunk.type 12"
    yield SIGNATURE + rgb[:19], "chunk.payload 16"
    yield SIGNATURE + rgb[:-1], "chunk.crc.short 29"
    yield first + b"\xff" * 4, "chunk.length.range 33"
    yield first + struct.pack(">I", 0x7fffffff) + b"IDAT", "chunk.payload 41"
    yield first + chunk(b"abcD"), "chunk.reserved 39"
    yield first + chunk(b"1BCD"), "chunk.name 37"
    yield first + chunk(b"TEST"), "chunk.critical 33"
    yield first + chunk(b"gAMA", struct.pack(">I", 45455)), "chunk.ancillary 33"
    yield SIGNATURE + body + end, "ihdr.first 8"
    yield first + rgb + body + end, "ihdr.duplicate 33"
    yield SIGNATURE + chunk(b"IHDR", b"\0" * 12), "ihdr.size 8"
    yield first + end, "idat.missing 33"
    yield base, f"iend.missing {len(base)}"
    yield base + chunk(b"IEND", b"?"), f"iend.size {len(base)}"
    yield base + end + b"!", f"iend.trailing {len(base + end)}"
    text = chunk(b"tEXt", b"x\0y")
    yield base + text + body + end, f"idat.order {len(base + text)}"
    yield first + body[:-1] + bytes([body[-1] ^ 1]) + end, f"chunk.crc {len(base) - 4}"
    yield first + body[:4] + b"tEXt" + body[8:] + end, f"chunk.crc {len(base) - 4}"
    for i, v, error in [(8, 12, "depth"), (9, 1, "color"), (10, 1, "compression"),
                        (11, 1, "filter"), (12, 2, "interlace")]:
        payload = bytearray(rgb[8:-4])
        payload[i] = v
        yield SIGNATURE + chunk(b"IHDR", payload) + body + end, f"ihdr.{error} {16+i}"
    yield fixture(0, 1, 2, [stream]), "width 0"
    yield fixture(1, 129, 2, [stream]), "height 129"
    yield fixture(0xffffffff, 1, 2, [stream]), "width 4294967295"
    for bad, error in [
        (b"", "zlib.short 0"),
        (b"\x77" + stream[1:], "zlib.method 0"),
        (b"\x88" + stream[1:], "zlib.window 0"),
        (stream[:2] + b"\x07" + stream[-4:], "deflate.invalid 3"),
        # The stored reader stops on the first bad complement byte.
        (stream[:5] + bytes([stream[5] ^ 1]) + stream[6:], "deflate.invalid 6"),
        (stream[:6] + bytes([stream[6] ^ 1]) + stream[7:], "deflate.invalid 7"),
        (stream[:-5] + stream[-4:], f"deflate.short {len(stream) - 5}"),
        (zlib.compress(rows * 2), "rows.excess 4"),
        (zlib.compress(rows * 500), "rows.excess 4"),
    ]:
        yield fixture(1, 1, 2, [bad]), error
    plte = chunk(b"PLTE", b"abc")
    alpha = chunk(b"tRNS", b"\0")
    indexed = zlib.compress(b"\0\0")
    yield fixture(1, 1, 3, [indexed]), "plte.missing 33"
    for n in [0, 2, 769, 771]:
        yield fixture(1, 1, 3, [indexed], chunk(b"PLTE", bytes(n))), "plte.size 33"
    yield fixture(1, 1, 3, [indexed], plte * 2), "plte.duplicate 48"
    yield fixture(1, 1, 3, [indexed], alpha + plte), "trns.order 33"
    yield fixture(1, 1, 3, [indexed], plte + alpha * 2), "trns.duplicate 61"
    for n in [0, 2]:
        yield fixture(1, 1, 3, [indexed], plte + chunk(b"tRNS", bytes(n))), "trns.size 48"
    yield fixture(1, 1, 2, [stream], plte + alpha), "trns.size 48"
    yield fixture(1, 1, 2, [stream], after=plte), f"plte.order {len(base)}"
    yield fixture(1, 1, 3, [indexed], plte, alpha), f"trns.order {60 + len(indexed)}"
    yield fixture(2, 1, 3, [zlib.compress(b"\0\0\1")], plte), "palette.index 1"
    yield bytes(262144), "signature 0"
    yield bytes(262145), "input.limit 262144"


def failures(run):
    for data, error in malformed():
        run(data, "decode", error=error)
        yield error
    for args, error in [
        ([], "arguments 0"),
        (["encode", "rgb", 129, 1], "width 129"),
        (["encode", "rgba", 0, 1], "width 0"),
        (["encode", "rgb", 1, "x"], "argument.number 3"),
        (["encode", "gray", 1, 1], "argument.mode 1"),
        (["decode", 0], "argument.fragment 1"),
        (["decode", 262145], "argument.fragment 1"),
    ]:
        run(b"", *args, error=error)
        yield error
    bad = fixture(2, 1, 3, [zlib.compress(b"\0\0\1")], chunk(b"PLTE", b"abc"))
    run(bad, "inspect", 1, error="palette.index 1")
    yield "no partial inspection"


def stage_three(run):
    yield from palettes(run)
    yield from failures(run)


def choose(data, w, mode):
    stride = len(mode)
    step = w * stride
    prev = b""
    result = bytearray()
    kinds = []
    for pos in range(0, len(data), step):
        row = data[pos:pos + step]
        alternatives = [residuals(row, prev, stride, k) for k in range(5)]
        # This identity avoids any language-dependent signed-byte conversion.
        best = min(alternatives, key=lambda line: sum(min(b, 256 - b) for b in line[1:]))
        kinds.append(best[0])
        result.extend(best)
        prev = row
    return bytes(result), kinds


def repack_cases():
    # Two repeated rows straddle the worker boundary. Up ties with Paeth,
    # and both beat None, Sub and Average. Dropping the previous row is visible.
    pair = bytes([11, 127, 128, 241, 39, 173]) * 2
    yield "RGB", 2, 2, pair, 1, [0, 2]
    yield "RGBA", 1, 2, bytes([128, 1, 9, 0]) * 2, 5, [0, 2]
    yield "RGB", 1, 1, bytes(3), 32768, [0]
    yield "RGBA", 2, 3, bytes(24), 7, [0, 0, 0]
    # Numeric buffers chosen for a unique set of five winners in each mode.
    triples = bytes([219, 217, 151, 174, 57, 242, 149, 155, 163, 68, 115, 23,
                     192, 180, 112, 239, 65, 54, 41, 158, 30, 206, 89, 170,
                     3, 16, 136, 215, 46, 191])
    yield "RGB", 2, 5, triples, 23, [0, 4, 2, 3, 1]
    quads = bytes([15, 46, 87, 62, 190, 77, 167, 214, 189, 196, 144, 128,
                   119, 215, 98, 141, 182, 188, 116, 41, 28, 17, 255, 62,
                   105, 158, 59, 210, 117, 71, 93, 254, 146, 255, 60, 59,
                   15, 53, 37, 213, 226, 104, 101, 141, 175, 147, 126, 65,
                   130, 194, 37, 237, 113, 55, 5, 222, 57, 157, 186, 101])
    yield "RGBA", 3, 5, quads, 19, [1, 4, 2, 3, 0]


def verify_repack(run, png, w, h, mode, data, split, want):
    assert pillow(png, mode) == data
    filtered, kinds = choose(data, w, mode)
    assert kinds == want, (kinds, want)
    args = ["repack", split] if split != 32768 else ["repack"]
    outputs = []
    for threads in (1, 2):
        packed = run(png, *args, threads=threads)
        verify(packed, w, h, mode, data, filtered, split)
        assert run(packed, *args, threads=threads) == packed
        assert run(packed, "decode", threads=threads) == data
        outputs.append(packed)
    assert outputs[0] == outputs[1]
    assert run(outputs[0], "inspect") == listing(outputs[0], w, h, 2 if mode == "RGB" else 6, kinds)


def repacks(run):
    for mode, w, h, data, split, want in repack_cases():
        color = 2 if mode == "RGB" else 6
        rows = force(data, w * len(mode), len(mode), [4] * h)
        before = chunk(b"tEXt", b"source\0numeric")
        stream = zlib.compress(rows)
        png = fixture(w, h, color, [stream[:1], stream[1:]], before)
        verify_repack(run, png, w, h, mode, data, split, want)
        yield f"repack {mode} {w}x{h} split {split} filters {want} widths 1,2"
    png, raw, _ = indexed_fixture()
    _, kinds = choose(raw, 3, "RGBA")
    verify_repack(run, png, 3, 3, "RGBA", raw, 13, kinds)
    yield "indexed to RGBA, hidden color, widths 1,2"
    for n in [0, 262145]:
        run(png, "repack", n, error=f"idat.split {n}")
        yield f"split range {n}"
    # This input is tiny on disk, but one-byte IDATs would exceed the limit.
    rows = bytes(88 * (57 * 4 + 1))
    png = fixture(57, 88, 6, [zlib.compress(rows)])
    run(png, "repack", 1, error="output.limit 262164")
    yield "repacked size limit"
    run(png[:-1], "repack", 2, error=f"chunk.crc.short {len(png) - 4}")
    yield "invalid input produces no repacked output"


def source(w, h, color, depth, rows, before=b"", interlace=0, cuts=False):
    ihdr = struct.pack(">IIBBBBB", w, h, depth, color, 0, 0, interlace)
    stream = zlib.compress(rows)
    size = (1 if len(stream) < 64 else 17) if cuts else len(stream)
    parts = [chunk(b"IDAT", stream[i:i+size]) for i in range(0, len(stream), size)]
    return SIGNATURE + chunk(b"IHDR", ihdr) + before + b"".join(parts) + chunk(b"IEND")


def pack_row(values, depth):
    bits = "".join(f"{v:0{depth}b}" for v in values)
    # Poison padding to check both masking and filter history.
    bits += "1" * (-len(bits) % 8)
    return int(bits, 2).to_bytes(len(bits) // 8, "big")


def bit_order(run, byte, levels):
    png = source(4, 1, 0, 2, bytes([0, byte]))
    raw = bytes(c for v in levels for c in [85 * v] * 3)
    assert Image.open(io.BytesIO(png)).convert("RGB").tobytes() == raw
    actual = run(png, "decode")
    assert actual == raw, (actual, raw)


def narrow(run):
    bit_order(run, 0x1b, range(4))
    bit_order(run, 0x55, [1] * 4)
    yield "high bits first, nonuniform and uniform rows"
    for depth in (1, 2, 4):
        n = 1 << depth
        palette = bytes(range(3 * n))
        for w in range(8 // depth - 1, 8 // depth + 2):
            values = [[(x + 3*y) % n for x in range(w)] for y in range(5)]
            for color in (0, 3):
                raw = b"".join(palette[v*3:v*3+3] + b"\xff" if color else
                               bytes([v * 255 // (n - 1)]) * 3 for row in values for v in row)
                packed = b"".join(pack_row(row, depth) for row in values)
                filtered = force(packed, len(packed)//5, 1, range(5))
                png = source(w, 5, color, depth, filtered, chunk(b"PLTE", palette) if color else b"")
                mode = "RGBA" if color else "RGB"
                assert Image.open(io.BytesIO(png)).convert(mode).tobytes() == raw
                assert run(png, "decode", 1) == raw
                if w == 8 // depth + 1:
                    verify(run(png, "repack"), w, 5, mode, raw, choose(raw, w, mode)[0])
                yield f"packed {color=} {depth=} {w=}"
    for color, palette, error in [(3, bytes(15), "plte.depth 33"),
                                  (3, bytes(9), "palette.index 3"),
                                  (0, bytes(3), "plte.color 33")]:
        run(source(4, 1, color, 2, b"\0\x1b", chunk(b"PLTE", palette)), "decode", error=error)
        yield error


def order_control(run):
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        root = Path(tmp)
        for path in HERE.glob("*.vva"):
            (root / path.name).write_bytes(path.read_bytes())
        path = root / "packed.vva"
        text = path.read_text()
        line = "let shift = 8 - BITS - bit % 8;"
        assert text.count(line) == 1
        path.write_text(text.replace(line, "let shift = if BITS == 2 { bit % 8 } else { 8 - BITS - bit % 8 };"))
        mutant = Runner(run.engine, root)
        bit_order(mutant, 0x55, [1] * 4)
        try:
            bit_order(mutant, 0x1b, range(4))
        except AssertionError as exc:
            good = bytes([0, 85, 170, 255])
            assert exc.args == ((bytes(c for v in good[::-1] for c in [v]*3),
                                 bytes(c for v in good for c in [v]*3)),), exc
            yield "depth 2 reversed 255,170,85,0 caught, 0x55 unchanged"
        else:
            raise AssertionError("missed reversed bit order")


def draft_control(run):
    twin = """use std::antivalue::{Be, Draft, Hole};
fn settle(out: &mut Draft, hole: Hole<Be<u32>>) {
    hole.fill(out, Be(3u32));
}
pub fn probe() -> u32 {
    let mut out = Draft::new();
    let mut other = Draft::new();
    let (len, hole) = out.later::<Be<u32>>();
    out.place(len);
    out.write(b"abc");
    settle(&mut out, hole);
    let packet = out.finish().unwrap();
    assert!(packet.as_slice() == b"\\x00\\x00\\x00\\x03abc");
    packet.len() as u32
}
"""
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        path = Path(tmp) / "length.vva"
        path.write_text(twin.replace("settle(&mut out, hole);", "hole.fill(&mut other, Be(3u32));"))
        p = subprocess.run([run.compiler, "check", path], capture_output=True, text=True, timeout=55)
        assert p.returncode and "E_BRAND" in p.stderr, p.stderr
        yield "foreign draft"
        path.write_text(twin)
        p = subprocess.run([run.compiler, "run", path, "--engine", run.engine],
                           capture_output=True, timeout=55)
        assert (p.returncode, p.stdout, p.stderr) == (0, b"7\n", b""), p
        yield "helper fills original draft"


def stream_bytes(png):
    pieces = list(unpack(png))
    assert pieces[0][1] == b"IHDR" and pieces[-1][1:] == (b"IEND", b"")
    assert all(t == b"IDAT" for _, t, _ in pieces[1:-1])
    body = b"".join(p for _, _, p in pieces[1:-1])
    data = inflate_exact(body)
    return pieces[0][2], body, data


def verify_samples(png, w, h, channels, depth, raw, plain=False):
    ihdr, body, rows = stream_bytes(png)
    color = 2 if channels == 3 else 6
    assert ihdr == struct.pack(">IIBBBBB", w, h, depth, color, 0, 0, 0)
    n = channels * depth // 8
    want = force(raw, w*n, n, [0]*h) if plain else choose(raw, w, "x"*n)[0]
    assert rows == want and body == stored(want)
    if depth == 8:
        assert pillow(png, "RGB" if channels == 3 else "RGBA") == raw


def precision(run):
    # The inherited 128-square RGBA8 test remains active. Check the
    # largest new raw size and the first byte beyond that exact frame.
    maximum = bytes(range(256)) * 512
    png = run(maximum, "encode", "rgba16", 128, 128)
    verify_samples(png, 128, 128, 4, 16, maximum, True)
    run(maximum + b"!", "encode", "rgba16", 128, 128, error="raw.size 131073")
    yield "RGBA16 131072 bytes, three blocks and first excess byte"
    for depth in (8, 16):
        size = depth // 8
        white = (1 << depth) - 1
        base = 0xab31 if depth == 16 else 0x31
        for kind, count in [(0, 1), (2, 3), (4, 2), (6, 4)]:
            for keyed in ([False, True] if kind in (0, 2) else [False]):
                values = [[base + c + (i % 3 if c == 0 else 0) for c in range(count)]
                          for i in range(6)]
                if kind >= 4:
                    for i, p in enumerate(values):
                        p[-1] = [0, white, base][i % 3]
                key = values[0] if keyed else None
                out = []
                for pixel in values:
                    rgb = pixel[:1]*3 if kind in (0, 4) else pixel[:3]
                    if keyed:
                        rgb.append(0 if pixel == key else white)
                    if kind >= 4:
                        rgb.append(pixel[-1])
                    out.append(rgb)
                channels = len(out[0])
                def serialize(pixels):
                    return b"".join(v.to_bytes(size, "big") for pixel in pixels for v in pixel)
                raw = serialize(out)
                before = chunk(b"tRNS", struct.pack(">" + "H"*count, *key)) if keyed else b""
                rows = force(serialize(values), 3*count*size, count*size, [1, 4])
                png = source(3, 2, kind, depth, rows, before)
                assert run(png, "decode") == raw
                if depth == 8:
                    mode = "RGBA" if channels == 4 else "RGB"
                    assert Image.open(io.BytesIO(png)).convert(mode).tobytes() == raw
                repacked = run(png, "repack", 5, threads=2)
                verify_samples(repacked, 3, 2, channels, depth, raw)
                assert run(repacked, "decode") == raw
                if depth == 16 and kind in (2, 6) and not keyed:
                    assert run(png, "repack", 5) == repacked
                    encoded = run(raw, "encode", "rgb16" if channels == 3 else "rgba16", 3, 2)
                    verify_samples(encoded, 3, 2, channels, depth, raw, True)
                    assert run(encoded, "decode") == raw
                yield f"exact {kind=} {depth=} {keyed=}"
    for depth in (1, 2, 4):
        samples = [0, 1, 0, (1 << depth)-1]
        raw = b"".join(bytes([v * 255 // ((1 << depth)-1)]*3 + [0 if v == 1 else 255])
                       for v in samples)
        png = source(4, 1, 0, depth, b"\0"+pack_row(samples, depth), chunk(b"tRNS", b"\0\1"))
        assert run(png, "decode") == raw
        verify_samples(run(png, "repack"), 4, 1, 4, 8, raw)
        yield f"key before expansion {depth=}"
    for kind, depth, payload, error in [
        (0, 1, b"\0\2", "trns.range 41"), (0, 16, b"\0", "trns.size 33"),
        (2, 8, bytes(4)+b"\1\0", "trns.range 45"), (2, 16, bytes(7), "trns.size 33"),
        (4, 8, bytes(2), "trns.color 33"), (6, 16, bytes(6), "trns.color 33"),
        (3, 16, None, "ihdr.depth 24"), (4, 4, None, "ihdr.depth 24")]:
        png = source(1, 1, kind, depth, bytes(9), chunk(b"tRNS", payload) if payload else b"")
        run(png, "decode", error=error)
        yield error


# Classify original coordinates by an 8x8 periodic pass map. This does
# not use the decoder's origin, step or extent arithmetic.
TILE = ("16462646", "77777777", "56565656", "77777777",
        "36463646", "77777777", "56565656", "77777777")


def adam_rows(w, h, depth, count, pixels):
    by_pass = {}
    for y in range(h):
        for x in range(w):
            number = int(TILE[y % 8][x % 8])
            by_pass.setdefault(number, {}).setdefault(y, []).append(pixels[y*w+x])
    data = bytearray()
    passes = []
    for number, lines in sorted(by_pass.items()):
        prev = b""
        passes.append((number, len(next(iter(lines.values()))), len(lines), len(data)))
        for i, line in enumerate(lines.values()):
            if depth < 8:
                packed = pack_row([p[0] for p in line], depth)
            else:
                packed = b"".join(line)
            data.extend(residuals(packed, prev, max(1, count*depth//8), (2+i) % 5))
            prev = packed
    return bytes(data), passes


def adam(run):
    for w, h, depth, color, count in [(1, 1, 1, 0, 1), (1, 11, 4, 0, 1),
            (13, 1, 2, 3, 1), (5, 5, 2, 0, 1), (9, 7, 16, 6, 4),
            (8, 8, 8, 2, 3), (11, 13, 8, 6, 4)]:
        before = b""
        if depth < 8:
            n = 1 << depth
            pixels = [bytes([(i * 17 + i//3) % n]) for i in range(w*h)]
            if color == 3:
                palette = bytes(range(3*n))
                before = chunk(b"PLTE", palette)
                raw = b"".join(palette[p[0]*3:p[0]*3+3] + b"\xff" for p in pixels)
            else:
                raw = b"".join(bytes([p[0]*255//(n-1)]) * 3 for p in pixels)
        else:
            size = count * depth // 8
            raw = bytes((i * 73 + i//13) % 256 for i in range(w*h*size))
            pixels = [raw[i:i+size] for i in range(0, len(raw), size)]
        channels = 4 if color in (3, 6) else 3
        rows, passes = adam_rows(w, h, depth, count, pixels)
        png = source(w, h, color, depth, rows, before, 1, True)
        if depth <= 8:
            mode = "RGBA" if channels == 4 else "RGB"
            assert Image.open(io.BytesIO(png)).convert(mode).tobytes() == raw
        assert run(png, "decode", 3) == raw
        details = run(png, "inspect").splitlines()
        assert [line for line in details if line.startswith(b"pass ")] == [
            ("pass %d %d %d %d" % p).encode() for p in passes]
        verify_samples(run(png, "repack"), w, h, channels, max(depth, 8), raw)
        yield f"Adam7 {w}x{h} depth {depth} type {color} {len(passes)} passes"
    assert len(passes) == 7
    last = passes[-1][3]
    for cut in (passes[2][3], last+1, len(rows)-1):
        run(source(w, h, color, depth, rows[:cut], interlace=1), "decode", error=f"rows.short {cut}")
        yield f"short pass {cut}"
    bad = rows[:last] + b"\5" + rows[last+1:]
    run(source(w, h, color, depth, bad, interlace=1), "inspect", error=f"row.filter {last}")
    yield "last pass bad filter"


def reuse_control(run):
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        root = Path(tmp)
        for path in HERE.glob("*.vva"):
            (root / path.name).write_bytes(path.read_bytes())
        path = root / "scanlines.vva"
        text = path.read_text()
        line = "sink.scatter(*pass, bands);"
        assert text.count(line) == 1
        path.write_text(text.replace(line, "scratch[0] = 42;\n        " + line))
        p = subprocess.run([run.compiler, "check", root / "main.vva"],
                           capture_output=True, text=True, timeout=55)
        assert p.returncode != 0 and "E_BORROW" in p.stderr, p.stderr
        yield "early reuse"


def window_crossing():
    # Flush a compressed prefix, then append two fixed matches. The first wraps the dictionary
    # while copying overlapping bytes. The second reads distance 32768.
    prefix = bytes(0 if i % 514 == 0 else (19*i+7) % 251 for i in range(32760))
    rows = prefix + prefix[-8:]*2 + prefix[8:128]
    assert len(rows) == 514*64
    # Length codes from 257 to 279 have seven bits starting at zero
    # for symbol 256. Huffman codes are MSB-first, extra bits LSB-first.
    def extra(v, n):
        return format(v, f"0{n}b")[::-1]
    bits = ("110" + format(267-256, "07b") + "1" + "00101" + "1" +
            "11000000" + extra(120-115, 4) +
            "11101" + extra(32768-24577, 13) + "0000000")
    bits += "0" * (-len(bits) % 8)
    block = bytes(int(bits[i:i+8][::-1], 2) for i in range(0, len(bits), 8))
    encoder = zlib.compressobj()
    start = encoder.compress(prefix) + encoder.flush(zlib.Z_SYNC_FLUSH)
    stream = start + block + struct.pack(">I", zlib.adler32(rows))
    assert inflate_exact(stream) == rows
    raw = b"".join(rows[i+1:i+514] for i in range(0, len(rows), 514))
    return fixture(171, 64, 2, [stream[:-8], b"", stream[-8:-3], stream[-3:]]), raw


def live(run):
    read = Runner(run.engine, entry="stream.vva")
    raw = bytes([17, 63, 155, 10, 20, 30]) * 5
    rows = force(raw, 6, 3, [0, 1, 2, 3, 4])
    for encoded in [stored(rows), zlib.compress(rows)]:
        png = fixture(2, 5, 2, [bytes([v]) for v in encoded], after=chunk(b"tEXt", b"x\0y"))
        assert read(png, 1) == run(png, "decode") == raw
        yield "one-byte reads across IDAT, Adler, filters and CRC"
    for width in [128, 129, 256]:
        raw = bytes(i % 11 for i in range(width * 8 * 3))
        png = source(width, 3, 6, 16, force(raw, width*8, 8, [0]*3))
        assert (stream_bytes(png)[1][2] >> 1) & 3 == 2
        assert read(png, 2) == raw
        yield f"dynamic RGBA16 {width=}"
    read(source(257, 1, 6, 8, b""), error="width 257")
    yield "first excess live width"
    png, raw = window_crossing()
    assert read(png, 37) == raw
    yield "dictionary wrap and distance 32768"
    raw = b"abc"
    base = source(1, 1, 2, 8, b"\0"+raw)
    limit = 270336
    text = chunk(b"tEXt", b"k\0" + b"x"*(limit-len(base)-14))
    full = base[:-12] + text + base[-12:]
    assert len(full) == limit and read(full) == raw
    yield "last live byte after 256 KiB"
    read(full+b"!", error=f"input.limit {limit}")
    yield "first excess live byte"
    for size in [0, 4097]:
        read(base, size, error=f"read.size {size}")
        yield f"read size {size}"
    assert read(base, 4096) == raw
    yield "maximum requested read size"
    good = zlib.compress(b"\0abc")
    for data, error in [
        (base[:-1], f"chunk.crc.short {len(base)-4}"),
        (base[:-1] + bytes([base[-1]^1]), f"chunk.crc {len(base)-4}"),
        (base+b"!", f"iend.trailing {len(base)}"),
        (base[:-12], f"iend.missing {len(base)-12}"),
        (fixture(1, 1, 2, [good+b"!"]), f"zlib.trailing {len(good)}"),
        (fixture(1, 1, 2, [good[:-1]]), f"deflate.short {len(good)-1}"),
        (fixture(1, 1, 2, [good[:-1]+bytes([good[-1]^1])]), f"zlib.adler {len(good)-4}"),
        (fixture(1, 1, 2, [b"\x78\x20"+good[2:]]), "zlib.dictionary 1"),
        (fixture(1, 1, 2, [b"\x78\x01\x07"]), "deflate.block 3"),
        # Stored LEN/NLEN disagree, then an impossible dynamic alphabet,
        # an empty dynamic code-length tree, and a match before any output.
        (fixture(1, 1, 2, [b"\x78\x01\x01\x01\0\0\0"]), "deflate.stored 7"),
        (fixture(1, 1, 2, [b"\x78\x01\xfd\0\0"]), "deflate.alphabet 5"),
        (fixture(1, 1, 2, [b"\x78\x01\x05\0\0\0"]), "deflate.tree 6"),
        (fixture(1, 1, 2, [b"\x78\x01\x03\x02"]), "deflate.distance 4"),
        (source(1, 2, 2, 8, b"\0abc\5xyz"), "row.filter 4"),
        (source(1, 1, 2, 8, b"\0ab"), "rows.short 3"),
        (source(1, 1, 2, 8, b"\0abcd"), "rows.excess 4")]:
        read(data, 1, error=error)
        yield error


def fixed_oracle(rows):
    # Generate canonical alphabets and expanded extra-value ranges
    # independently of the encoder's interval tables.
    widths = [8]*144 + [9]*112 + [7]*24 + [8]*8
    codes = {}
    code = 0
    for width in range(1, 10):
        code *= 2
        for i, size in enumerate(widths):
            if size == width:
                codes[i] = f"{code:0{size}b}"
                code += 1

    def alphabet(start, extras):
        table = {}
        for i, width in enumerate(extras):
            for n in range(1 << width):
                table[start] = i, (f"{n:0{width}b}"[::-1] if width else "")
                start += 1
        return table

    lengths = alphabet(3, [0]*8 + [b for b in range(1, 6) for _ in range(4)])
    lengths[258] = 28, ""
    distances = alphabet(1, [0]*4 + [b for b in range(1, 14) for _ in range(2)])
    bits = ["110"]
    chains = {}
    literals = 0
    matches = []

    def key(i):
        a, b, c = rows[i:i+3]
        return (251*a + 31*b + c) & 4095

    at = 0
    while at < len(rows):
        best = 2
        dist = 0
        if at + 3 <= len(rows):
            for j in chains.get(key(at), [])[-16:][::-1]:
                if at-j > 32768:
                    continue
                n = 0
                while n < min(258, len(rows)-at) and rows[j+n] == rows[at+n]:
                    n += 1
                if n > best:
                    best, dist = n, at-j
        if dist:
            matches.append((best, dist))
            l, extra_l = lengths[best]
            d, extra_d = distances[dist]
            bits.extend([codes[257+l], extra_l, f"{d:05b}", extra_d])
        else:
            literals += 1
            bits.append(codes[rows[at]])
            best = 1
        for i in range(at, min(at+best, len(rows)-2)):
            chains.setdefault(key(i), []).append(i)
        at += best
    bits = "".join(bits) + codes[256]
    bits += "0" * (-len(bits) % 8)
    block = bytes(int(bits[i:i+8][::-1], 2) for i in range(0, len(bits), 8))
    result = b"\x78\x01" + block + struct.pack(">I", zlib.adler32(rows))
    assert inflate_exact(result) == rows
    metrics = (literals, len(matches), max((a for a, _ in matches), default=0),
               max((b for _, b in matches), default=0), len(result), len(stored(rows)))
    return result, metrics, matches


def compression(run):
    import random
    far = bytearray(128 * 65 * 4)
    far[:3] = far[32768-63:32768-60] = b"\x0b\x16\x21"
    for name, w, h, data in [
            ("constant", 32, 12, bytes(32*12*4)),
            ("three", 6, 1, b"abcdefghabcXdefYyz234567"),
            ("random", 17, 6, random.Random(17).randbytes(17*6*4)),
            ("window", 128, 65, bytes(far))]:
        assert len(data) == w*h*4
        rows, _ = choose(data, w, "RGBA")
        candidate, metrics, matches = fixed_oracle(rows)
        expected = min([stored(rows), candidate], key=len)
        png = source(w, h, 6, 8, force(data, 4*w, 4, [0]*h))
        if name == "constant":
            assert (258, 1) in matches
        if name == "three":
            assert min(n for n, _ in matches) == 3
        if name == "random":
            assert len(candidate) > len(expected)
        if name == "window":
            assert metrics[3] == 32768
        stats = tuple(map(int, run(png, "tokens").split()))
        assert metrics == stats, (metrics, stats)
        packed = run(png, "compress")
        assert run(png, "compress", threads=2) == packed
        ihdr, body, actual = stream_bytes(packed)
        assert ihdr == struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
        assert body == expected and actual == rows
        assert pillow(packed, "RGBA") == data
        if name == "constant":
            assert len(packed) < len(run(png, "repack"))
            assert run(packed, "decode") == data
        yield f"{name} tokens {stats} file bytes {len(packed)}"


MILL = "760d8633fa37e709013dcda71631b80b958cdd6f"


def mill_members(blob):
    result = []
    at = 0
    while at < len(blob):
        n, = struct.unpack_from("<H", blob, at)
        at += 2
        assert 0 < n <= 2048 and at+n <= len(blob)
        result.append(blob[at:at+n])
        at += n
    assert at == len(blob) <= 16384
    return result


def archive(run):
    # Input identities deliberately differ from lexical order.
    cases = [
        (3, 3, 6, 8, indexed_fixture()[0], indexed_fixture()[1]),
        (4, 1, 2, 8, source(4, 1, 0, 2, b"\0\x1b"), bytes([0]*3+[85]*3+[170]*3+[255]*3)),
    ]
    for v in (1, 2):
        raw = struct.pack(">4H", 0xfe00+v, 0x30ab, 0x12ef, 0)
        cases.append((1, 1, 6, 16, source(1, 1, 6, 16, b"\0"+raw), raw))
    packed = []
    decoded = []
    for w, h, kind, depth, png, raw in cases:
        member = run(png, "repack", 13)
        verify_samples(member, w, h, 3 if kind == 2 else 4, depth, raw)
        assert len(member) < 2048
        packed.append(member)
        decoded.append(struct.pack("<IHHBB", 6+len(raw), w, h, kind, depth) + raw)
    assert len(set(packed)) == len(cases)
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        root = Path(tmp).resolve()
        export = subprocess.run(["git", "archive", MILL, "examples/programs/buildmill",
                                 "LICENSE", "NOTICE"], capture_output=True, check=True, timeout=30)
        subprocess.run(["tar", "-x", "-C", root], input=export.stdout, check=True, timeout=30)
        peer = root / "examples/programs/buildmill/main.vva"
        src = root / "src"
        work = root / "work"
        src.mkdir()
        work.mkdir()
        manifest = b"build png\npng bundle archive - z.png a.png last.png\n"
        cmd = [run.compiler, "run", peer, "--engine", run.engine,
               "--grant", f"src={src}", "--grant", f"work={work}", "--grant", "input", "--grant", "out"]
        (src / "z.png").write_bytes(packed[0])
        (src / "a.png").write_bytes(packed[1])
        for generation, reason in [(1, "cold"), (2, "inputs")]:
            last = generation + 1
            (src / "last.png").write_bytes(packed[last])
            result = subprocess.run(cmd, input=manifest, capture_output=True, timeout=100)
            log = f"run png {reason}\ngeneration {generation}\n".encode()
            assert (result.returncode, result.stdout, result.stderr) == (0, log, b""), result
            assert (work / "current").read_bytes() == bytes([generation])
            blob = (work / f"files{generation}/bundle").read_bytes()
            members = mill_members(blob)
            assert members == [packed[0], packed[1], packed[last]]
            assert run(blob, "archive") == decoded[0]+decoded[1]+decoded[last]
            if generation == 1:
                files = HERE / "fixtures"
                assert blob == (files / "bundle.bin").read_bytes()
                assert b"".join(decoded[:3]) == (files / "records.bin").read_bytes()
            if generation == 2:
                assert (work / "files1/bundle").read_bytes() == old
                start = len(blob)-len(members[-1])
                assert blob[:start] == old[:start] and blob != old
            old = blob
            yield f"Build Mill {reason} slot {generation} {list(map(len, members))}"
        run(blob[:-1], "archive", error=f"archive.payload {start}")
        yield "archive short final member"
        run(blob[:-1]+bytes([blob[-1]^1]), "archive", error=f"chunk.crc {len(members[-1])-4}")
        yield "late PNG failure in full member"
    for blob, error in [(b"", "archive.size 0"), (b"a", "archive.length 0"),
                        (bytes(2), "archive.member 0"), (b"\1\x08", "archive.member 0"),
                        (bytes(16385), "archive.size 16385")]:
        run(blob, "archive", error=error)
        yield error

    one = struct.pack("<H", len(packed[1])) + packed[1]
    assert run(one * 64, "archive") == decoded[1] * 64
    yield "64 members"
    run(one * 65, "archive", error=f"archive.count {len(one)*64}")
    yield "65th member"

    def padded(size):
        base = packed[1]
        text = chunk(b"tEXt", b"k\0" + b"x" * (size - len(base) - 14))
        return struct.pack("<H", size) + base[:-12] + text + base[-12:]

    # Seven 2050-byte records and one 2034-byte record exactly fill 16 KiB.
    full = padded(2048) * 7 + padded(2032)
    assert len(full) == 16384 and run(full, "archive") == decoded[1] * 8
    yield "last archive and member bytes"


def indexed(run):
    for n in (1, 2, 3, 4, 5, 16, 17, 256):
        w, h = (128, 2) if n == 256 else (n + 2, 2)
        palette = [bytes([i, i//3, i ^ 0xaa, 255]) for i in range(n)]
        if n >= 3:
            palette[0] = palette[0][:3] + b"\0"
            palette[1] = palette[1][:3] + b"\0"
            palette[2] = palette[0][:3] + b"\x80"
        indices = [i % n for i in range(w*h)]
        raw = b"".join(palette[i] for i in indices)
        png = source(w, h, 6, 8, force(raw, w*4, 4, [1, 4]))
        result = run(png, "indexed")
        depth = next(bits for bits in [1, 2, 4, 8] if 2**bits >= n)
        header = struct.pack(">IIBBBBB", w, h, depth, 3, 0, 0, 0)
        triples = b"".join(p[:3] for p in palette)
        alpha = bytes(p[3] for p in palette).rstrip(b"\xff")
        before = chunk(b"IHDR", header) + chunk(b"PLTE", triples)
        if alpha:
            before += chunk(b"tRNS", alpha)
        rows = bytearray()
        for y in range(h):
            bits = "".join(format(i, f"0{depth}b") for i in indices[y*w:y*w+w])
            rows.append(0)
            bits += "0" * (-len(bits) % 8)
            rows += int(bits, 2).to_bytes(len(bits)//8, "big")
        body = min([stored(rows), fixed_oracle(rows)[0]], key=len)
        assert result == SIGNATURE+before+chunk(b"IDAT", body)+chunk(b"IEND")
        assert inflate_exact(body) == rows
        assert pillow(result, "RGBA") == run(result, "decode") == raw
        assert run(result, "indexed") == result
        yield f"exact palette {n} entries depth {depth}"
    rgb = b"".join(i.to_bytes(3, "big") for i in range(257)) + bytes(3)
    run(source(86, 3, 2, 8, force(rgb, 258, 3, [0]*3)), "indexed", error="indexed.colors 256")
    yield "257th distinct color"
    run(source(1, 1, 0, 16, b"\0\1\2"), "indexed", error="indexed.depth 16")
    yield "no silent 16-bit palette loss"


def crops(run):
    for w, h, depth, channels in [(7, 5, 8, 3), (9, 7, 16, 4)]:
        n = depth//8*channels
        raw = bytes((17*i + i//5) % 256 for i in range(w*h*n))
        color = 2 if channels == 3 else 6
        pixels = [raw[i:i+n] for i in range(0, len(raw), n)]
        rows, _ = adam_rows(w, h, depth, channels, pixels)
        png = source(w, h, color, depth, rows, interlace=1)
        original = run(png, "decode")
        assert original == raw
        for x, y, width, height in [(0, 0, w, h), (w-1, h-1, 1, 1), (1, 1, w-3, h-2)]:
            want = b"".join(original[(j*w+x)*n:(j*w+x+width)*n] for j in range(y, y+height))
            args = ["crop", x, y, width, height]
            result = run(png, *args)
            assert run(png, *args, threads=2) == result
            ihdr, _, filtered = stream_bytes(result)
            assert ihdr == struct.pack(">IIBBBBB", width, height, depth, color, 0, 0, 0)
            assert filtered == choose(want, width, "x"*n)[0]
            assert run(result, "decode") == want
            yield f"crop {depth=} {args}"
    png, raw, _ = indexed_fixture()
    sub = run(png, "crop", 1, 0, 2, 2)
    assert pillow(sub, "RGBA") == run(sub, "decode") == raw[4:12]+raw[16:24]
    yield "expanded palette crop"
    levels = [0, 1, 2, 3, 1, 2, 3, 1, 0, 2]
    rgba = b"".join(bytes([v*85]*3 + [0 if v == 1 else 255]) for v in levels)
    packed = pack_row(levels[:5], 2) + pack_row(levels[5:], 2)
    gray = source(5, 2, 0, 2, force(packed, 2, 1, [1, 4]), chunk(b"tRNS", b"\0\1"))
    assert run(gray, "decode") == rgba
    result = run(gray, "crop", 3, 0, 2, 2)
    assert pillow(result, "RGBA") == run(result, "decode") == rgba[12:20] + rgba[32:]
    yield "packed keyed crop across byte boundary"
    for args, error in [((3, 0, 1, 1), "crop.x 3"), ((0, 0, 0, 1), "crop.x 0"),
                        ((0, 2, 3, 2), "crop.y 2"), ((0, 3, 1, 1), "crop.y 3"),
                        ((0, 0, 1, 0), "crop.y 0"), ((1, 0, 2**64-1, 1), f"crop.x {2**64-1}")]:
        run(png, "crop", *args, error=error)
        yield error
    png = source(1, 2, 2, 8, b"\0abc\5def")
    run(png, "crop", 0, 0, 1, 1, error="row.filter 4")
    yield "validate excluded row"


def wide_gray(w, h, depth):
    levels = [bytes([(x*3+y*7+x//8) % (1 << depth)]) for y in range(h) for x in range(w)]
    rows, _ = adam_rows(w, h, depth, 1, levels)
    png = source(w, h, 0, depth, rows, interlace=1)
    gray = bytes(v[0] * (255 // ((1 << depth)-1)) for v in levels)
    assert Image.open(io.BytesIO(png)).convert("L").tobytes() == gray
    return png, gray


def regions(run):
    read = Runner(run.engine, entry="stream.vva")
    for w, depth in [(128, 1), (129, 2), (256, 4)]:
        png, raw = wide_gray(w, 9, depth)
        if w == 128:
            assert run(png, "decode") == bytes(c for v in raw for c in [v]*3)
        else:
            run(png, "decode", error=f"width {w}")
        assert read(png) == raw
        want = b"".join(raw[y*w-9:y*w] for y in range(2, 10))
        assert read(png, "crop", w-9, 1, 9, 8) == want
        if w == 129:
            fixture = (HERE/"fixtures/wide.png").read_bytes()
            assert Image.open(io.BytesIO(fixture)).convert("L").tobytes() == raw
            assert read(fixture, "crop", 120, 1, 9, 8) == (HERE/"fixtures/right.gray").read_bytes() == want
        yield f"Adam7 gray crop through last row {w=} {depth=}"
    read(png[:-1]+bytes([png[-1]^1]), "crop", 1, 1, 3, 1, error=f"chunk.crc {len(png)-4}")
    yield "late CRC hides complete region"
    for args, err in [((256, 0, 1, 1), "crop.x 256"), ((0, 8, 1, 2), "crop.y 2"),
                      ((0, 0, 0, 1), "crop.x 0"), (("x", 0, 1, 1), "argument.number 1")]:
        read(png, "crop", *args, error=err)
        yield err


def region_control(run):
    png = source(8, 1, 0, 1, b"\0\x55")

    def oracle(read, x):
        got = read(png, "crop", x, 0, 3, 1)
        want = bytes([0, 255] * 4)[x:x+3]
        assert got == want, (got, want)

    direct = Runner(run.engine, entry="stream.vva")
    oracle(direct, 0)
    oracle(direct, 1)
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        root = Path(tmp)
        for path in HERE.glob("*.vva"):
            (root / path.name).write_bytes(path.read_bytes())
        path = root / "sink.vva"
        text = path.read_text()
        line = "let bit = i * layout.depth;"
        assert text.count(line) == 1
        path.write_text(text.replace(line, "let bit = i * layout.depth / 8 * 8;"))
        mutant = Runner(run.engine, root, "stream.vva")
        oracle(mutant, 0)
        try:
            oracle(mutant, 1)
        except AssertionError as exc:
            assert exc.args == ((b"\0\xff\0", b"\xff\0\xff"),), exc
            yield "one-bit crop x=1 mutant 010 vs 101, x=0 both 010"
        else:
            raise AssertionError("missed byte-rounded crop")


def generic_control(run):
    twin = r"""use std::antivalue::{Be, Draft, Hole};
fn chunk<const N: usize>(out: &mut Draft, h: Hole<Be<u32>>, data: &[u8; N]) -> Hole<Be<u32>> {
    out.write(data);
    h
}
pub fn probe() -> u32 {
    let mut out = Draft::new();
    let mut other = Draft::new();
    let (length, h) = out.later::<Be<u32>>();
    out.place(length);
    let hole = chunk::<3>(&mut out, h, b"abc");
    hole.fill(&mut out, Be(3u32));
    assert!(out.finish().unwrap().as_slice() == b"\x00\x00\x00\x03abc");
    7
}
"""
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        path = Path(tmp) / "generic.vva"
        path.write_text(twin.replace("fill(&mut out", "fill(&mut other"))
        proc = subprocess.run([run.compiler, "check", path], capture_output=True, text=True, timeout=55)
        assert proc.returncode and "E_BRAND" in proc.stderr, proc
        yield "generic foreign draft"
        path.write_text(twin)
        proc = subprocess.run([run.compiler, "run", path, "--engine", run.engine], capture_output=True, timeout=55)
        assert (proc.returncode, proc.stdout, proc.stderr) == (0, b"7\n", b""), proc
        yield "generic writer settles on issuing draft"


def typed_rows(run):
    read = Runner(run.engine, entry="stream.vva")
    for depth in (8, 16):
        for color, count in [(0, 1), (2, 3), (4, 2), (6, 4)]:
            unit = depth//8
            stride = count * unit
            channels = [(i*0x2fa3 + i//3 + 0xff80) % (1 << depth) for i in range(35*count)]
            raw = b"".join(v.to_bytes(unit, "big") for v in channels)
            png = source(7, 5, color, depth, force(raw, 7*stride, stride, [0, 1, 2, 3, 4]))
            got = read(png)
            assert list(v[0] for v in struct.iter_unpack(">H" if unit == 2 else "B", got)) == channels
            assert read(png, "crop", 2, 1, 3, 4) == b"".join(
                raw[(y*7+2)*stride:(y*7+5)*stride] for y in range(1, 5))
            if depth == 8:
                assert pillow(png, {0:"L", 2:"RGB", 4:"LA", 6:"RGBA"}[color]) == raw
            yield f"all predictors, adjacent rows {depth=} {color=}"


def palette_limits(run):
    for n in (1, 2, 3, 16, 17, 256, 257):
        colors = [struct.pack(">I", (j << 8) | (0 if j % 3 else 99)) for j in range(n)]
        count = (n + 16)//17*17
        raw = b"".join(colors[j % n] for j in range(count))
        png = source(17, count//17, 6, 8, force(raw, 68, 4, [4]*(count//17)))
        if n == 257:
            run(png, "indexed", 256, error="indexed.colors 256")
        else:
            result = run(png, "indexed", n)
            assert pillow(result, "RGBA") == raw
            parts = {tag: data for _, tag, data in unpack(result)}
            table = parts[b"PLTE"]
            alpha = parts[b"tRNS"].ljust(n, b"\xff")
            assert [table[i:i+3]+alpha[i//3:i//3+1] for i in range(0, len(table), 3)] == colors
            if n > 1:
                run(png, "indexed", n-1, error=f"indexed.colors {n-1}")
        yield f"palette limit {n}"
    for n in [0, 257]:
        run(b"", "indexed", n, error=f"indexed.limit {n}")
        yield f"invalid palette limit {n}"


def squared_rows(run):
    for depth, count in [(8, 3), (8, 4), (16, 3), (16, 4)]:
        stride = count * depth//8
        pitch = 5*stride
        raw = bytes(pitch) + bytes((i*213 + i*i//5 + 128) % 256 for i in range(pitch*12))
        rows = []
        prev = b""
        for i in range(13):
            line = raw[i*pitch:(i+1)*pitch]
            choices = [residuals(line, prev, stride, k) for k in range(5)]
            scores = [sum((b if b < 128 else b-256)**2 for b in r[1:]) for r in choices]
            rows.append(choices[scores.index(min(scores))])
            prev = line
        want = b"".join(rows)
        assert rows[0] == bytes(pitch+1)
        assert want != choose(raw, 5, "x"*stride)[0]
        color = 2 if count == 3 else 6
        png = source(5, 13, color, depth, force(raw, pitch, stride, [4]*13))
        result = run(png, "squared")
        assert stream_bytes(result)[2] == want and run(result, "decode") == raw
        if depth == 8:
            assert pillow(result, "RGB" if count == 3 else "RGBA") == raw
        yield f"squared scores including zero ties and -128 {count=} {depth=}"


def pairs(run):
    for stride in (3, 4, 6, 8):
        pitch = 3 * stride
        raw = bytes((i*51 + i//3 + 195) % 256 for i in range(pitch)) * 5
        png = source(3, 5, 2 if stride in (3, 6) else 6, 16 if stride > 4 else 8,
                     force(raw, pitch, stride, [4, 2, 1, 3, 0]))
        expected, kinds = choose(raw, 3, "x"*stride)
        assert kinds[1:] == [2]*4
        serial = run(png, "bands", 0, threads=1)
        assert stream_bytes(serial)[2] == expected
        for cut in (1, 4, 5):
            for width in (1, 2):
                assert run(png, "bands", cut, threads=width) == serial
        assert run(serial, "decode") == raw
        yield f"explicit prior row {stride=}, cuts 0/1/4/5"
    run(png, "bands", 6, error="bands.split 6")
    yield "first excess band"


def write_adam(run):
    for w, h, n in [(1, 1, 1), (1, 7, 2), (7, 1, 3), (5, 5, 16), (9, 7, 17), (17, 17, 256)]:
        colors = [bytes([i, 255-i, i^31, 0 if i < 3 else 255]) for i in range(n)]
        indices = [i%n for i in range(w*h)]
        raw = b"".join(colors[i] for i in indices)
        result = run(source(w, h, 6, 8, force(raw, 4*w, 4, [4]*h)), "adam7")
        parts = list(unpack(result))
        depth = next(d for d in (1, 2, 4, 8) if 2**d >= n)
        assert parts[0][2] == struct.pack(">IIBBBBB", w, h, depth, 3, 0, 0, 1)
        rows = inflate_exact(b"".join(payload for _, tag, payload in parts if tag == b"IDAT"))
        at = 0
        for number in "1234567":
            for y in range(h):
                row = [indices[y*w+x] for x in range(w) if TILE[y%8][x%8] == number]
                if row:
                    bits = "".join(format(i, f"0{depth}b") for i in row)
                    bits += "0" * (-len(bits)%8)
                    want = b"\0" + int(bits, 2).to_bytes(len(bits)//8, "big")
                    assert rows[at:at+len(want)] == want
                    at += len(want)
        assert at == len(rows)
        assert pillow(result, "RGBA") == raw == run(result, "decode")
        yield f"Adam7 output {w}x{h} depth {depth}"


def records(items):
    return b"".join(struct.pack(">4sH", tag, len(data)) + data for tag, data in items)


def metadata(run):
    density = struct.pack(">IIB", 3780, 7560, 1)
    phys = chunk(b"pHYs", density)
    text = chunk(b"tEXt", b"Title\0caf\xe9")
    body = [zlib.compress(b"\0abc")]
    base = fixture(1, 1, 2, body)
    png = fixture(1, 1, 2, body, phys + text, chunk(b"tEXt", b"After\0line\n2"))
    expected = [(tag, data) for _, tag, data in unpack(png) if tag in (b"pHYs", b"tEXt")]
    assert run(png, "metadata") == records(expected)
    with Image.open(io.BytesIO(png)) as im:
        im.load()
        assert im.text == {"Title": "café", "After": "line\n2"}
        assert tuple(round(v/.0254) for v in im.info["dpi"]) == (3780, 7560)
    yield "Latin-1, LF and integer pixels per metre"
    before = b"".join(chunk(b"tEXt", str(i).encode()+b"\0") for i in range(16))
    png = fixture(1, 1, 2, body, before)
    assert run(png, "metadata") == records([(b"tEXt", str(i).encode()+b"\0") for i in range(16)])
    yield "sixteen distinct keys"
    payload = b"k"*79 + b"\0" + b"v"*1024
    assert run(fixture(1, 1, 2, body, chunk(b"tEXt", payload)), "metadata") == records([(b"tEXt", payload)])
    yield "keyword and value limits"
    for head, tail, error in [
        (phys*2, b"", "phys.order 54"), (b"", phys, f"phys.order {len(base)-12}"),
        (chunk(b"pHYs", density[:-1]), b"", "phys.size 33"),
        (chunk(b"pHYs", density[:-1]+b"\2"), b"", "phys.unit 49"),
        (text*2, b"", f"text.duplicate {33+len(text)}"),
        (before+text, b"", f"text.count {33+len(before)}"),
        (text, chunk(b"TEST"), f"chunk.critical {len(base)+len(text)-12}"),
        (chunk(b"iTXt"), b"", "text.encoding 33")]:
        run(fixture(1, 1, 2, body, head, tail), "metadata", error=error)
        yield error
    for payload, why in [(b"", "keyword"), (b"two  spaces\0", "keyword"),
                         (b"a"*80+b"\0", "keyword"), (b"k\0v\0", "value"),
                         (b"k\0"+b"v"*1025, "value")]:
        run(fixture(1, 1, 2, body, chunk(b"tEXt", payload)), "metadata", error=f"text.{why} 33")
        yield f"invalid text {why}"


def stage_command(run, directory, root=HERE, threads=1):
    grants = [item for g in GRANTS + [f"root={directory}", f"threads={threads}"] for item in ["--grant", g]]
    ir = compile_ir(run.compiler, root, "stage.vva", grants)
    if run.engine == "native":
        exe = ir.with_suffix(".stage.elf")
        subprocess.run([run.compiler, "build", ir, "--no-store", "-o", exe, *grants],
                       check=True, timeout=100)
        return [exe]
    return [run.compiler, "run", ir, "--engine", run.engine, *grants, "--"]


def staged(cmd, args, png, error=None):
    proc = subprocess.run([*cmd, *map(str, args)], input=png, capture_output=True, timeout=120)
    if error:
        assert (proc.returncode, proc.stdout, proc.stderr) == (1, b"", (error+"\n").encode()), proc
    else:
        assert (proc.returncode, proc.stderr) == (0, b""), proc
    return proc.stdout


def spool(run):
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        root = Path(tmp).resolve()
        work = root/"work"
        work.mkdir()
        cmd = stage_command(run, work)
        raw = bytes(i % 251 for i in range(129*4*9))
        filtered = force(raw, 129*4, 4, [0]*9)
        png = source(129, 9, 6, 8, filtered)
        size = 57 + len(stored(filtered))
        limits = [12, size, size]
        result = staged(cmd, limits, png)
        verify(result, 129, 9, "RGBA", raw, filtered)
        assert len(result) == size and not list(work.iterdir())
        yield "two output reads at exact staging budgets"
        for i, name in enumerate(["rows", "encoded", "space"]):
            small = limits[:]
            small[i] -= 1
            staged(cmd, small, png, f"stage.{name} {limits[i]}")
            assert not list(work.iterdir())
            yield f"staging {name} one short"
        staged(cmd, limits, png[:-1]+bytes([png[-1]^1]), f"chunk.crc {len(png)-4}")
        assert not list(work.iterdir())
        yield "late input CRC before staging"
        path = work/"stream.part"
        path.write_bytes(b"previous")
        staged(cmd, limits, png, "stage.create 0")
        assert path.read_bytes() == b"previous"
        path.unlink()
        yield "exclusive scratch creation"
        # Make the actual write one byte shorter, preserving the comparison.
        for path in HERE.glob("*.vva"):
            (root/path.name).write_bytes(path.read_bytes())
        path = root/"spool.vva"
        text = path.read_text()
        assert text.count("file.write(data)") == 1
        path.write_text(text.replace("file.write(data)", "file.write(&data[..data.len()-1])"))
        staged(stage_command(run, work, root), limits, png, f"stage.short {size-1}")
        assert not list(work.iterdir())
        yield "short file write cleans staging"
        with open("/dev/full", "wb") as full:
            proc = subprocess.run([*cmd, *map(str, limits)], input=png, stdout=full,
                                  stderr=subprocess.PIPE, timeout=120)
        assert proc.returncode and b"R0007" in proc.stderr and b"ENOSPC" in proc.stderr, proc
        assert not list(work.iterdir())
        yield "stdout failure after publication begins"


def export_barrier(cmd, work, jobs, interrupt, selection=()):
    import fcntl
    import signal
    import time
    children = []
    with (work/"gate").open("wb") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        try:
            for slot, png in jobs:
                child = subprocess.Popen([*cmd, "export", slot, "131", "270336", "270336", *selection],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE, start_new_session=True)
                children.append(child)
                child.stdin.write(png)
                child.stdin.close()
                child.stdin = None
            until = time.monotonic() + 90
            for (slot, _), child in zip(jobs, children):
                marker = work/(slot+".part.ready")
                while not marker.exists():
                    if child.poll() is not None:
                        raise AssertionError(child.communicate(timeout=5))
                    if time.monotonic() > until:
                        raise TimeoutError(marker)
                    time.sleep(.025)
                marker.unlink()
            for (slot, _), child in zip(jobs, children):
                if interrupt is True or interrupt == slot:
                    os.killpg(child.pid, signal.SIGKILL)
                    assert child.wait(timeout=10) == -signal.SIGKILL
            if interrupt is True:
                return []
            assert not (work/"image.png").exists()
            fcntl.flock(gate, fcntl.LOCK_UN)
            outcome = []
            for child in children:
                stdout, stderr = child.communicate(timeout=60)
                outcome.append((child.returncode, stdout, stderr))
            return outcome
        finally:
            for child in children:
                if child.poll() is None:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait(timeout=10)


def atomic(run):
    raw = [bytes([v, 100, 222])*6 for v in [10, 20]]
    images = [source(3, 2, 2, 8, force(data, 9, 3, [4, 3])) for data in raw]
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        root = Path(tmp).resolve()
        work = root/"work"
        work.mkdir()
        clean = stage_command(run, work)
        args = ["export", "b", 131, 270336, 270336]
        dest = work/"image.png"
        barrier = '''root.create_private(&format!("{}.ready", name)).unwrap();
    root.open_regular("gate").unwrap().lock_wait().unwrap();
    '''
        def edit(old, new):
            for path in HERE.glob("*.vva"):
                (root/path.name).write_bytes(path.read_bytes())
            path = root/"spool.vva"
            text = path.read_text()
            assert text.count(old) == 1
            path.write_text(text.replace(old, new))
            return stage_command(run, work, root)

        rename = 'if let Err(errno) = root.rename_new(name, "image.png")'
        before = edit(rename, barrier+rename)
        answers = export_barrier(before, work, [("a", images[0]), ("b", images[1])], False)
        good, lost = (0, b"", b""), (1, b"", b"export.rename 17\n")
        assert sorted(answers) == [good, lost], answers
        winner = dest.read_bytes()
        assert pillow(winner, "RGB") == raw[answers.index(good)]
        assert not list(work.glob("*.part"))
        staged(clean, args, images[1-answers.index(good)], "export.rename 17")
        assert dest.read_bytes() == winner
        yield "two ready writers and fresh no-replace retry"
        dest.unlink()
        export_barrier(before, work, [("a", images[0])], True)
        assert not dest.exists() and (work/"a.part").is_file()
        assert staged(clean, args, images[1]) == b""
        new = dest.read_bytes()
        assert pillow(new, "RGB") == raw[1]
        (work/"a.part").unlink()
        dest.unlink()
        yield "interrupt before rename and restart on second slot"
        sync = "if root.sync().is_err()"
        after = edit(sync, barrier+sync)
        export_barrier(after, work, [("a", images[0])], True)
        old = dest.read_bytes()
        assert pillow(old, "RGB") == raw[0]
        staged(clean, args, images[1], "export.rename 17")
        assert dest.read_bytes() == old
        dest.unlink()
        yield "interrupt after rename and keep complete winner"
        file_fail = edit("if file.sync().is_err()", "if true")
        staged(file_fail, args, images[1], f"stage.sync {len(new)}")
        assert not dest.exists() and not list(work.glob("*.part"))
        yield "file sync failure leaves no export"
        dir_fail = edit(sync, "if true")
        staged(dir_fail, args, images[0], f"export.uncertain {len(old)}")
        assert dest.read_bytes() == old
        yield "directory sync failure reports visible but uncertain"
        # A new mount drops unsynced bytes. After file sync only the rename
        # can be lost. Restart against each permitted destination state.
        for file_synced, renamed, dir_synced in [(False, False, False), (True, False, False),
                                                 (True, True, False), (True, True, True)]:
            stable = old if file_synced else b""
            for keep in ([False, True] if renamed and not dir_synced else [dir_synced]):
                dest.unlink(missing_ok=True)
                leftover = work/"a.part"
                if keep:
                    dest.write_bytes(stable)
                else:
                    # The private name may survive without the rename. Model
                    # lost file data before sync, retained bytes afterwards.
                    leftover.write_bytes(stable)
                staged(clean, args, images[1], "export.rename 17" if keep else None)
                assert dest.read_bytes() == (old if keep else new)
                assert pillow(dest.read_bytes(), "RGB") == raw[0 if keep else 1]
                if not keep:
                    assert leftover.read_bytes() == stable
                    leftover.unlink()
                yield f"modeled restart {file_synced=} {renamed=} {dir_synced=} {keep=}"


def bundles(run):
    gray = wide_gray(13, 7, 2)[0]
    word = source(1, 1, 6, 16, b"\0"+struct.pack(">4H", 65535, 0x807f, 1, 0))
    parts = [indexed_fixture()[0], gray, word]
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        root = Path(tmp).resolve()
        export = subprocess.run(["git", "archive", MILL, "examples/programs/buildmill",
                                 "LICENSE", "NOTICE"], capture_output=True, check=True, timeout=30)
        subprocess.run(["tar", "-x", "-C", root], input=export.stdout, check=True, timeout=30)
        src = root/"src"
        work = root/"work"
        src.mkdir()
        work.mkdir()
        for name, data in zip(["index", "gray", "word"], parts):
            (src/name).write_bytes(data)
        peer = root/"examples/programs/buildmill/main.vva"
        cmd = [run.compiler, "run", peer, "--engine", run.engine, "--grant", f"src={src}",
               "--grant", f"work={work}", "--grant", "input", "--grant", "out"]
        proc = subprocess.run(cmd, input=b"build png\npng mixed archive - index gray word\n",
                              capture_output=True, timeout=100, check=True)
        assert proc.stdout == b"run png cold\ngeneration 1\n"
        blob = (work/"files1/mixed").read_bytes()
        assert mill_members(blob) == parts
        result = run(blob, "bundle", 2, 0)
        new = mill_members(result)
        assert len(new) == 3 and new[1] == parts[1]
        for i in (0, 2):
            assert new[i] != parts[i] and new[i] == run(parts[i], "compress")
        assert run(blob, "archive") == run(result, "archive")
        assert pillow(new[0], "RGBA") == indexed_fixture()[1]
        assert stream_bytes(new[2])[2] == b"\0"+struct.pack(">4H", 65535, 0x807f, 1, 0)
        yield "real mixed Build Mill selection 2,0"
        for selection in [(0,), (2,)]:
            run(blob[:-1]+bytes([blob[-1]^1]), "bundle", *selection,
                error=f"chunk.crc {len(word)-4}")
            yield f"bad last member {selection}"
        for seq in [(0, 0), (3,)]:
            run(blob, "bundle", *seq, error=f"archive.selection {seq[-1]}")
            yield f"bad selection {seq}"
        run(blob[:-1], "bundle", 0, error=f"archive.payload {len(blob)-len(word)}")
        yield "short final member"


def compressed_text(run):
    body = [zlib.compress(b"\0abc")]
    def picture(payload):
        return fixture(1, 1, 2, body, chunk(b"zTXt", payload))

    for value in (b"", b"caf\xe9", b"a"*1024):
        stream = zlib.compress(value)
        png = picture(b"Title\0\0"+stream)
        assert run(png, "metadata") == records([(b"tEXt", b"Title\0"+inflate_exact(stream))])
        with Image.open(io.BytesIO(png)) as im:
            im.load()
            assert im.text["Title"].encode("latin1") == value
        yield f"bounded zTXt {len(value)}"
    good = zlib.compress(b"message")
    for payload, error in [(b"k\0", "text.method 33"), (b"k\0\1"+good, "text.method 33"),
                           (b"k\0\0"+zlib.compress(b"x"*1025), "text.excess 1024"),
                           (b"k\0\0"+zlib.compress(b"x\0x"), "text.value 33"),
                           (b"k\0\0"+bytes(2049), "text.compressed 33"),
                           (b"k\0\0"+good[:-1]+bytes([good[-1]^1]), f"zlib.adler {len(good)-4}"),
                           (b"k\0\0"+good+b"!", f"deflate.trailing {len(good)-4}")]:
        run(picture(payload), "metadata", error=error)
        yield error
    head = chunk(b"tEXt", b"k\0other")
    png = fixture(1, 1, 2, body, head+chunk(b"zTXt", b"k\0\0"+good))
    run(png, "metadata", error=f"text.duplicate {33+len(head)}")
    yield "duplicate keyword across text encodings"


def fragmented_regions(run):
    read = Runner(run.engine, entry="stream.vva")
    png, raw = wide_gray(137, 6, 2)
    ihdr, stream, filtered = stream_bytes(png)
    expected = b"".join(raw[y*137+7:y*137+12] for y in range(1, 6))
    for amount, maximum in [(1, 1), (3, 7), (13, 2), (len(stream)-2, 4096)]:
        pieces = [stream[i:i+amount] for i in range(0, len(stream), amount)]
        pieces.insert(1, b"")
        data = SIGNATURE+chunk(b"IHDR", ihdr)+b"".join(chunk(b"IDAT", p) for p in pieces)+chunk(b"IEND")
        assert stream_bytes(data)[2] == filtered
        assert read(data, "crop", 7, 1, 5, 5, maximum) == expected
        yield f"same interlaced region {amount=} {maximum=}"
    for n in (0, 4097):
        read(png, "crop", 7, 1, 5, 5, n, error=f"read.size {n}")
        yield f"bounded region read {n}"
    corrupt = data[:-13]+bytes([data[-13]^1])+data[-12:]
    read(corrupt, "crop", 7, 1, 5, 5, 1, error=f"chunk.crc {len(data)-16}")
    yield "last fragmented IDAT CRC"


def staged_regions(run):
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        work = Path(tmp).resolve()
        cmd = stage_command(run, work)
        dest = work/"image.png"
        png, gray = wide_gray(129, 9, 2)
        samples = b"".join(gray[y*129+117:y*129+120] for y in range(7, 9))
        rows = force(samples, 3, 1, [0, 0])
        expected = SIGNATURE + header(3, 2, 0) + chunk(b"IDAT", stored(rows)) + chunk(b"IEND")
        n = len(expected)
        args = [5, n, n, "crop", 117, 7, 3, 2]
        assert staged(cmd, args, png) == expected
        assert not list(work.iterdir())
        yield "two rows from a nine-row interlaced image at exact file limits"
        export = ["export", "a"]
        staged(cmd, [*export, 4, *args[1:]], png, "stage.rows 5")
        staged(cmd, [*export, *args[:-1], 3], png, "crop.y 3")
        assert not list(work.iterdir())
        yield "export rejects insufficient retained rows and invalid crop"
        staged(cmd, export+args, png[:-1]+bytes([png[-1]^1]), f"chunk.crc {len(png)-4}")
        bad = source(1, 2, 0, 8, b"\0a\5b")
        staged(cmd, [*export, 4, n, n, "crop", 0, 0, 1, 1], bad, "row.filter 2")
        assert not list(work.iterdir())
        yield "late CRC or bad predictor outside crop leaves no file"
        assert staged(cmd, export+args, png) == b""
        assert dest.read_bytes() == expected and pillow(dest.read_bytes(), "L") == samples
        other = ["export", "b", *args[:4], 0, 0, 3, 2]
        staged(cmd, other, png, "export.rename 17")
        assert dest.read_bytes() == expected and list(work.iterdir()) == [dest]
        yield "atomic gray8 crop survives a second selection"
        raw = struct.pack(">8H", 0, 1, 255, 65535, 0xabcd, 32768, 5, 77)
        word = source(2, 1, 6, 16, force(raw, 16, 8, [1]))
        result = staged(cmd, [4, 128, 128, "crop", 1, 0, 1, 1], word)
        verify_samples(result, 1, 1, 4, 16, raw[8:], plain=True)
        yield "staged crop preserves both halves of RGBA16"


def account(expected, seen):
    if expected != seen:
        raise AssertionError((expected - seen, seen - expected))


RGB = bytes([95, 11, 22, 0, 1, 255, 5, 9, 3])
ALPHA = b"\0\x74"


def indexed_input(w, h, values, alpha=ALPHA, depth=2):
    rows, _ = adam_rows(w, h, depth, 1, [bytes([i]) for i in values])
    colors = chunk(b"PLTE", RGB) + (chunk(b"tRNS", alpha) if alpha else b"")
    return source(w, h, 3, depth, rows, colors, 1, True)


def live_palette(run):
    read = Runner(run.engine, entry="stream.vva")
    values = [i % 3 for i in range(35)]
    crop = ["crop", 1, 1, 4, 2]
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        work = Path(tmp).resolve()
        cmd = stage_command(run, work)
        args = ["export", "a", 5, 128, 128, *crop]
        for alpha in [ALPHA, b""]:
            png = indexed_input(7, 5, values, alpha)
            raw = pillow(png, "RGBA")
            samples = raw[32:48] + raw[60:76]
            assert read(png, *crop, 1) == samples
            assert RGB[:3] + (b"\0" if alpha else b"\xff") in samples
            assert staged(cmd, args, png) == b""
            dest = work/"image.png"
            verify(dest.read_bytes(), 4, 2, "RGBA", samples, force(samples, 16, 4, [0, 0]))
            dest.unlink()
            yield "alpha" if alpha else "opaque"
        for i, label in [(13, "column"), (34, "row")]:
            invalid = values[:]
            invalid[i] = 3
            staged(cmd, args, indexed_input(7, 5, invalid), f"palette.index {i}")
            assert not list(work.iterdir())
            yield label
        for bad, reason, label in [
                (source(1, 1, 3, 1, b"\0\0"), "plte.missing 33", "missing"),
                (source(1, 1, 3, 1, b"\0\0", chunk(b"PLTE", RGB)), "plte.depth 33", "depth"),
                (png+b"!", f"iend.trailing {len(png)}", "trailer")]:
            staged(cmd, args, bad, reason)
            assert not list(work.iterdir())
            yield label


@contextmanager
def stage_fixture(run, edit=None):
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        root = Path(tmp).resolve()
        work = root/"work"
        work.mkdir()
        if edit:
            for path in HERE.glob("*.vva"):
                (root/path.name).write_bytes(path.read_bytes())
            filename, old, new = edit
            path = root/filename
            text = path.read_text()
            assert text.count(old) == 1
            path.write_text(text.replace(old, new))
        yield stage_command(run, work, root if edit else HERE), work


def pair_input():
    samples = b"abcdefghijklmnopqrst"
    rows = force(samples, 5, 1, [1, 2, 4, 3])
    good = source(5, 4, 0, 8, rows)
    bad = source(5, 4, 0, 8, rows[:18]+b"\5"+rows[19:])
    answer = samples[8:10] + samples[13:15] + samples[:2]
    encoded = SIGNATURE + header(2, 3, 0) + chunk(b"IDAT", stored(force(answer, 2, 1, [0]*3))) + chunk(b"IEND")
    args = ["export", "a", 6, len(encoded), len(encoded), "crop", 3, 1, 2, 2, 0, 0, 2, 1]
    return args, good, bad, encoded


def pair_oracle(cmd, work, args, png, expected, error=None):
    proc = subprocess.run([*cmd, *map(str, args)], input=png, capture_output=True, timeout=120)
    files = {p.name: p.read_bytes() for p in work.iterdir()}
    actual = (proc.returncode, proc.stdout, proc.stderr, files)
    want = (1, b"", (error+"\n").encode(), {}) if error else (0, b"", b"", {"image.png": expected})
    assert actual == want, (actual, want)


def two_crops(run):
    args, good, bad, expected = pair_input()
    with stage_fixture(run) as (cmd, work):
        pair_oracle(cmd, work, args, good, expected)
        dest = work/"image.png"
        assert pillow(dest.read_bytes(), "L") == b"ijnoab"
        dest.unlink()
        yield "exact"
        for i, label in enumerate(["rows", "encoded", "space"], 2):
            short = args[:]
            short[i] -= 1
            pair_oracle(cmd, work, short, good, expected, f"stage.{label} {args[i]}")
            yield label
        pair_oracle(cmd, work, args[:-4]+[2, 2, 2, 1], good, expected, "crop.overlap 8")
        yield "overlap"
        pair_oracle(cmd, work, args[:-2]+[1, 1], good, expected, "crop.width 1")
        yield "width"
        pair_oracle(cmd, work, args, bad, expected, "row.filter 18")
        yield "bad-row"
        damaged = good[:-1] + bytes([good[-1]^1])
        pair_oracle(cmd, work, args, damaged, expected, f"chunk.crc {len(good)-4}")
        yield "trailer"
        dest.write_bytes(b"old")
        staged(cmd, args, good, "export.rename 17")
        assert dest.read_bytes() == b"old" and list(work.iterdir()) == [dest]
        yield "occupied"


def tail_control(run):
    args, good, bad, expected = pair_input()
    # Omit row checks and restoration after the last selected scanline.
    anchor = "let offset = self.written - pass.start;"
    edit = ("window.vva", anchor, anchor + """
        if offset >= (self.areas[0].y + self.areas[0].height) * (pass.layout.row + 1) {
            self.written += 1;
            return Ok(());
        }""")
    with stage_fixture(run, edit) as (cmd, work):
        pair_oracle(cmd, work, args, good, expected)
        (work/"image.png").unlink()
        yield "twin"
        try:
            pair_oracle(cmd, work, args, bad, expected, "row.filter 18")
        except AssertionError as exc:
            assert exc.args == (((0, b"", b"", {"image.png": expected}),
                                 (1, b"", b"row.filter 18\n", {})),), exc
            yield "published-invalid"
        else:
            raise AssertionError("missed unchecked tail")


def borrowed_samples(run):
    values = [i % 3 for i in range(27)]
    with stage_fixture(run) as (cmd, work):
        for depth, label in [(2, "two"), (4, "four"), (8, "eight")]:
            png = indexed_input(9, 3, values, depth=depth)
            raw = pillow(png, "RGBA")
            answer = raw[4:20] + raw[56:72]
            data = staged(cmd, [5, 102, 102, "crop", 1, 0, 4, 1, 5, 1, 4, 1], png)
            verify(data, 4, 2, "RGBA", answer, force(answer, 16, 4, [0, 0]))
            assert not list(work.iterdir())
            yield label


def issuer_control(run):
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        root = Path(tmp)
        for path in HERE.glob("*.vva"):
            (root/path.name).write_bytes(path.read_bytes())
        path = root/"encode.vva"
        original = path.read_text()
        assert original.count("hole.fill(out, Be(size));") == 1
        text = original.replace("hole.fill(out,", "let mut other = Draft::new();\n    hole.fill(&mut other,")
        path.write_text(text)
        proc = subprocess.run([run.compiler, "check", root/"stage.vva"],
                              capture_output=True, text=True, timeout=55)
        line = text[:text.index("hole.fill(")].count("\n")+1
        assert proc.returncode and f"encode.vva:{line}:5: E_BRAND foreign arena handle" in proc.stderr, proc
        yield "foreign"


def common_budget(run):
    args, good, _, expected = pair_input()
    with stage_fixture(run) as (cmd, work):
        for limit, label in [(8, "empty"), (len(expected)-1, "overflow"), (len(expected), "exact")]:
            args[3] = limit
            why = None if limit == len(expected) else f"stage.encoded {len(expected)}"
            pair_oracle(cmd, work, args, good, expected, why)
            yield label
    pin = "dc77774c968d35aba175f7cec28a14cb5dccde5a"
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        root = Path(tmp).resolve()
        peer = root/"examples/programs/buildmill"
        tape = subprocess.check_output(["git", "archive", pin, "examples/programs/buildmill",
                                        "LICENSE", "NOTICE"], timeout=30)
        subprocess.run(["tar", "-x", "-C", root], input=tape, check=True, timeout=30)
        for name in ["budget.vva", "mill_budget.vva"]:
            with (peer/name).open("xb") as dest:
                dest.write((HERE/name).read_bytes())
            assert (peer/name).read_bytes() == (HERE/name).read_bytes()
        answer = bytearray()
        for limit in range(6):
            data, count = b"", 0
            for item in [b"", b"ab", b"cde"]:
                fits = len(data+item) <= limit
                if fits:
                    data += item
                    count += 1
                answer.extend([fits, len(data), count])
            answer.extend(data)
        got = subprocess.check_output([run.compiler, "run", peer/"mill_budget.vva",
                                       "--engine", run.engine, "--grant", "out"], timeout=90)
        assert got == answer, got
        yield "peer"


def adaptive_oracle(data, pitch, stride, boundary):
    rows = bytearray()
    previous = b""
    weight = 0
    for at in range(0, len(data), pitch):
        if at == boundary*pitch:
            previous, weight = b"", 0
        row = data[at:at+pitch]
        choices = [residuals(row, previous, stride, k) for k in range(3 if previous else 2)]
        costs = [sum(min(v, 256-v) for v in c[1:]) for c in choices]
        if previous:
            costs[2] += weight // 8
        rows.extend(choices[costs.index(min(costs))])
        previous = row
        weight = costs[0]
    return bytes(rows)


def adaptive_rows(run):
    with stage_fixture(run) as (cmd, work):
        for label, raw, kinds in [
                ("reset", b"ab"*4, [1, 2, 1, 2]),
                ("tie", bytes(8), [0]*4),
                ("weight", bytes([80, 80, 55, 55]*2), [1, 1, 1, 1])]:
            rows = adaptive_oracle(raw, 2, 1, 2)
            assert list(rows[::3]) == kinds, rows
            png = source(2, 4, 0, 8, force(raw, 2, 1, [0, 1, 2, 3]))
            result = staged(cmd, [7, 80, 80, "adaptive", 0, 0, 2, 2, 0, 2, 2, 2], png)
            assert result == SIGNATURE + header(2, 4, 0) + chunk(b"IDAT", stored(rows)) + chunk(b"IEND")
            assert pillow(result, "L") == raw
            yield label


def resumed_samples(run):
    read = Runner(run.engine, entry="stream.vva")
    for depth, label in [(1, "one"), (2, "two"), (4, "four")]:
        values = [(i*3 + i//4) % (1 << depth) for i in range(17)]
        png = source(17, 1, 0, depth, b"\0" + pack_row(values, depth))
        start = 8//depth-2
        expected = bytes(x*(255//((1 << depth)-1)) for x in values[start:start+7])
        assert read(png, "crop", start, 0, 7, 1, 1) == expected
        yield label


def file_offsets(run):
    read = Runner(run.engine, entry="stream.vva")
    args = ["locate", 1, 0, 1, 1, 1]
    png = source(2, 1, 0, 8, b"\0ab", cuts=True)
    assert read(png, *args) == b"b"
    yield "valid"
    for pos, label in [(41+1, "idat"), (len(png)-4, "iend")]:
        corrupt = png[:pos] + bytes([png[pos]^1]) + png[pos+1:]
        read(corrupt, *args, error=f"chunk.crc {pos}")
        yield label
    short = source(2, 1, 0, 8, b"\0a", cuts=True)
    assert inflate_exact(b"".join(d for _, t, d in unpack(short) if t == b"IDAT")) == b"\0a"
    read(short, *args, error=f"rows.short {len(short)-16}")
    yield "short"


def observe_tasks(cmd, args, png, expected):
    import time
    peak = 0
    for _ in range(5):
        with tempfile.TemporaryFile(dir=BUILD) as src, tempfile.TemporaryFile(dir=BUILD) as out:
            src.write(png)
            src.seek(0)
            with subprocess.Popen([*cmd, *map(str, args)], stdin=src, stdout=out,
                                  stderr=subprocess.PIPE) as child:
                try:
                    tasks = Path(f"/proc/{child.pid}/task")
                    deadline = time.monotonic()+30
                    while child.poll() is None:
                        if time.monotonic() > deadline:
                            raise TimeoutError("native filter bands")
                        try:
                            peak = max(peak, len(os.listdir(tasks)))
                        except FileNotFoundError:
                            break
                        if peak > 1:
                            break
                    _, err = child.communicate(timeout=30)
                    out.seek(0)
                    assert (child.returncode, err, out.read()) == (0, b"", expected)
                finally:
                    if child.poll() is None:
                        child.kill()
                        child.wait(timeout=10)
            if peak > 1:
                print("native band child", child.pid, "tasks", peak, flush=True)
                return
    raise AssertionError(("second native task not observed", peak))


def shared_rows(run):
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        work = Path(tmp).resolve()
        for grant in [1, 2]:
            cmd = stage_command(run, work, threads=grant)
            sizes = [(65, 9)]
            if run.engine == "native":
                sizes.append((256, 95))
            for w, h in sizes:
                row = bytes((i*83+17) % 256 for i in range(w))
                pixels = row*h
                png = source(w, h, 0, 8, force(pixels, w, 1, [0]+[2]*(h-1)))
                args = [h+3, 270336, 270336, "adaptive", 0, 0, w, h]
                rows = adaptive_oracle(pixels, w, 1, h)
                assert rows[(w+1)*(h//2)] == 2
                expected = SIGNATURE + header(w, h, 0) + chunk(b"IDAT", stored(rows)) + chunk(b"IEND")
                assert pillow(expected, "L") == pixels
                if grant == 2 and h == 95:
                    observe_tasks(cmd, args, png, expected)
                else:
                    assert staged(cmd, args, png) == expected
                assert not list(work.iterdir())
            yield "serial" if grant == 1 else "parallel"


def reject_edit(run, filename, old, new, reason, entry="stage.vva"):
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        root = Path(tmp)
        for path in HERE.glob("*.vva"):
            (root/path.name).write_bytes(path.read_bytes())
        path = root/filename
        text = path.read_text()
        assert text.count(old) == 1
        path.write_text(text.replace(old, new))
        proc = subprocess.run([run.compiler, "check", root/entry],
                              capture_output=True, text=True, timeout=60)
        assert proc.returncode and reason in proc.stderr.splitlines()[0], proc


def overlap_control(run):
    reject_edit(run, "adaptive.vva", "layout, split, bottom", "layout, split, top",
                "adaptive.vva:53:38: E_BORROW top.* conflicts with exclusive borrow")
    yield "refused"


def sealed_crop(run):
    args, good, bad, expected = pair_input()
    with stage_fixture(run) as (cmd, work):
        pair_oracle(cmd, work, args, bad, expected, "row.filter 18")
        yield "row"
        pair_oracle(cmd, work, args, good[:-12], expected, f"iend.missing {len(good)-12}")
        yield "iend"
        pair_oracle(cmd, work, args, good, expected)
        yield "valid"


def seal_control(run):
    # The free function in the very same module may not issue the proof.
    reject_edit(run, "validation.vva", "Validated::finish(cursor, output)",
                "let mut draft = output;\n    inflate::read(cursor, &mut draft)?;\n"
                "    Ok(Validated { pixels: draft.pixels })",
                "validation.vva:43:8: E_SEAL only the defining unit may access a sealed "
                "representation through a declared member of validation::Validated in validation::check")
    yield "provisional"


def sample_end(run):
    read = Runner(run.engine, entry="stream.vva")
    png = source(8, 1, 0, 1, b"\0\1")
    assert read(png, "crop", 7, 0, 1, 1) == b"\xff"
    yield "last"
    read(png, "crop", 7, 0, 2, 1, error="crop.x 2")
    yield "outside"


def clauses(run):
    function = (HERE/"bounds.vva").read_text()
    rounded = function.replace("    left + width\n", "    (left + width) / 8 * 8\n")
    assert rounded != function
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        path = Path(tmp)/"contract.vva"
        for body, left, width, reason, label in [
                (function, 7, 1, "", "exact"),
                (function, 7, 2, "1: R0009 precondition failed", "pre"),
                (rounded, 6, 1, "2: R0010 postcondition failed", "post")]:
            path.write_text(body + f"pub fn probe() -> usize {{ end({left}, {width}, 8) }}\n")
            p = subprocess.run([run.compiler, "run", path, "--engine", run.engine],
                               capture_output=True, text=True, timeout=60)
            if reason:
                assert p.returncode and not p.stdout and p.stderr.strip().endswith(
                    f"contract.vva:{reason}"), p
            else:
                assert (p.returncode, p.stdout, p.stderr) == (0, "8\n", ""), p
            yield label


def sparse_indices(run):
    with stage_fixture(run) as (cmd, work):
        for w, h, x, y, width, height, label in [
                (3, 11, 1, 1, 1, 9, "vertical"), (11, 1, 2, 0, 7, 1, "horizontal"),
                (3, 3, 0, 1, 2, 2, "tiny")]:
            values = [(i+i//w) % 3 for i in range(w*h)]
            alpha = ALPHA + b"\xff"
            png = indexed_input(w, h, values, alpha)
            indices = bytes(values[j*w+i] for j in range(y, y+height) for i in range(x, x+width))
            by_pass = {}
            for j in range(height):
                for i in range(width):
                    by_pass.setdefault(TILE[j%8][i%8], {}).setdefault(j, []).append(indices[j*width+i])
            assert len(by_pass) < 7
            rows = bytearray()
            for _, lines in sorted(by_pass.items()):
                for line in lines.values():
                    rows.append(0)
                    rows.extend(pack_row(line+[0]*(-len(line)%4), 2))
            ihdr = struct.pack(">IIBBBBB", width, height, 2, 3, 0, 0, 1)
            expected = (SIGNATURE + chunk(b"IHDR", ihdr) + chunk(b"PLTE", RGB) +
                        chunk(b"tRNS", alpha) + chunk(b"IDAT", stored(rows)) + chunk(b"IEND"))
            size = len(expected)
            args = ["export", "a", height+3, size, size, "indices", x, y, width, height]
            pair_oracle(cmd, work, args, png, expected)
            dest = work/"image.png"
            with Image.open(dest) as image:
                assert image.mode == "P" and image.tobytes() == indices
                assert image.info["transparency"] == alpha
            dest.unlink()
            yield label
        args[4] -= 1
        pair_oracle(cmd, work, args, png, expected, f"stage.space {size}")
        yield "short"
        pair_oracle(cmd, work, args, source(3, 3, 0, 8, bytes(12)), expected, "indices.color 25")
        yield "color"


def race_recovery(run):
    import signal
    anchor = 'if let Err(errno) = root.rename_new(name, "image.png")'
    barrier = '''root.create_private(&format!("{}.ready", name)).unwrap();
    root.open_regular("gate").unwrap().lock_wait().unwrap();
    '''
    selection = ["crop", "1", "0", "2", "1"]
    images, answers = [], []
    for raw in [b"abcd", b"wxyz"]:
        images.append(source(4, 1, 0, 8, b"\0"+raw))
        answers.append(SIGNATURE + header(2, 1, 0) + chunk(b"IDAT", stored(b"\0"+raw[1:3])) + chunk(b"IEND"))
    with stage_fixture(run, ("spool.vva", anchor, barrier+anchor)) as (cmd, work):
        results = export_barrier(cmd, work, list(zip("ab", images)), "a", selection)
        assert results == [(-signal.SIGKILL, b"", b""), (0, b"", b"")], results
        dest, part = work/"image.png", work/"a.part"
        assert dest.read_bytes() == answers[1] and part.read_bytes() == answers[0]
        assert not (work/"b.part").exists()
        yield "killed"
        clean = stage_command(run, work)
        args = ["export", "a", 4, 80, 80, *selection]
        staged(clean, args, images[0], "stage.create 0")
        assert part.read_bytes() == answers[0] and dest.read_bytes() == answers[1]
        yield "blocked"
        for _ in range(2):
            assert staged(clean, ["cleanup", "a"], b"") == b""
            assert not part.exists() and dest.read_bytes() == answers[1]
        yield "cleanup"
        staged(clean, args, images[0], "export.rename 17")
        assert not part.exists() and dest.read_bytes() == answers[1]
        yield "retry"
        staged(clean, ["cleanup", "image.png"], b"", "export.slot 1")
        assert dest.read_bytes() == answers[1]
        yield "foreign"


def slot_names(run):
    args, good, _, expected = pair_input()
    with stage_fixture(run) as (cmd, work):
        args[1] = "b"
        pair_oracle(cmd, work, args, good, expected)
        yield "export"
        (work/"b.part").write_bytes(b"old")
        (work/"a.part").write_bytes(b"held")
        assert staged(cmd, ["cleanup", "b"], b"") == b""
        assert not (work/"b.part").exists() and (work/"a.part").read_bytes() == b"held"
        yield "cleanup"
        staged(cmd, ["cleanup", "image.png"], b"", "export.slot 1")
        assert (work/"image.png").read_bytes() == expected
        yield "invalid"


def forged_slot(run):
    start = "pub fn cleanup(root: &mut Directory, slot: Slot) -> Result<(), Error> {"
    reject_edit(run, "spool.vva", start, start + '\n    let slot = Slot { name: "image.png" };',
                "spool.vva:102:16: E_SEAL only the defining unit may access a sealed "
                "representation through a declared member of spool::Slot in spool::cleanup")
    yield "destination"


def retained_gray(run):
    with stage_fixture(run) as (cmd, work):
        for depth, label in [(1, "one"), (2, "two"), (4, "four")]:
            png, gray = wide_gray(19, 5, depth)
            crop = [3, 1, 7, 2, 11, 3, 7, 1]
            selected = gray[22:29] + gray[41:48] + gray[68:75]
            args = ["export", "b", 6, 150, 150, "packed", *crop]
            assert staged(cmd, args, png) == b""
            dest = work/"image.png"
            got = dest.read_bytes()
            with Image.open(dest) as image:
                assert image.convert("L").tobytes() == selected
            ihdr = struct.pack(">IIBBBBB", 7, 3, depth, 0, 0, 0, 1)
            rows = bytearray()
            for order in "1234567":
                for y in range(3):
                    line = [selected[y*7+x] // (255//((1 << depth)-1))
                            for x in range(7) if TILE[y][x] == order]
                    if line:
                        rows.append(0)
                        rows.extend(pack_row(line + [0]*(-len(line) % (8//depth)), depth))
            assert got == SIGNATURE + chunk(b"IHDR", ihdr) + chunk(b"IDAT", stored(rows)) + chunk(b"IEND")
            dest.unlink()
            yield label
        staged(cmd, args, source(19, 5, 0, 8, bytes(100)), "packed.format 24")
        assert not list(work.iterdir())
        yield "format"


def cleanup_sync(run):
    edit = ("spool.vva", "if let Err(errno) = root.sync()", "if let Some(errno) = Some(5usize)")
    with stage_fixture(run, edit) as (cmd, work):
        winner = work/"image.png"
        peer = work/"b.part"
        own = work/"a.part"
        winner.write_bytes(b"published")
        peer.write_bytes(b"busy")
        own.write_bytes(b"abandoned")
        staged(cmd, ["cleanup", "a"], b"", "cleanup.sync 5")
        assert not own.exists() and winner.read_bytes() == b"published" and peer.read_bytes() == b"busy"
        yield "uncertain"
        clean = stage_command(run, work)
        assert staged(clean, ["cleanup", "a"], b"") == b""
        assert not own.exists() and winner.read_bytes() == b"published" and peer.read_bytes() == b"busy"
        yield "retry"


def key_image(channels, depth):
    unit = max(1, depth // 8)
    low = {2: 1, 8: 91, 16: 0x1234}[depth]
    key = tuple(low + i for i in range(channels))
    other = (*key[:-1], key[-1] + 1)
    colors = [other, key, key, other, key, other, other, key, other]
    pixels = [b"".join(n.to_bytes(unit, "big") for n in color) for color in colors]
    rows, _ = adam_rows(3, 3, depth, channels, pixels)
    trns = chunk(b"tRNS", struct.pack(">" + "H"*channels, *key))
    png = source(3, 3, channels-1, depth, rows, trns, 1, True)
    expected = bytearray()
    for i in (1, 2, 4, 5):
        expected.extend(pixels[i] if depth >= 8 else bytes([colors[i][0]*85]))
        expected.extend((b"\0" if colors[i] == key else b"\xff") * unit)
    return png, bytes(expected)


def live_keys(run):
    read = Runner(run.engine, entry="stream.vva")
    crop = ["crop", 1, 0, 2, 2]
    with stage_fixture(run) as (cmd, work):
        for count, depth in [(1, 2), (1, 8), (1, 16), (3, 8), (3, 16)]:
            png, expected = key_image(count, depth)
            assert read(png, *crop, 1) == expected
            result = staged(cmd, [5, 256, 256, *crop], png)
            header, body, rows = stream_bytes(result)
            assert header == struct.pack(">IIBBBBB", 2, 2, max(8, depth), count+3, 0, 0, 0)
            pitch = len(expected)//2
            assert rows == b"\0"+expected[:pitch]+b"\0"+expected[pitch:]
            assert body == stored(rows) and not list(work.iterdir())
            with Image.open(io.BytesIO(result)) as image:
                high = expected[::2] if depth == 16 else expected
                rgba = high if count == 3 else b"".join(
                    bytes([v, v, v, a]) for v, a in zip(high[::2], high[1::2]))
                assert image.convert("RGBA").tobytes() == rgba
            yield ("gray" if count == 1 else "rgb") + str(depth)


def retry_exports(run):
    args = ["export", "a", 4, 256, 256, "crop", 0, 0, 1, 1]
    with stage_fixture(run) as (cmd, work):
        keyed, _ = key_image(1, 2)
        rgb, _ = key_image(3, 16)
        for label, png, why in [
                ("gray", source(1, 1, 0, 2, b"\0\0", chunk(b"tRNS", b"\0\4")), "trns.range 41"),
                ("rgb", source(1, 1, 2, 8, bytes(4), chunk(b"tRNS", bytes(4)+b"\1\0")), "trns.range 45"),
                ("packed", keyed, "packed.format 24"),
                ("trailer", rgb[:-1]+bytes([rgb[-1]^1]), f"chunk.crc {len(rgb)-4}")]:
            staged(cmd, args[:5]+["packed"]+args[6:] if label == "packed" else args, png, why)
            assert not list(work.iterdir())
            yield label

        values = [i % 3 for i in range(15)]
        png = indexed_input(5, 3, values)
        def check(data, box):
            assert [t for _, t, _ in unpack(data)] == [b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"]
            with Image.open(io.BytesIO(png)) as src, Image.open(io.BytesIO(data)) as dest:
                crop = src.crop(box)
                assert dest.mode == "P" and dest.size == crop.size
                assert dest.tobytes() == crop.tobytes()
                assert dest.convert("RGBA").tobytes() == crop.convert("RGBA").tobytes()
        first = work/"image.png"
        staged(cmd, [*args[:5], "indices", 0, 0, 1, 1], png)
        original, inode = first.read_bytes(), first.stat().st_ino
        check(original, (0, 0, 1, 1))
        yield "first"
        anchor = 'if let Err(errno) = root.rename_new(name, "image.png")'
        barrier = ('root.create_private(&format!("{}.ready", name)).unwrap();\n'
                   '    root.open_regular("gate").unwrap().lock_wait().unwrap();\n    ')
        selection = ["indices", "2", "1", "3", "2"]
        with stage_fixture(run, ("spool.vva", anchor, barrier+anchor)) as (paused, other):
            export_barrier(paused, other, [("b", png)], True, selection)
            pending = (other/"b.part").read_bytes()
            assert not (other/"image.png").exists()
            check(pending, (2, 1, 5, 3))
            yield "interrupted"
            with stage_fixture(run) as (retry, new):
                request = ["export", "b", 5, len(pending), len(pending), *selection]
                staged(retry, request, png[:-1]+bytes([png[-1]^1]), f"chunk.crc {len(png)-4}")
                assert not list(new.iterdir())
                yield "corrupt"
                staged(retry, request, png)
                assert (new/"image.png").read_bytes() == pending
                assert first.read_bytes() == original and first.stat().st_ino == inode
                assert (other/"b.part").read_bytes() == pending
                yield "retry"


PROBES = HERE / "probes"


def probe(run, entry, edits=(), refusal=None, grants=(), extra=()):
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        root = Path(tmp)
        for path in (*PROBES.glob("*.vva"), *extra):
            (root/path.name).write_bytes(path.read_bytes())
        for filename, old, new in edits:
            path = root/filename
            text = path.read_text()
            assert text.count(old) == 1, old
            path.write_text(text.replace(old, new))
        cmd = [run.compiler, "run", root/entry, "--engine", run.engine]
        for grant in grants:
            cmd.extend(["--grant", grant])
        result = subprocess.run(cmd, timeout=55, capture_output=True)
        if refusal:
            first = result.stderr.decode().splitlines()[0]
            print(first, flush=True)
            assert result.returncode == 1 and refusal in first, result
        else:
            assert (result.returncode, result.stderr) == (0, b""), result
        return result.stdout


def ranges(run):
    name = "ranges.vva"
    probe(run, name)
    yield "loop"
    body = (PROBES/name).read_text().split(" {\n", 1)[1].split("\n}", 1)[0]
    nested = """    plan.iter().map(|pass| {
        pass.starts.iter().map(|i| &data[*i..*i + pass.pitch]).collect::<Vec<&[u8]>>()
    }).collect()"""
    probe(run, name, [(name, body, nested)], "E_BORROW returned view differs")
    yield "nested"
    probe(run, name, [(name, ".collect()", ".collect::<Vec<&'a [u8]>>()")],
          "E_UNSUPPORTED explicit named-region")
    yield "named"
    probe(run, name, [(name, "select(&data, &plan)", "let local = data; select(&local, &plan)")],
          "E_BORROW local conflicts with shared borrow")
    yield "escape"


def sealed_rows(run):
    probe(run, "select.vva")
    yield "concrete"
    probe(run, "select.vva", [("select.vva", "let pick = move |i: usize| view::slice(data, i);",
          "let pick: Box<dyn Fn(usize) -> Result<&'static [u8], usize>> = "
          "Box::new(move |i: usize| view::slice(data, i));")], "E_UNSUPPORTED static lifetime constraint")
    yield "erased"
    probe(run, "select.vva", [("select.vva", "view::slice(data, i)", "Row::new(data, i)"),
          ("select.vva", "selected,", "selected.bytes(),"),
          ("select.vva", "empty.is_empty()", "empty.bytes().is_empty()")],
          "E_SEAL only the defining unit")
    yield "closure"
    probe(run, "select.vva", [("view.vva",
          "match Row::new(data, start) { Ok(row) => row, Err(_) => return None }",
          "Row::new(data, start).ok()?")], "E_SEAL only the defining unit")
    yield "ok"
    probe(run, "select.vva", [("view.vva", "let row = match", "let forged = Row { bytes: data }; let row = match")],
          "E_SEAL only the defining unit")
    yield "construction"


def row_loans(run):
    name = "loans.vva"
    probe(run, name)
    yield "return"
    probe(run, name, [(name, "return value;", "if sample != 0 { return value; }")])
    yield "conditional"
    probe(run, name, [(name, "let row =", "{ let row ="), (name, "seen += sample;", "seen += sample; }")])
    yield "scope"
    probe(run, name, [(name, "let sample =", "buffer[0] += 1; let sample =")],
          "E_BORROW buffer[$] conflicts with shared borrow")
    yield "conflict"


QUEUE_PIN = "20d086003bf4949b6edcf3b27ef8cc86c07ad274"


@contextmanager
def ready_module():
    import tarfile
    path = "examples/programs/buildmill/ready.vva"
    with tempfile.TemporaryDirectory(dir=BUILD) as temp:
        data = subprocess.check_output(["git", "archive", QUEUE_PIN, "LICENSE", "NOTICE",
                                        "examples/programs/buildmill"])
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            for item in ["LICENSE", "NOTICE", path]:
                blob = archive.extractfile(item).read()
                assert blob == subprocess.check_output(["git", "show", QUEUE_PIN+":"+item])
                dest = Path(temp)/Path(item).name
                dest.write_bytes(blob)
                assert dest.read_bytes() == blob
        yield dest


def scheduled(run):
    expected = bytearray()
    for mask in (0, 1, 5, 69, 127):
        passes = {i for i in range(7) if mask & (1 << i)}
        crops = [i for i, need in [(7, {0, 6}), (1, {0}), (3, {2}), (9, set())] if need <= passes]
        bands = [i for i in (6, 0, 2) if i in passes]
        for width in (0, 2, 4):
            a, b = crops[:width], bands[:width]
            expected.extend([len(crops)-len(a), len(bands)-len(b), len(a), len(b), *a, *b])
    with ready_module() as ready:
        assert probe(run, "schedule.vva", grants=["out"], extra=[ready]) == expected
    yield "stable"


def batches(run):
    with ready_module() as ready:
        data = probe(run, "resume.vva", grants=["out"], extra=[ready])
        assert data == b"".join(bytes([3, 137, 5][:width]).ljust(4, b"\xff")
                                for width in range(4)) + b"\x02"
        yield "partial"
        probe(run, "resume.vva", [("resume.vva", "Vec<u8>", "Vec<usize>")],
              "E_TYPE type mismatch: expected u8, found usize", grants=["out"], extra=[ready])
        yield "mismatch"


def seam_answer():
    data = [bytes(row) for row in [(1, 2, 3, 4, 5), (90, 2, 80, 3, 70),
                                  (91, 3, 81, 4, 71), (0,)*5, (0,)*5]]
    result = bytearray()
    for y, row in enumerate(data):
        prev = data[y-1] if y else bytes(5)
        choices = [residuals(row, prev, 1, k) for k in range(3)]
        result.extend(min(choices, key=lambda r: sum(min(v, 256-v) for v in r[1:])))
    assert result[12] == 2 and result[24] == 0
    return bytes(result), b"".join(data)


def seam_pixels(rows):
    return pillow(source(5, 5, 0, 8, rows), "L")


def seams(run):
    expected, pixels = seam_answer()
    for width in (1, 2):
        grants = ["out", "args", f"threads={width}"]
        data = probe(run, "seam.vva", grants=grants)
        assert data == expected*4
        for offset in range(0, len(data), 30):
            assert seam_pixels(data[offset:offset+30]) == pixels
        if run.engine == "native" and width == 2:
            with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
                exe = Path(tmp)/"bands"
                subprocess.run([run.compiler, "build", PROBES/"seam.vva", "--no-store", "-o", exe,
                                *[v for g in grants for v in ("--grant", g)]], check=True, timeout=60)
                observe_tasks([exe], ["repeat"], b"", expected*4)
        yield str(width)


def seam_controls(run):
    name = "seam.vva"
    grants = ["out", "args", "threads=2"]
    expected, pixels = seam_answer()
    mutant = probe(run, name, [(name, "choice == 2 && y != 0", "choice == 2 && local != 0")],
                   grants=grants)
    wrong = seam_pixels(mutant[:30])
    assert wrong[:10] == pixels[:10] and wrong[15:] == pixels[15:]
    assert wrong[10:15] == bytes((181, 5, 161, 7, 141)) != pixels[10:15]
    assert mutant[30:] == expected*3 and seam_pixels(mutant[-30:]) == pixels
    yield "up"
    probe(run, name, [(name, "cut, bottom", "cut, top")], "E_BORROW top.* conflicts with exclusive borrow", grants=grants)
    yield "overlap"


def measure_child(cmd, data=b""):
    import signal
    import time
    with tempfile.TemporaryFile(dir=BUILD) as src, tempfile.TemporaryFile(dir=BUILD) as dest:
        src.write(data)
        src.seek(0)
        def expired(*_):
            raise TimeoutError(cmd)
        before = time.perf_counter_ns()
        with subprocess.Popen(cmd, stdin=src, stdout=dest) as child:
            handler = signal.signal(signal.SIGALRM, expired)
            try:
                signal.alarm(120)
                _, status, usage = os.wait4(child.pid, 0)
                child.returncode = os.waitstatus_to_exitcode(status)
                seconds = (time.perf_counter_ns()-before)/1e9
                assert child.returncode == 0, cmd
            finally:
                signal.alarm(0)
                signal.signal(signal.SIGALRM, handler)
                if child.returncode is None:
                    child.kill()
                    child.wait()
        dest.seek(0)
        return dest.read(), seconds, usage.ru_maxrss


def scale(run):
    import random
    rng = random.Random(29)
    grants = [x for g in GRANTS for x in ("--grant", g)]
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        ir = Path(tmp)/"live.vvair"
        _, seconds, peak = measure_child([run.compiler, "ir", HERE/"stream.vva", "-o", ir])
        print("stream IR", seconds, peak)
        cmd = [run.compiler, "run", ir, "--engine", run.engine, *grants, "--"]
        if run.engine == "native":
            exe = Path(tmp)/"live"
            _, seconds, peak = measure_child([run.compiler, "build", ir, "--no-store", "-o", exe, *grants])
            print("stream ELF", seconds, peak)
            cmd = [exe]
        tile = bytes(rng.randrange(3) for _ in range(13*4))
        before = chunk(b"PLTE", RGB)+chunk(b"tRNS", ALPHA)
        palette = [RGB[3*i:3*i+3]+bytes([a]) for i, a in enumerate(ALPHA+b"\xff")]
        for multiple in (1, 10):
            indices = tile*multiple
            h = multiple*4
            samples = b"".join(pack_row(indices[x:x+13], 2) for x in range(0, len(indices), 13))
            rows = force(samples, 4, 1, [0, 1, 2, 4]*multiple)
            png = source(13, h, 3, 2, rows, before)
            expected = b"".join(palette[i] for i in indices)
            with Image.open(io.BytesIO(png)) as src:
                assert src.tobytes() == indices and src.convert("RGBA").tobytes() == expected
            print("scale", h, len(indices), len(png), len(rows), len(expected), expected.hex())
            for trial in range(4):
                actual, seconds, peak = measure_child(cmd, png)
                assert actual == expected
                print("run", h, trial, seconds, peak)
            yield str(h)


@contextmanager
def timed_program(run, entry, grants, edit=None, plain=False):
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        root = Path(tmp)
        for path in [*HERE.glob("*.vva"), PROBES/entry]:
            (root/path.name).write_bytes(path.read_bytes())
        if edit:
            filename, old, new = edit
            path = root/filename
            text = path.read_text()
            assert text.count(old) == 1
            path.write_text(text.replace(old, new))
        if plain:
            path = root/entry
            text = path.read_text()
            assert text.count("clock.nanoseconds().unwrap()") == 5
            path.write_text(text.replace("clock.nanoseconds().unwrap()", "0usize"))
        flags = [v for g in grants for v in ("--grant", g)]
        ir = root/"bench.vvair"
        _, seconds, peak = measure_child([run.compiler, "ir", root/entry, "-o", ir])
        print("build IR", entry, seconds, peak, flush=True)
        if run.engine == "native":
            exe = root/"bench"
            _, seconds, peak = measure_child([run.compiler, "build", ir, "--no-store", "-o", exe, *flags])
            print("build ELF", entry, seconds, peak, flush=True)
            yield [exe]
        else:
            yield [run.compiler, "run", ir, "--engine", run.engine, *flags, "--"]


def phase_case(cmd, w, h, noisy, count, variant):
    import random
    rng = random.Random(29)
    values = bytes(rng.randrange(3) for _ in range(w*(h if noisy else 1)))
    pixels = values if noisy else values*h
    def lines(x0, width):
        for p in "1234567":
            for y in range(h):
                line = [pixels[y*w+x0+x] for x in range(width) if TILE[y%8][x%8] == p]
                if line:
                    yield line
    rows, _ = adam_rows(w, h, 2, 1, [bytes([v]) for v in pixels])
    stream = zlib.compress(rows)
    print("deflate first block", (stream[2] >> 1) & 3)
    restored = b"".join(pack_row(line, 2)+b"\0" for line in lines(0, w))
    crop = b"".join(b"\0"+pack_row(line+[0]*(-len(line)%4), 2) for line in lines(1, w-2))
    answer = rows+restored+pixels+crop
    data, seconds, peak = measure_child(cmd, bytes([w, h, count])+stream)
    size = 32+len(answer)
    assert len(data) == 6*size
    times = []
    for i in range(6):
        assert data[i*size+32:(i+1)*size] == answer
        times.append(struct.unpack_from("<4Q", data, i*size))
    print("phases", variant, w, h, noisy, count, len(stream), len(rows), seconds, peak, times, flush=True)


def profiles(run):
    with timed_program(run, "phases.vva", ["input", "out", "clock"]) as cmd:
        for noisy in (False, True):
            phase_case(cmd, 13, 4, noisy, 3, "base")
            if run.engine == "native":
                phase_case(cmd, 13, 4, noisy, 200, "batch")
            yield "noise" if noisy else "repeat"


LITERAL_COUNTS = "[0usize, 0, 0, 0, 0, 0, 0, 24, 152, 112, 0, 0, 0, 0, 0, 0]"


def histogram(run):
    name = "histogram.vva"
    for label, edit in [("counted", None), ("constant", (name, "count(&lengths)", LITERAL_COUNTS))]:
        with timed_program(run, name, ["clock", "out"], edit) as cmd:
            data, seconds, peak = measure_child(cmd)
        samples = list(struct.iter_unpack("<17Q", data))
        assert len(samples) == 6
        lengths = [8]*144+[9]*112+[7]*24+[8]*8
        for sample in samples:
            assert list(sample[1:]) == [16*lengths.count(i) for i in range(16)]
        print("histogram", label, seconds, peak, [s[0] for s in samples])
        yield label


def prediction(run):
    # Dynamic blocks have at most 286 literal lengths. Only the fixed
    # literal alphabet reaches 288. Leave every other table unchanged.
    count = "for len in lengths { h.count[*len] += 1; }"
    shortcut = ("if lengths.len() == 288 { h.count = "+LITERAL_COUNTS+"; } "
                "else { "+count+" }")
    for label, edit in [("original", None), ("shortcut", ("puff.vva", count, shortcut))]:
        with timed_program(run, "phases.vva", ["input", "out", "clock"], edit) as cmd:
            for w, h in [(13, 4), (19, 7), (13, 40)]:
                for noisy in [False, True]:
                    phase_case(cmd, w, h, noisy, 3, label)
                    if run.engine == "native":
                        phase_case(cmd, w, h, noisy, 200, label)
        with timed_program(run, "phases.vva", ["input", "out", "clock"], edit, plain=True) as cmd:
            for w, h in [(13, 4), (19, 7), (13, 40)]:
                count = 200 if run.engine == "native" else 3
                phase_case(cmd, w, h, False, count, label+"-plain")
                yield f"{label}-{w}x{h}"


def inventory(run):
    full = selection(len(STAGES), False, True)
    assert sum(map(len, full.values())) == 332 + sum(n for _, n in STAGES[25:]) + sum(
        n for i, _, n in CONTROLS if i > 25)
    focused = selection(26, True, True)
    assert focused == {encodes: SAMPLE, inventory: ["complete manifest", "omission detected"]}
    yield "complete manifest"
    ids = case_ids(focused)
    missing = ("encodes", "short input", 1)
    try:
        account(ids, ids - {missing})
    except AssertionError as exc:
        assert exc.args == (({missing}, set()),)
        yield "omission detected"
    else:
        raise AssertionError("unnoticed omission")


STAGES = [(encodes, 5), (decodes, 10), (stage_three, 68), (repacks, 11), (narrow, 22),
          (precision, 24), (adam, 11), (live, 28), (compression, 4),
          (archive, 12), (indexed, 10), (crops, 15),
          (regions, 8),
          (typed_rows, 8),
          (palette_limits, 9),
          (squared_rows, 4),
          (pairs, 5),
          (write_adam, 6),
          (metadata, 16),
          (spool, 8),
          (atomic, 10),
          (bundles, 6),
          (compressed_text, 11),
          (fragmented_regions, 7),
          (staged_regions, 5), (inventory, 2),
          (live_palette, 7),
          (two_crops, 9),
          (borrowed_samples, 3),
          (common_budget, 4),
          (adaptive_rows, 3),
          (resumed_samples, 3),
          (file_offsets, 4),
          (shared_rows, 2),
          (sealed_crop, 3),
          (sample_end, 2),
          (sparse_indices, 5),
          (race_recovery, 5),
          (slot_names, 3),
          (retained_gray, 4),
          (cleanup_sync, 2),
          (live_keys, 5),
          (retry_exports, 8),
          (ranges, 4),
          (sealed_rows, 5),
          (row_loans, 4),
          (scheduled, 1),
          (batches, 2),
          (seams, 2),
          (scale, 2),
          (profiles, 2),
          (histogram, 2),
          (prediction, 6)]


CONTROLS = [(1, controls, 2), (5, order_control, 1), (5, draft_control, 2),
            (7, reuse_control, 1), (13, region_control, 1), (13, generic_control, 2),
            (28, tail_control, 2),
            (29, issuer_control, 1),
            (34, overlap_control, 1),
            (35, seal_control, 1),
            (36, clauses, 3),
            (39, forged_slot, 1), (49, seam_controls, 2)]


def selection(number, focused, controls_enabled):
    manifest = {}
    for line in (HERE / "cases.txt").read_text().splitlines():
        suite, label = line.split(" ", 1)
        manifest.setdefault(suite, []).append(label)
    all_suites = [(i, fn, n) for i, (fn, n) in enumerate(STAGES, 1)]
    assert set(manifest) == {fn.__name__ for _, fn, _ in all_suites + CONTROLS}
    result = {encodes: SAMPLE} if focused else {}
    for i, fn, count in all_suites + (CONTROLS if controls_enabled else []):
        labels = manifest[fn.__name__]
        assert len(labels) == count, fn
        if i == number or (not focused and i < number):
            result[fn] = labels
    return result


def identify(fn, labels):
    # Distinguish repeated diagnostics from independent malformed fixtures.
    counts = {}
    for label in labels:
        counts[label] = counts.get(label, 0) + 1
        yield fn.__name__, label, counts[label]


def case_ids(plan):
    return {key for fn, labels in plan.items() for key in identify(fn, labels)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("interpreter", "native"))
    mode = parser.add_mutually_exclusive_group(required=True)
    for option in ("--through", "--stage"):
        mode.add_argument(option, type=int, choices=range(1, len(STAGES) + 1))
    parser.add_argument("--controls", action="store_true")
    options = parser.parse_args()
    number = options.stage or options.through
    scope = f"{options.engine} {'stage' if options.stage else 'through'} {number}"
    plan = selection(number, options.stage, options.controls)
    expected, seen = case_ids(plan), set()
    try:
        BUILD.mkdir(parents=True, exist_ok=True)
        run = Runner(options.engine)
        for fn, labels in plan.items():
            cases = encodes(run, SAMPLE) if labels is SAMPLE else fn(run)
            for key in identify(fn, cases):
                assert key in expected, key
                print("PASS", *key, flush=True)
                seen.add(key)
        account(expected, seen)
    except Exception as exc:
        print(scope, f"expected={len(expected)} completed={len(seen)} results={len(seen)}",
              "failed", repr(exc), flush=True)
        raise
    print(scope, f"expected={len(expected)} completed={len(seen)} results={len(seen)} complete")


if __name__ == "__main__":
    main()
