"""Compare Signal Peak with scalar Python sums on one valvalia engine."""

import argparse
import os
from pathlib import Path
import random
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
COMPILER = os.environ.get("VALVALIA_COMPILER", "valvalia")
WIDTHS = (1, 7, 8, 15, 16, 17, 31, 32, 33)
TAIL = ([0] * 17 + [255], [0] * 16 + [1])


def cases():
    yield TAIL
    for line in (HERE / "demo.txt").read_text().splitlines():
        left, right = line.split("|")
        yield list(map(int, left.split())), list(map(int, right.split()))
    rng = random.Random(422030)
    for width in WIDTHS:
        size = 256 if width == 33 else width + 19
        yield ([rng.randrange(256) for _ in range(size)],
               [rng.randrange(-128, 128) for _ in range(width)])
        yield [255] * width, [-128] * width
        yield [255] * (width + 1), [127] * width
    yield list(range(256)), [1]


def oracle(signal, weights):
    scores = [sum(signal[start + k] * w for k, w in enumerate(weights))
              for start in range(len(signal) - len(weights) + 1)]
    peak = scores.index(max(scores)) if scores else "none"
    return f"{scores} | {peak}\n"


def run(root, engine, data):
    command = [COMPILER, "run", root / "main.vva", "--engine", engine,
               "--grant", "input", "--grant", "out"]
    return subprocess.run(command, input=data, stdout=subprocess.PIPE,
                          text=True, check=True).stdout


def check_contract():
    subprocess.run([COMPILER, "check", HERE / "equal.vva"], check=True)
    bad = subprocess.run([COMPILER, "check", HERE / "unequal.vva"],
                         text=True, capture_output=True)
    diagnostic = ("unequal.vva:6:5: E_CONTRACT cannot prove precondition of "
                  "`kernel::score`: arg0.len() == arg1.len()")
    if bad.returncode != 1 or diagnostic not in bad.stderr:
        raise SystemExit(f"unexpected contract verdict: {bad}")


def first_difference(root, engine, batch):
    data = "".join(f"{' '.join(map(str, x))} | {' '.join(map(str, w))}\n"
                   for x, w in batch)
    lines = run(root, engine, data).splitlines(keepends=True)
    if len(lines) != len(batch):
        raise SystemExit(f"expected {len(batch)} rows, got {len(lines)}")
    for number, ((x, w), line) in enumerate(zip(batch, lines), 1):
        expected = oracle(x, w)
        if line != expected:
            return number, expected, line
    return None


def check_tail(engine):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        shutil.copy(HERE / "main.vva", root)
        source = (HERE / "kernel.vva").read_text()
        dot = "std::simd::i32_dot_u8_i8(window, weights)"
        wrong = """if window.len() == 17 {
        return std::simd::i32_dot_u8_i8(&window[..16], &weights[..16]);
    }
    """
        (root / "kernel.vva").write_text(source.replace(dot, wrong + dot))
        difference = first_difference(root, engine, [TAIL])
        if difference != (1, "[0, 255] | 1\n", "[0, 0] | 0\n"):
            raise SystemExit(f"unexpected dropped-tail result: {difference!r}")
        print(f"{engine} dropped tail rejected: expected [0, 255] | 1, got [0, 0] | 0")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("interpreter", "native"))
    engine = parser.parse_args().engine
    check_contract()
    batch = list(cases())
    if len(batch) != 32:
        raise SystemExit("expected a full batch of 32 cases")
    difference = first_difference(HERE, engine, batch)
    if difference:
        number, expected, line = difference
        raise SystemExit(f"case {number}: expected {expected!r}, got {line!r}")
    invalid = ["", "1", "| 1", "1 |", "1 | 1 | 2", "-1 | 1", "256 | 1",
               "1 | -129", "1 | 128", "0 " * 257 + "| 1", "1 | " + "0 " * 34]
    if run(HERE, engine, "\n".join(invalid) + "\n") != "invalid\n" * len(invalid):
        raise SystemExit("invalid line handling failed")
    if run(HERE, engine, "1 | 1\n" * 33) != "invalid batch\n":
        raise SystemExit("accepted more than 32 cases")
    check_tail(engine)
    count = sum(max(0, len(x) - len(w) + 1) for x, w in batch)
    print(f"{engine} complete: {len(batch)}/32 cases, {count} scores, "
          f"{len(invalid)} invalid lines, 1 oversized batch, 2 contract checks, 1 mutant")


if __name__ == "__main__":
    main()
