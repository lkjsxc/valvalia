"""Compare frame decisions, work counters and timed regions on one engine."""
from pathlib import Path

HERE = Path(__file__).resolve().parent


def compare(engine, run, compiler, flags, grants, rust, work):
    data = (HERE / "speed.txt").read_bytes()
    reference = run([rust, "--speed"], data).decode().split(".\n")[:-1]
    cmd = [compiler, "run", HERE / "speed.vva", *flags, *grants, "--grant", "timer",
           "--engine", engine]
    got = run(cmd, data)
    (work / (engine + "-speed")).write_bytes(got)
    expected = (HERE / "speed.out").read_text().split(".\n")[:-1]
    lines = []
    for label, block, other, want in zip(
            ("sparse", "crossing", "dense", "empty"),
            got.decode().split(".\n")[:-1], reference, expected, strict=True):
        rows = block.splitlines()
        frames = rows[:-2]
        witness = other.splitlines()
        assert frames == witness[:-1] == want.splitlines()[:-2], (frames, witness, want)
        rust_fields = witness[-1].split()
        for k, line in enumerate(rows[-2:]):
            method, nanos, *counts = line.split()
            assert [method, *counts] == want.splitlines()[k-2].split(), (line, want)
            if k:
                assert counts[1:4] == rust_fields[3:], (line, rust_fields)
            assert int(nanos) > 0 and int(rust_fields[k+1]) > 0
            lines.append(f"{label} {method} {engine} {nanos} rust {rust_fields[k+1]} "
                         + " ".join(counts))
    (work / (engine + "-times")).write_text("\n".join(lines) + "\n")
    print("\n".join(lines), flush=True)
