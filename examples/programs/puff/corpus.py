"""Pin Mark Adler's inputs and build a deterministic raw DEFLATE corpus."""
from dataclasses import dataclass
import gzip
import hashlib
from pathlib import Path
import random
import runpy
import struct
import sys
from urllib.request import urlopen
import zlib

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parents[1] / "puff"
REVISION = "99623ef7097352da7993ba614161fd6a311e046e"
BASE = f"https://raw.githubusercontent.com/madler/zlib/{REVISION}/contrib/puff"
FILES = {
    "puff.c": "4247d373526e74d9ec5ae7a81dee201133d0679f500db9726fe6e54963e7d5ae",
    "puff.h": "969b7be2a930db0cdcb19b0e5b29ae6741f5a8f663b6dba6d647e12ec60cfa8e",
    "pufftest.c": "69dc7d7d4b9c5e4b2149e37562a21c1c2622b7357b4d7bc6e3ab78e921b75367",
    "Makefile": "d9d738030464aaae354196c14fd928adf591832fce7d71ac1977c1d8d4923a4b",
    "zeros.raw": "b7b0887089f7af1f6d1e0b4c0a1e8eddd10223b23554299455c6c9be71b653a3",
}
COVERAGE = (2, 2, -2, 2, 0, -10, 2, 2, -7, -10, 0, -10, -11, -3, -4, -5, -8, -6, -9)
SEED = 1951


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def upstream(directory, fetch=False):
    directory = directory.resolve()
    require(not directory.is_relative_to(HERE.parents[2]), "keep zlib outside the checkout")
    if fetch:
        directory.mkdir(parents=True, exist_ok=True)
    for name, expected in FILES.items():
        path = directory / name
        if fetch and not path.exists():
            with urlopen(f"{BASE}/{name}", timeout=30) as response:
                data = response.read(65536)
            require(digest(data) == expected, f"download changed for {name}")
            with path.open("xb") as output:
                output.write(data)
        require(digest(path.read_bytes()) == expected, f"wrong SHA-256 for {name}")
    for name in ("puff.vva", "LICENSE"):
        require((HERE / name).read_bytes() == (PRIOR / name).read_bytes(),
                f"{name} has diverged from examples/puff")
    require((directory / "puff.h").read_bytes().startswith((HERE / "LICENSE").read_bytes()),
            "upstream copyright notice changed")
    return directory


@dataclass(frozen=True)
class Case:
    name: str
    raw: bytes
    plain: bytes | None = None
    code: int | None = None
    member: bytes | None = None


def originals(directory):
    # Reuse the earlier pinned corpus inventory and its raw input reader only.
    prior = runpy.run_path(str(PRIOR / "check.py"))
    raw_cases = list(prior["raw_cases"](directory))
    require(len(raw_cases) == 24, "expected 19 upstream hex strings and five other inputs")
    for index, code in enumerate(COVERAGE):
        name, raw = raw_cases[index]
        yield Case(name, raw, {4: b"\n", 10: b"P"}.get(index), code)
    for name, raw in raw_cases[19:]:
        yield Case(name, raw, bytes(1234567) if name == "zeros.raw" else None)
    for name, member in prior["corpus"]():
        require(member[:4] == b"\x1f\x8b\x08\0", f"{name} needs a different header")
        yield Case(name, member[10:-8], gzip.decompress(member), 0, member)


def compress(data, level=6, strategy=zlib.Z_DEFAULT_STRATEGY):
    codec = zlib.compressobj(level, zlib.DEFLATED, -15, 8, strategy)
    return codec.compress(data) + codec.flush()


def stored(data, final):
    return struct.pack("<BHH", int(final), len(data), 65535 - len(data)) + data


def window(history):
    """Start at distance 32,768, then use every other distance symbol."""
    bits = [1, 1, 0]  # final fixed block
    for distance in (29, *range(29)):
        symbol = 257 + min(distance, 28)
        # Canonical codes arrive high bit first, extra fields low bit first.
        code = f"{symbol - 256:07b}" if symbol < 280 else f"{symbol - 280 + 192:08b}"
        bits.extend(map(int, code))
        extra = 0 if symbol == 285 else max(0, (symbol - 261) // 4)
        # RFC 1951 ends code 284 at length 257. Encode 258 with 285.
        bits.extend([0, 1, 1, 1, 1] if symbol == 284 else [1] * extra)
        bits.extend(map(int, f"{distance:05b}"))
        bits.extend([1] * max(0, distance // 2 - 1))
    bits.extend([0] * 7)  # end of block
    block = bytearray((len(bits) + 7) // 8)
    for index, bit in enumerate(bits):
        block[index // 8] |= bit << (index % 8)
    return stored((bytes(range(256)) * 128)[:history], False) + block


def generated():
    rng = random.Random(SEED)
    payloads = {
        "empty": b"",
        "byte": b"\xff",
        "all": bytes(range(256)) * 2,
        "runs": b"\x00" * 1030 + b"\xff" * 257,
        "periodic": b"abracadabra" * 211,
        "text": b"An overlapping match can read its own output.\n" * 90,
        "random": rng.randbytes(1023),
        "nibbles": bytes(rng.getrandbits(4) for _ in range(2048)),
    }
    modes = {
        "stored": (0, zlib.Z_DEFAULT_STRATEGY),
        "fixed": (6, zlib.Z_FIXED),
        "default": (9, zlib.Z_DEFAULT_STRATEGY),
        "filtered": (5, zlib.Z_FILTERED),
        "rle": (9, zlib.Z_RLE),
        "huffman": (6, zlib.Z_HUFFMAN_ONLY),
    }
    for mode, options in modes.items():
        for name, data in payloads.items():
            yield Case(f"{mode}/{name}", compress(data, *options), data, 0)

    pattern = b"ABC" * 128
    fixed = compress(pattern, 6, zlib.Z_FIXED)
    yield Case("wrong-distance", fixed, pattern, 0)
    yield Case("window", window(32768), code=0)
    yield Case("window-short", window(32767), code=-11)
    full = bytes(range(255)) * 257
    yield Case("max-stored", stored(full, True), full, 0)
    yield Case("stored-padding", b"\xf9" + stored(b"XY", True)[1:] + b"!", b"XY", 0)
    yield Case("fixed-padding", b"\x03\xfc", b"", 0)
    stream = zlib.compressobj(wbits=-15)
    multi = (stream.compress(pattern) + stream.flush(zlib.Z_SYNC_FLUSH)
             + stream.compress(pattern) + stream.flush(zlib.Z_FULL_FLUSH)
             + stream.compress(pattern) + stream.flush())
    yield Case("flushes", multi, pattern * 3, 0)

    require(len(fixed) >= 8 and (fixed[0] >> 1) & 3 == 1, "expected fixed codes")
    for bit in range(64):
        changed = bytearray(fixed)
        changed[bit // 8] ^= 1 << (bit % 8)
        yield Case(f"flip/{bit}", bytes(changed))
    dynamic = compress(payloads["nibbles"], 9)
    require((dynamic[0] >> 1) & 3 == 2, "expected dynamic codes")
    for kind, raw in (("fixed", fixed), ("dynamic", dynamic),
                      ("stored", stored(pattern, True)), ("flush", multi)):
        for n in range(1, 9):
            yield Case(f"cut/{kind}/{n}", raw[:-n], code=2)


def corpus(directory):
    originals_list = list(originals(directory))
    generated_list = list(generated())
    cases = originals_list + generated_list
    require((len(originals_list), len(generated_list)) == (32, 151), "incomplete corpus")
    require(len({case.name for case in cases}) == len(cases), "duplicate case name")
    return cases


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python3 corpus.py EXTERNAL_DIRECTORY")
    verified = upstream(Path(sys.argv[1]), fetch=True)
    print(f"Verified {len(FILES)} upstream files in {verified}")
