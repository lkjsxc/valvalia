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


STAGES = [(encodes, 5)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("interpreter", "native"))
    parser.add_argument("--through", required=True, type=int, choices=range(1, len(STAGES) + 1))
    options = parser.parse_args()
    stages = STAGES[:options.through]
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
