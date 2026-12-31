"""Original 224 seed pairs and 30 fixed traces, retained in order."""
import random

SEEDS = range(0xC10C0000, 0xC10C00E0)
SHIFT = 1000000007
REPEATS = 5
BATCH = 16


def seeded(seed):
    rng = random.Random(seed)
    streams = []
    for device in rng.sample(range(32), rng.randint(2, 4)):
        rows = []
        tick = rng.randint(-4000, 4000)
        x = rng.choice([rng.randint(10, 100), 2**63 - 100000])
        for epoch in range(rng.randint(1, 3)):
            if epoch:
                x = 2  # Always less than the preceding last sample.
            rows += [f"E {device} {x - 1}", f"M {device} {x} {tick}"]
            for _ in range(rng.randint(1, 4)):
                if rng.randrange(4) == 0:
                    rows.append(f"M {device} {x} {tick}")
                width = rng.randint(2, 300)
                for dx in sorted(rng.choices(range(width + 1), k=rng.randint(1, 4))):
                    rows.append(f"E {device} {x + dx}")
                x += width
                tick += rng.randint(1, 450)
                rows.append(f"M {device} {x} {tick}")
            rows.append(f"E {device} {x + 1}")
            tick += rng.randint(1, 100)
        streams.append(rows)
    # Exercise the large-product route with varying high bits and denominators.
    if seed % 4 == 0:
        device = 31
        used = {int(rows[0].split()[1]) for rows in streams}
        while device in used:
            device -= 1
        width = rng.randrange(2**60, 2**63)
        base = rng.randrange(-3 * 10**18, -10**18)
        end = rng.randrange(10**18, 3 * 10**18)
        points = sorted(rng.randrange(width) for _ in range(6))
        streams.append([f"M {device} 0 {base}", *(f"E {device} {p}" for p in points),
                        f"M {device} {width} {end}"])
    result = []
    while streams:
        rows = rng.choice(streams)
        result.append(rows.pop(0))
        if not rows:
            streams.remove(rows)
    return ";".join(result)


def translate(line):
    rows = []
    for record in line.split(";"):
        words = record.split()
        if words[0] == "M":
            words[3] = str(int(words[3]) + SHIFT)
        rows.append(" ".join(words))
    return ";".join(rows)


def boundaries():
    # Check line recovery, exact limits, invalid records and an unterminated tail.
    maximum = b"M 0 0 1".ljust(65536)
    many = b";".join([b"M 0 0 1"] * 1024)
    cases = [
        (b"", "error Syntax"),
        (b"E 0", "error Syntax"),
        (b"E 0 1;", "error Syntax"),
        (b"M 1 2", "error Syntax"),
        (b"E 0 1 2", "error Syntax"),
        (b"X 1 2", "error Syntax"),
        (b"M +1 01 +2;E 01 001", "ok 0 1\n1 0 0 1 2 0"),
        (b"E 0 -1", "error Range"),
        (b"E 32 0", "error Range"),
        (b"E 31 9223372036854775808", "error Range"),
        (b"E 1 18446744073709551616", "error Range"),
        (b"M 1 1 -4000000000000000001", "error Range"),
        (b"M 1 1 4000000000000000001", "error Range"),
        (b"M 0 1 abc", "error Range"),
        (b"E 1 \xff", "error Encoding"),
        (maximum, "ok 0 0"),
        (maximum + b"x", "error Length"),
        (many, "ok 0 0"),
        (many + b";E 0 0", "error Count"),
        (b"E 0 0;M 0 0 1;M 0 0 2", "error Conflict"),
        (b"M 1 7 4;M 1 8 4", "error Clock"),
        (b"M 0 0 -3000000000000000000;E 0 4000000000000000000;"
         b"M 0 8000000000000000000 2999999999999999999",
         "ok 0 1\n0 0 0 4000000000000000000 0 1"),
        (b"E 5 0;M 5 0 -5", "ok 0 1\n5 0 0 0 -5 0"),
    ]
    return (b"\n".join(s for s, _ in cases),
            "".join(row + "\n" for _, row in cases).encode(), len(cases))


def check_translation(seeds, lines, data):
    # Compare records in place, including every unmapped reason and segment.
    rows = iter(data.decode("ascii").splitlines())
    events = mapped = 0
    subset = []
    for seed, line in zip(seeds, lines, strict=True):
        header = next(rows)
        n = line.count("E ")
        if not header.startswith("ok ") or int(header.split()[2]) != n:
            raise AssertionError(f"seed {seed} invalid header {header!r}")
        original = [next(rows).split() for _ in range(n)]
        subset.append(header)
        subset.extend(" ".join(row) for row in original)
        if next(rows) != header:
            raise AssertionError(f"seed {seed} changed header")
        for fields in original:
            events += 1
            if fields[4] != "-":
                mapped += 1
                fields[4] = str(int(fields[4]) + SHIFT)
            if next(rows).split() != fields:
                raise AssertionError(f"seed {seed} translation mismatch at {fields}")
    if next(rows, None) is not None or not 0 < mapped < events:
        raise AssertionError("unexpected coverage or extra rows")
    return events, mapped, ("\n".join(subset) + "\n").encode()
