"""Differential checks for the hex record driver. Run from the repository root."""
import argparse
import os
import re
import struct
from pathlib import Path
import subprocess
import tempfile
import zlib

HERE = Path(__file__).resolve().parent
COMPILER = os.environ["VALVALIA_COMPILER"]


def hx(data):
    return data.hex() or "-"


def run(command, data, timeout=480):
    return subprocess.run(command, input=data, stdout=subprocess.PIPE, check=True,
                          timeout=timeout).stdout


def trace(tokens):
    return b"".join(struct.pack("<HH", *t) for t in tokens).hex()


def cases(stage):
    widths = bytes(range(17))
    rows = b"".join(bytes([n, n * 13, 201]) for n in widths)
    packed = sum(((201 * 256 + n * 13) % (1 << n)) << (n * (n - 1) // 2)
                 for n in widths).to_bytes(17, "little")
    yield "pack " + hx(rows + b"ab"), None
    for i in range(19):
        yield f"read {hx((packed+b"x")[:i])} {hx(widths)}", None
    if stage >= 2:
        for n in (0, 65535, 65536):
            raw = b"A" * n
            stream = bytearray()
            for i in range(0, n or 1, 65535):
                part = raw[i:i+65535]
                stream.extend(struct.pack("<BHH", i + len(part) == n, len(part),
                                          65535 - len(part)) + part)
            yield "store " + hx(raw), None
            yield "unstore " + hx(stream), None
            stream[-2 if n == 65536 else 3] ^= 1
            yield "unstore " + hx(stream), None
    if stage >= 3:
        for d in (b"", b"ab", b"abcXabcYabcZ", b"abcabc" * 87, b"Q" * 259, b"XY" * 520, b"XY" * 520 + b"Z",
                  bytes(range(256)) * 4, b"a" * 517, b"a" * 518, b"a" * 519,
                  b"prefix" + b"".join(b"pre" + bytes([i]) for i in range(70)) + b"prefix"):
            yield "matches " + hx(d), None
    if stage >= 4:
        for seed, n, distance in [(b"Z", 6, 1), (b"xy", 258, 2), (b"a", 3, 2),
                                  (b"ABC", 6, 0), (b"A"*32765+b"xy", 16, 2),
                                  (b"xy"+b"A"*32766, 6, 32768),
                                  (b"A"*32769, 3, 32769)]:
            yield f"expand {hx(seed)} {n} {distance}", None
    if stage >= 5:
        for lens in ([1, 2, 3, 3], [0, 1, 0], [2]*4, [1]*3, [2, 2], [], [16],
                     list(range(1, 16)) + [15]):
            syms = bytes(i for i, n in enumerate(lens) if n)
            yield f"codes {hx(bytes(lens))} {hx(syms*3)}", None
        yield "codes 0001 00", None
    if stage >= 6:
        for raw in (b"", bytes(range(256)), b"aaabbb"*95, b"A"*7):
            yield "fixed " + hx(raw), None
        yield "fixed-trace " + trace([(65, 0), (6, 1)]), None
        # Establish a full, nonconstant history with a short trace.
        initial = [(65, 0), (66, 0)] + [(258, 2)]*127
        lengths = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31,
                   35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258, 259]
        distances = [1, 2, 3, 4] + [1 + (k << n) for n in range(1, 14)
                                      for k in (2, 3)] + [32769]
        def edges(seq):
            return sorted(set(seq[:-1] + [n-1 for n in seq[1:]]))
        pairs = [(n, 2) for n in edges(lengths)] + [(3, n) for n in edges(distances)]
        yield "fixed-trace " + trace(initial + pairs), None
        yield "inflate 07", "err type 1"
        yield "inflate 0300aa", "err trailing 10"
    if stage >= 7:
        fib = [1, 1]
        for _ in range(20):
            fib.append(sum(fib[-2:]))
        yield "limit-tree " + struct.pack("<22H", *fib).hex(), None
        for raw in (b"", b"Q", b"Q"*800, bytes(range(64)), b"abracadabra"*55,
                    bytes([0, 6, 7, 8, 20, 21, 80, 95, 99, 101, 110, 255])):
            yield "dynamic " + hx(raw), None
        source = (b"often repeated lines in long streams\n" * 150 + bytes(range(32)))
        stream = zlib.compress(source, 9)[2:-4]
        assert stream[0] & 6 == 4
        yield "inflate " + stream.hex(), None
        yield "inflate fdff01", "err alphabet 17"
    if stage >= 8:
        for raw in (bytes(range(144, 256)), b"", b"A"*6000, bytes(range(144, 234, 3))):
            yield "cost " + hx(raw), None
    if stage >= 9:
        for mode in ("stored", "fixed", "dynamic", "auto"):
            for payload in (b"", b"zlib"*50 + bytes(range(64))):
                yield f"zip {hx(payload)} {mode}", None
        for level in (0, 1, 9):
            raw = b"zlib" * 77 + bytes(range(75))
            stream = zlib.compress(raw, level)
            for stride in (1, 3, len(stream)):
                yield f"unzip {stream.hex()} {len(raw)} {stride}", None
            bad = stream[:-1] + bytes([stream[-1]^1])
            yield f"unzip {bad.hex()} {len(raw)} 2", None
        for prefix in ("7901", "8801", "7800", "7820", "78"):
            yield f"unzip {prefix}00000000 40 1", None
        seven = "780173840000" + struct.pack(">I", zlib.adler32(b"A"*7)).hex()
        for limit in (0, 6, 7, 8):
            yield f"unzip {seven} {limit} 1", None
        yield "unzip 7801030000000001 0 1", None
        yield "unzip 7801030000000001 0 0", "err fragment 0"
        yield "unzip 7801030000000001 131073 1", "err bound 131072"
    if stage >= 13:
        yield "pack 00 extra", "err record 0"
        yield "zip 00+ fixed", "err run 1"
        yield "fixed 00*131073", "err limit 131072"
        yield "inflate 0302", "err distance 0"
        yield "unzip 7801010100feff4100420042 0 1", "err limit 0"
        # Stored A followed by a non-byte-aligned fixed copy from that block.
        yield "inflate 000100feff41830000", "41414141414141"
        for mode in ("stored", "fixed", "dynamic", "auto"):
            yield f"raw 616263616263 {mode}", "616263616263"


def compact(q):
    if q.startswith(("store ", "unstore ", "expand ")):
        op, data, *args = q.split()
        return op + " " + re.sub(r"(?:41){32,}", lambda m: f"+41*{len(m[0])//2}+",
                                  data).strip("+") + "".join(" " + a for a in args)
    return q


def expand(value):
    result = ""
    for group in value.split("+"):
        byte, sep, count = group.partition("*")
        result += byte * (int(count) if sep else 1)
    return result


def chunk(kind, data):
    return (struct.pack(">I", len(data)) + kind + data
            + struct.pack(">I", zlib.crc32(kind + data)))


def parse_png(png):
    signature = b"\x89PNG\r\n\x1a\n"
    assert png[:8] == signature
    pos = 8
    joined = bytearray()
    prefix = bytearray(signature)
    while pos < len(png):
        n, kind = struct.unpack_from(">I4s", png, pos)
        payload = png[pos+8:pos+8+n]
        assert png[pos:pos+n+12] == chunk(kind, payload)
        pos += n + 12
        if kind == b"IDAT":
            joined.extend(payload)
        elif kind == b"IEND":
            assert pos == len(png) and not payload
            return bytes(prefix), bytes(joined)
        else:
            assert not joined
            prefix.extend(chunk(kind, payload))
    raise AssertionError("missing IEND")


class Exchange:
    def __init__(self, engine, root, model):
        self.model = model
        ir = root / "pngstream.vvair"
        run([COMPILER, "ir", HERE.parent / "pngstream/main.vva", "-o", ir], b"")
        self.cmd = [COMPILER, "run", ir, "--engine", engine]
        for grant in ("args", "input", "out", "errors", "status", "threads=1"):
            self.cmd.extend(("--grant", grant))
        self.cmd.append("--")
        self.pixels = bytes((x*17 + y*3) % 256 for y in range(5) for x in range(24))
        png = run(self.cmd + ["encode", "rgb", "8", "5"], self.pixels)
        self.prefix, self.joined = parse_png(png)
        self.rows = run([model], f"rows {hx(self.pixels)} 24\n".encode()).decode().strip()
        assert self.rows == hx(zlib.decompress(self.joined))

    def requests(self):
        yield f"unzip {hx(self.joined)} 125 1", self.rows
        for mode in ("stored", "fixed", "dynamic", "auto"):
            yield f"zip {self.rows} {mode}", self.rows

    def verify(self, stream):
        pixels = run([self.model], f"pixels {stream.hex()} 24\n".encode())
        assert pixels.decode().strip() == self.pixels.hex()
        parts = [chunk(b"IDAT", stream[i:i+7]) for i in range(0, len(stream), 7)]
        png = self.prefix + b"".join(parts) + chunk(b"IEND", b"")
        assert run(self.cmd + ["decode", "3"], png) == self.pixels


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    args = parser.parse_args()
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target") as td:
        model = Path(td) / "model"
        run(["rustc", "--edition=2021", HERE / "model.rs", "-o", model], b"")
        tests = list(cases(args.through))
        if args.through >= 13:
            import workers
            tests.extend(workers.requests())
        exchange = None
        if args.through >= 10:
            exchange = Exchange(args.engine, Path(td), model)
            tests.extend(exchange.requests())
        data = "".join(compact(q) + "\n" for q, _ in tests).encode()
        refs = "".join(q + "\n" for q, a in tests if a is None).encode()
        rust = iter(run([model], refs).decode().splitlines())
        expected = [next(rust) if a is None else a for _, a in tests]
        if args.through >= 6:
            reads = []
            for (q, _), response in zip(tests, expected):
                if q.split()[0] in ("fixed", "fixed-trace") and not response.startswith("err "):
                    reads.append("inflate " + response.split()[0])
            more = "".join(q + "\n" for q in reads).encode()
            answers = run([model], more).decode().splitlines()
            for q, a in zip(reads, answers):
                assert hx(zlib.decompress(bytes.fromhex(q.split()[1]), -15)) == a
                tests.append((q, a))
            data += more
            expected.extend(answers)
        cmd = [COMPILER, "run", HERE / "main.vva", "--engine", args.engine,
               "--grant", "input", "--grant", "out"]
        if args.through >= 13:
            cmd.extend(["--grant", "threads=2"])
        actual = run(cmd, data).decode().splitlines()
        assert len(actual) == len(expected), (len(actual), len(expected))
        winners = set()
        if args.through >= 13:
            responses = {q: got for (q, _), got in zip(tests, actual)}
            workers.ordered(responses, run, model)
            if args.engine == "native":
                workers.observe(COMPILER, Path(td), run)
        for (q, _), got, want in zip(tests, actual, expected):
            if q.startswith("raw "):
                got = hx(zlib.decompress(bytes.fromhex(got), -15))
            if q.startswith("zip ") and not want.startswith("err "):
                stream = bytes.fromhex(got)
                check = run([model], f"unzip {got} 131072 2\n".encode()).decode().strip()
                assert check == want
                if exchange and want == exchange.rows:
                    exchange.verify(stream)
                got = hx(zlib.decompress(stream))
            if q.startswith("cost "):
                got, wire = got.rsplit(" ", 1)
                mode = int(got.split()[-1])
                winners.add(mode)
                stream = bytes.fromhex(wire)
                assert stream[0] >> 1 & 3 == mode
                assert hx(zlib.decompress(stream, -15)) == q.split()[1]
            if q.startswith("dynamic "):
                wire, count, lens, ts = got.split()
                assert (int(count)+7)//8 == len(wire)//2
                decoded = run([model], f"inspect {wire}\n".encode()).decode().strip()
                assert decoded == q.split()[1] + " " + want, (decoded[:90], want[:90])
                assert hx(zlib.decompress(bytes.fromhex(wire), -15)) == q.split()[1]
                got = lens + " " + ts
            if q.startswith(("store ", "unstore ", "expand ", "inflate ", "unzip ")):
                got = expand(got)
            if want == "ordered":
                continue
            if got != want:
                raise AssertionError((q[:96], got[:96], want[:96], len(got), len(want)))
        if args.through >= 12:
            import loans
            loans.check(COMPILER, Path(td))
        if args.through >= 11:
            from timing import measure
            measure(args.engine, Path(td), model, run, COMPILER)
        if args.through >= 8:
            assert winners == {0, 1, 2}, winners
        print(f"PASS {args.engine} through {args.through} ({len(actual)} records)")


if __name__ == "__main__":
    main()
