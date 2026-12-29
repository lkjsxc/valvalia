"""Exact, cumulative checks. Run from any directory with VALVALIA_COMPILER set."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]


def run(command, data="", timeout=45):
    p = subprocess.run(command, input=data.encode(), capture_output=True,
                       timeout=timeout, cwd=ROOT)
    if p.returncode or p.stderr:
        raise SystemExit(f"{command} exited {p.returncode}\n{p.stderr.decode()[:3000]}")
    return p.stdout.decode()


def compare(label, got, want):
    if got != want:
        a, b = got.splitlines(keepends=True), want.splitlines(keepends=True)
        i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        raise SystemExit(f"{label} line {i+1} got {a[i:i+3]!r}, expected {b[i:i+3]!r}")


def parity(blocks, width):
    # Count ones independently at each bit position.
    return bytes(sum((sum(b[j] >> k & 1 for b in blocks) % 2) << k
                     for k in range(8)) for j in range(width))


def archive(data, cols, width):
    stride = cols * width
    rows = (len(data) + stride - 1) // stride
    padded = data.ljust(rows * stride, b"\0")
    blocks = [padded[i:i+width] for i in range(0, len(padded), width)]
    text = [f"G {rows} {cols} {width} {len(data)}"]
    for i, block in enumerate(blocks):
        text.append(f"D {i//cols} {i%cols} {block.hex()}")
    for r in range(rows):
        text.append(f"R {r} {parity(blocks[r*cols:(r+1)*cols], width).hex()}")
    for c in range(cols):
        text.append(f"C {c} {parity(blocks[c::cols], width).hex()}")
    return "\n".join(text) + "\n.\n"


def packs(n):
    cases = (HERE / "fixtures/pack.txt").read_text().splitlines()
    for width in (1, 16):
        for length in range(3*width-1, 3*width+2):
            data = bytes(range(length))
            cases.append(f"P 3 {width} {data.hex()}")
    if n >= 2:
        cases += ["P 3 1 000000123412", "P 1 1 8000ff", "P 2 16 " + "aa"*64]
    for case in cases:
        _, c, w, s = case.split()
        data = bytes.fromhex(s) if s != "-" else b""
        want = archive(data, int(c), int(w))
        blocks = [l.split()[3] for l in want.splitlines() if l.startswith("D ")]
        assert bytes.fromhex("".join(blocks))[:len(data)] == data
        yield case + "\n", want


def cases(n):
    yield from packs(n)
    for command, why in [("P 0 1 -", "dimensions"), ("P 1 2 00", "dimensions"),
                         ("P 33 1 -", "dimensions"), ("P 1 1 " + "ff"*33, "length"),
                         ("P 1 1 a", "size"), ("P 1 1 fg", "hex")]:
        yield command + "\n", f"error 1 {why}\n"


def stream(items):
    return ("".join(group) for group in zip(*items))


def check(engine, stage, work):
    rust = work / "comparison"
    run(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", rust])
    data, want = stream(packs(stage))
    compare("Rust", run([rust], data), want)
    batch = list(cases(stage))
    data, want = stream(batch)
    cmd = [V, "run", HERE / "main.vva", *FLAGS, "--engine", engine,
           "--grant", "input", "--grant", "out"]
    compare(engine, run(cmd, data), want)
    print(f"PASS {engine} through {stage} complete {len(batch)}/{len(batch)} "
          f"cases and Rust packing, {len(want)} output bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 3))
    args = parser.parse_args()
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as tmp:
        check(args.engine, args.through, Path(tmp))
