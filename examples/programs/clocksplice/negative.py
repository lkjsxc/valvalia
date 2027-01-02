"""A second, negative translation of each original acquisition."""
from points import LIMIT, original_rows
from regression import BATCH, SEEDS, seeded

NEGATIVE = -1000000009


def negative_case(seed):
    trace = seeded(seed)
    translated = []
    for record in trace.split(";"):
        parts = record.split()
        if parts[0] == "M":
            value = int(parts[3]) + NEGATIVE
            if not -LIMIT <= value <= LIMIT:
                raise ValueError(f"unrepresentable translation at {seed}")
            parts[3] = str(value)
        translated.append(" ".join(parts))
    # Translate already-rounded original answers. Check every other field
    # against a second calculation using translated markers before rounding.
    rows = original_rows(trace)
    for i in range(1, len(rows)):
        parts = rows[i].split()
        if parts[4] != "-":
            parts[4] = str(int(parts[4]) + NEGATIVE)
        rows[i] = " ".join(parts)
    data = ";".join(translated)
    if rows != original_rows(data):
        raise AssertionError(f"translation changed an event at {seed}")
    return data + "\n", "\n".join(rows) + "\n"


def negative_batches():
    for start in range(0, len(SEEDS), BATCH):
        seeds = SEEDS[start:start+BATCH]
        raw, rows = zip(*(negative_case(s) for s in seeds))
        yield (f"negative-{seeds.start}-{seeds.stop-1}", "".join(raw).encode(), len(seeds),
               0, "".join(rows).encode())
