"""Check byte limits before parsing and the highest usable rule and scan bits."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from check import FLAGS, GRANTS, HERE, ROOT, V, compare, execute
from oracle import expected


def full_script():
    lines = ["product A123456789012345 1".ljust(128),
             "product A1234567890123456 1",
             "product TOOLONG 1".ljust(129)]
    lines.extend(f"product p{i} 1000000" for i in range(64))
    lines.extend(["product big 1000001", "scan 1 TOOLONG", "void 1 65537"])
    lines.extend(f"scan 1 p{i}" for i in range(10))
    lines.extend(f"single S{i} p{i} 1000000 1000000" for i in range(7))
    lines.extend(["pair P p8 p9 2000000", "single X p7 1",
                  "single Y p7 1 1000001", "price 1", "hold 1", "coupons",
                  "answer 1 65536 1 65536 65536", "begin 2 3", "deliver 3"])
    # At EOF both a reservation and a partially delivered batch need closing.
    prefix = "\n".join(lines) + "\n"
    rows, more = divmod(65536 - len(prefix), 129)
    return prefix + (" " * 128 + "\n") * rows + " " * more


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    args = parser.parse_args()
    script = full_script()
    raw = script.encode()
    assert len(raw) == 65536
    cases = [(raw, expected(script)), (raw + b"\n", "error 0 0 size\n"),
             (b"product apple 100\nscan 1 apple\n\xff", "error 0 0 utf8\n")]
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as work:
        ir = Path(work) / "till.vvair"
        rust = Path(work) / "comparison"
        execute(["rustc", "--edition=2021", HERE / "comparison.rs", "-o", rust])
        execute([V, "ir", HERE / "main.vva", *FLAGS, "-o", ir])
        cmd = [V, "run", ir, *FLAGS, "--engine", args.engine, *GRANTS, "--grant", "threads=1"]
        for label, command in [("Rust", [rust]), (args.engine, cmd)]:
            for data, want in cases:
                result = subprocess.run(command, input=data, stdout=subprocess.PIPE,
                                        timeout=45, check=True)
                compare(label, want, result.stdout.decode())
            print(f"PASS {label} 65536 bytes, overflow and invalid UTF-8")


if __name__ == "__main__":
    main()
