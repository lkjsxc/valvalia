"""Drive both byte parsers with identical input and check each against written answers."""
import argparse
import os
from pathlib import Path
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
COMPILER = os.environ["VALVALIA_COMPILER"]
CASES = []


def case(stage, raw, answer, option=0, splits=(0,)):
    for split in splits:
        CASES.append((stage, option, split, raw, answer))


def fixtures(through):
    good = b"GET /item/7?q=x HTTP/1.1\r\n"
    for raw, answer in [
        (good, b"26 GET /item/7?q=x"),
        (b"GE(T / HTTP/1.1\r\n", b"400"),
        (b"GET * HTTP/1.1\r\n", b"400"),
        (b"GET /# HTTP/1.1\r\n", b"400"),
        (b"GET  / HTTP/1.1\r\n", b"400"),
        (b"GET / HTTP/1.1\n", b"400"),
        (b"GET / HTTP/1.0\r\n", b"505"),
    ]:
        case(1, raw, answer, splits=range(len(raw) + 1))


def run(cmd, data):
    return subprocess.run(cmd, input=data, stdout=subprocess.PIPE, check=True, timeout=45).stdout


def verify(name, results, cases):
    for stage, option, split, raw, answer in cases:
        n = int.from_bytes(results[:2], "big")
        got = results[2:2+n]
        if got != answer or len(results) < n + 2:
            raise AssertionError((name, stage, option, split, raw, answer, got))
        results = results[2+n:]
    assert not results, (name, results)


def encode(cases):
    return b"".join(struct.pack(">BBHH", s, o, cut, len(data)) + data
                    for s, o, cut, data, _ in cases)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, default=1)
    args = parser.parse_args()
    fixtures(args.through)
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as tmp:
        oracle = Path(tmp) / "oracle"
        run(["rustc", "--edition=2021", "-Aunused", HERE / "witness.rs", "-o", oracle], b"")
        data = encode(CASES)
        verify("rust", run([oracle], data), CASES)
        cmd = [COMPILER, "run", HERE / "main.vva", "--engine", args.engine,
               "--grant", "input", "--grant", "out"]
        verify(args.engine, run(cmd, data), CASES)
        print(f"{args.engine} through {args.through} PASS {len(CASES)} replay cases with Rust")


if __name__ == "__main__":
    main()
