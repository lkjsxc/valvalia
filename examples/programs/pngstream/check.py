"""Independent numeric fixtures and byte oracles for PNG Stream."""
import argparse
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


def verify(png, w, h, mode, samples, filtered, split=262144):
    stream = stored(filtered)
    pieces = [stream[i:i + split] for i in range(0, len(stream), split)]
    want = (SIGNATURE + header(w, h, 2 if mode == "RGB" else 6)
            + b"".join(chunk(b"IDAT", p) for p in pieces) + chunk(b"IEND"))
    assert png == want, (len(png), len(want))
    chunks = list(unpack(png))
    assert [t for _, t, _ in chunks] == [b"IHDR"] + [b"IDAT"] * len(pieces) + [b"IEND"]
    body = b"".join(p for _, _, p in chunks[1:-1])
    assert zlib.decompress(body) == filtered
    assert pillow(png, mode) == samples


def compile_ir(compiler, root):
    # Reuse the same emission across engines only for identical inputs.
    key = hashlib.sha256(Path(compiler).read_bytes())
    for path in sorted(root.glob("*.vva")):
        key.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    BUILD.mkdir(parents=True, exist_ok=True)
    dest = BUILD / (key.hexdigest() + ".vvair")
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
            ir = Path(tmp) / "main.vvair"
            subprocess.run([compiler, "ir", root / "main.vva", "-o", ir],
                           check=True, timeout=55)
            ir.replace(dest)
    return dest


class Runner:
    def __init__(self, engine, root=HERE):
        self.compiler = os.environ["VALVALIA_COMPILER"]
        self.ir = compile_ir(self.compiler, root)
        self.engine = engine
        self.built = {}

    def __call__(self, data, *args, threads=1, error=None):
        cmd = [self.compiler, "run", self.ir, "--engine", self.engine]
        for grant in GRANTS + [f"threads={threads}"]:
            cmd.extend(["--grant", grant])
        if self.engine == "native":
            # Emit once per IR and grant set in this run. Every case still
            # receives fresh streams, arguments, exit status and heap.
            if threads not in self.built:
                dest = self.ir.with_suffix(f".{threads}.elf")
                subprocess.run([self.compiler, "build", self.ir, "--no-store",
                                "-o", dest, *cmd[5:]], check=True, timeout=100)
                self.built[threads] = dest
            cmd = [self.built[threads]]
        else:
            cmd.append("--")
        cmd.extend(map(str, args))
        p = subprocess.run(cmd, input=data, capture_output=True, timeout=100)
        if error is None:
            assert (p.returncode, p.stderr) == (0, b""), (args, p.returncode, p.stderr[:600])
        else:
            assert (p.returncode, p.stdout, p.stderr) == (1, b"", (error + "\n").encode()), (
                args, error, p.returncode, len(p.stdout), p.stderr[:600])
        return p.stdout


def encodes(run):
    for w, h, mode in [(1, 1, "RGB"), (1, 1, "RGBA"), (7, 3, "RGB"), (128, 128, "RGBA")]:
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
        yield "skipped length " + p.stderr.splitlines()[0]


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
    for i, v, error in [(8, 16, "depth"), (9, 1, "color"), (10, 1, "compression"),
                        (11, 1, "filter"), (12, 1, "interlace")]:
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
    yield fixture(1, 1, 2, [stream], plte + alpha), "trns.color 48"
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
    size = 1 if cuts else len(stream)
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
        yield p.stderr.splitlines()[0]
        path.write_text(twin)
        p = subprocess.run([run.compiler, "run", path, "--engine", run.engine],
                           capture_output=True, timeout=55)
        assert (p.returncode, p.stdout, p.stderr) == (0, b"7\n", b""), p
        yield "helper fills original draft"


STAGES = [(encodes, 5), (decodes, 10), (stage_three, 68), (repacks, 11), (narrow, 22)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("interpreter", "native"))
    parser.add_argument("--through", required=True, type=int, choices=range(1, len(STAGES) + 1))
    parser.add_argument("--controls", action="store_true")
    options = parser.parse_args()
    stages = STAGES[:options.through]
    if options.controls:
        stages.append((controls, 2))
        if options.through >= 5:
            stages.extend([(order_control, 1), (draft_control, 2)])
    scope = f"{options.engine} through {options.through}"
    expected = sum(n for _, n in stages)
    completed = 0
    try:
        run = Runner(options.engine)
        for suite, count in stages:
            start = completed
            for name in suite(run):
                print("PASS", name, flush=True)
                completed += 1
            assert completed - start == count
    except Exception as exc:
        print(scope, f"expected={expected} completed={completed} results={completed}",
              "failed", repr(exc), flush=True)
        raise
    print(scope, f"expected={expected} completed={completed} results={completed} complete")


if __name__ == "__main__":
    main()
