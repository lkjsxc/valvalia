"""Differential checks for the hex record driver. Run from the repository root."""
import argparse
import os
import struct
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
COMPILER = os.environ["VALVALIA_COMPILER"]


def hx(data):
    return data.hex() or "-"


def run(command, data, timeout=120):
    return subprocess.run(command, input=data, stdout=subprocess.PIPE, check=True,
                          timeout=timeout).stdout


def cases(stage):
    widths = bytes(range(17))
    rows = b"".join(bytes([n, n * 13, 201]) for n in widths)
    packed = sum(((201 * 256 + n * 13) % (1 << n)) << (n * (n - 1) // 2)
                 for n in widths).to_bytes(17, "little")
    yield "pack " + hx(rows + b"ab"), None
    for i in range(18):
        yield f"read {hx(packed[:i])} {hx(widths)}", None
    if stage >= 2:
        for n in (0, 65535, 65536):
            raw = (bytes(range(256)) * 256)[:n]
            stream = bytearray()
            for i in range(0, n or 1, 65535):
                part = raw[i:i+65535]
                stream.extend(struct.pack("<BHH", i + len(part) == n, len(part),
                                          65535 - len(part)) + part)
            yield "store " + hx(raw), None
            yield "unstore " + hx(stream), None
            stream[-2 if n == 65536 else 3] ^= 1
            yield "unstore " + hx(stream), None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True)
    args = parser.parse_args()
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target") as td:
        model = Path(td) / "model"
        run(["rustc", "--edition=2021", HERE / "model.rs", "-o", model], b"")
        tests = list(cases(args.through))
        data = "".join(q + "\n" for q, _ in tests).encode()
        refs = "".join(q + "\n" for q, a in tests if a is None).encode()
        rust = iter(run([model], refs).decode().splitlines())
        expected = [next(rust) if a is None else a for _, a in tests]
        cmd = [COMPILER, "run", HERE / "main.vva", "--engine", args.engine,
               "--grant", "input", "--grant", "out"]
        actual = run(cmd, data).decode().splitlines()
        assert len(actual) == len(expected), (len(actual), len(expected))
        for (q, _), got, want in zip(tests, actual, expected):
            if got != want:
                raise AssertionError((q[:96], got[:96], want[:96], len(got), len(want)))
        print(f"PASS {args.engine} through {args.through} ({len(actual)} records)")


if __name__ == "__main__":
    main()
