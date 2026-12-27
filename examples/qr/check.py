"""Compare both engines to the packed output of Project Nayuki's C API."""

import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
DIGEST = "3a06ced8d23a4999628435b15c5afa966e8598ce329da3e5de0f501794249eed"
ENGINES = ("native", "interpreter")


def expect(condition, message):
    if not condition:
        raise SystemExit(message)


def run(*args, data=b"", status=0):
    proc = subprocess.run(args, input=data, stdout=subprocess.PIPE)
    expect(proc.returncode == status, f"{args} exited {proc.returncode}, expected {status}")
    return proc.stdout


def oracle(upstream):
    rows = [bytes.fromhex(line) for line in (HERE / "expected.hex").read_text().splitlines()]
    raw = b"".join(rows)
    expect(len(rows) == 32 and hashlib.sha256(raw).hexdigest() == DIGEST, "wrong reference")
    for row in rows:
        expect(len(row) == 1 + (row[0] ** 2 + 7) // 8, "bad record length")
    if upstream:
        expect(run("sh", HERE / "reference.sh", upstream) == raw, "C output changed")
    return rows


def compare(rows, output):
    pos = 0
    for case, row in enumerate(rows, 1):
        if row != output[pos:pos + len(row)]:
            return case
        pos += len(row)
    return None if pos == len(output) else len(rows) + 1


def edit(source, old, new):
    expect(source.count(old) == 1, f"expected one occurrence of {old!r}")
    return source.replace(old, new)


def controls(compiler, root, rows):
    source = (root / "fixed.vva").read_text()
    expect(run(compiler, "run", root / "fixed.vva") == b"21\n", "57-byte control failed")
    cases = {
        "alias": (edit(source, "17, &mut grid", "17, &mut data"),
                  "6:56: E_BORROW data conflicts with exclusive borrow"),
        "short": (edit(source, "data = [0u8; 57]", "data = [0u8; 56]"),
                  "6:18: E_TYPE computed dimensions differ"),
        "overwrite": (edit(source, "data[0]", "grid[0]"),
                      "7:5: E_BORROW grid[$] conflicts with shared borrow"),
        "forge": ((root / "forge.vva").read_text(),
                  "4:5: E_PRIVACY field qr::Symbol::grid is private"),
    }
    for name, (code, reason) in cases.items():
        path = root / f"{name}.vva"
        path.write_text(code)
        p = subprocess.run([compiler, "check", path], capture_output=True, text=True)
        expect(p.returncode == 1 and f"{path.name}:{reason}" in p.stderr,
               f"unexpected verdict for {name}\n{p.stderr}")
        print(f"{name} rejected at {reason}", flush=True)

    # Wrong rule: require space left over after all four terminator bits.
    qr = root / "qr.vva"
    qr.write_text(edit(qr.read_text(), "used(segments, v) > 8", "used(segments, v) + 4 >= 8"))
    for engine in ENGINES:
        output = run(compiler, "run", root / "cases.vva", "--entry", "boundary",
                     "--grant", "out", "--engine", engine)
        expect(output == b"\0\0" and compare(rows[:2], output) == 1,
               f"{engine} did not expose the wrong 17-byte refusal")
        print(f"{engine} rejected the exact-fit mistake on case 1", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--upstream", type=Path, help="pinned QR-Code-generator/c directory")
    args = parser.parse_args()
    compiler = args.compiler.resolve()
    rows = oracle(args.upstream)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "qr"
        shutil.copytree(HERE, root, ignore=shutil.ignore_patterns("*.elf"))
        controls(compiler, root, rows)
    for engine in ENGINES:
        print(run(compiler, "test", HERE, "--jobs", "1", "--engine", engine).decode(), end="")
        cli = [compiler, "run", HERE, "--engine", engine]
        payload = bytes(i * 197 % 256 for i in range(7))
        expect(run(*cli, data=payload) == rows[3], "wrong CLI symbol")
        expect(run(*cli, data=bytes(2954), status=1) == b"", "output after CLI refusal")
        output = run(compiler, "run", HERE / "cases.vva", "--grant", "out", "--engine", engine)
        mismatch = compare(rows, output)
        expect(mismatch is None, f"{engine} first mismatch at case {mismatch}")
        print(f"{engine} matched {len(rows)} records, {len(output)} bytes", flush=True)
    print("complete: 64/64 records, 4 CLI checks, 4 compiler refusals, 2 wrong results caught")


if __name__ == "__main__":
    main()
