"""Independent three-frame qualification. Keep complete audit records."""
from itertools import product
import sys

from check import HERE, WORK, COMPILER, FLAGS, GRANTS, compare, run
from oracle import encode, follow


def grid():
    positions = [[(x, x, 0) for x in range(3) if bits & (1 << x)] for bits in range(8)]
    for radius in range(3):
        for rows in product(positions, repeat=3):
            expected = follow(rows, radius, "audit")
            yield encode(f"audit {radius}", rows), expected
            yield encode(f"audit {radius}", [row[::-1] for row in rows]), expected


def qualify(engine):
    assert engine in ("interpreter", "native")
    WORK.mkdir(parents=True, exist_ok=True)
    records = list(grid())
    assert len(records) == 3072
    data = "".join(line + "\n" for line, _ in records).encode()
    expected = "".join(want + ".\n" for _, want in records).encode()
    (WORK / "grid.in").write_bytes(data)
    (WORK / "grid.out").write_bytes(expected)
    rust = WORK / "reference-grid"
    run(["rustc", "--edition=2021", "-O", HERE / "reference.rs", "-o", rust])
    compare("rust-grid", run([rust], data), expected, records)
    cmd = [COMPILER, "run", HERE / "main.vva", *FLAGS, "--engine", engine, *GRANTS]
    print(f"comparing {engine} on {len(records)} inputs", flush=True)
    compare(engine + "-grid", run(cmd, data, 1500), expected, records)
    print(f"PASS {engine} 1536 movies in both row orders, {len(expected)} bytes agree with Rust and Python")


if __name__ == "__main__":
    qualify(sys.argv[1])
