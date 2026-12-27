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

    def __call__(self, data, *args, threads=1, error=None):
        cmd = [self.compiler, "run", self.ir, "--engine", self.engine]
        for grant in GRANTS + [f"threads={threads}"]:
            cmd.extend(["--grant", grant])
        cmd += ["--", *map(str, args)]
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


STAGES = [(encodes, 5), (decodes, 10)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("interpreter", "native"))
    parser.add_argument("--through", required=True, type=int, choices=range(1, len(STAGES) + 1))
    parser.add_argument("--controls", action="store_true")
    options = parser.parse_args()
    stages = STAGES[:options.through]
    if options.controls:
        stages.append((controls, 2))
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
