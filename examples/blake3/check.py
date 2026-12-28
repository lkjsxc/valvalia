"""Compare both valvalia engines with the published BLAKE3 test vectors."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PINS = {
    "reference_impl.vva": "6e89a18be72e3c4d838644e1796e04d896cb4a16bd7bb803d4380d7a363fbfd2",
    "test_vectors.json": "dcb91ea8accc77e6d6e632af7cdc1a99a9f3ae78cf648da595c7d064db32f624",
}
MODES = ("hash", "keyed_hash", "derive_key")
RECORD = 32 + 131 + 131


def vectors():
    for name, digest in PINS.items():
        if hashlib.sha256((HERE / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"wrong SHA-256 for {name}")
    rows = json.loads((HERE / "test_vectors.json").read_bytes())["cases"]
    return [(row["input_len"], mode, bytes.fromhex(row[mode]))
            for row in rows for mode in MODES]


def compare(records, expected):
    if len(records) != len(expected) * RECORD:
        raise ValueError(f"wrong byte count {len(records)}, expected {len(expected) * RECORD}")
    for i, (length, mode, wanted) in enumerate(expected):
        record = records[i * RECORD:(i + 1) * RECORD]
        digest, extended, short = record[:32], record[32:163], record[163:]
        if digest != wanted[:32] or extended != wanted:
            raise ValueError(f"{length} bytes, {mode} mismatch")
        if short != wanted[:32] + bytes(99) or short == wanted:
            raise ValueError(f"{length} bytes, {mode} failed to distinguish short writer")


def main(compiler):
    expected = vectors()
    if len(expected) != 105:
        raise ValueError("expected 35 lengths and three modes")
    for engine in ("native", "interpreter"):
        print(f"running {engine}", flush=True)
        data = subprocess.check_output(
            [compiler, "run", HERE / "vectors.vva", "--engine", engine,
             "--no-store", "--grant", "output"], stdin=subprocess.DEVNULL)
        compare(data, expected)
        print(f"{engine} matched 105 pairs and rejected 105 short writes", flush=True)
        yield engine


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python3 examples/blake3/check.py COMPILER")
    completed = []
    try:
        completed.extend(main(Path(sys.argv[1]).resolve()))
        if len(completed) != 2:
            raise ValueError("missing engine")
    except Exception as error:
        sys.exit(f"failed after {len(completed)}/2 engines {completed}, {error}")
    print("complete 2/2 engines, 210 output pairs and 210 short writes checked")
