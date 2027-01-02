"""Synthetic recorder runs with known times and event identities."""
import random
from chunks import chunked, good
from points import MAX


def interleave(rng, streams):
    records, events = [], []
    offset = 0
    while streams:
        stream = rng.choice(streams)
        item = stream.pop(0)
        if not stream:
            streams.remove(stream)
        if isinstance(item, str):
            record = item
        else:
            d, epoch, x, tick, seg = item
            record = f"E {d} {x}"
            events.append((tick, d, len(events), epoch, x, seg, offset))
        offset += len(record) + 1
        records.append(record)
    events.sort(key=lambda e: (MAX if e[0] is None else e[0], e[1], e[2]))
    return records, events


def event_rows(events, resets, framed):
    rows = [f"ok {resets} {len(events)}"]
    for t, d, ordinal, epoch, x, seg, pos in events:
        tag = f" @{pos}" if framed else ""
        rows.append(f"{d} {ordinal} {epoch} {x} {t if t is not None else '-'} {seg}{tag}")
    return "\n".join(rows)+"\n"


def merge_case(seed):
    rng = random.Random(seed)
    a, b, c, d = rng.sample(range(32), 4)
    streams = []
    for dev in (a, b):
        times = sorted([5, 5, *rng.choices(range(3, 10), k=rng.randint(0, 2))])
        streams.append([(dev, 0, 0, None, "before"), f"M {dev} 3 -2", f"M {dev} 3 -2",
                        *((dev, 0, t, t-5, 1) for t in times), f"M {dev} 9 4",
                        (dev, 0, 10, None, "after")])
    streams += [[(c, 0, 1, None, "unanchored")],
                [f"M {d} 12 0", (d, 0, 12, 0, 0), (d, 1, 1, 6, 0), f"M {d} 1 6"]]
    raw, events = interleave(rng, streams)
    rows = event_rows(events, 1, True)
    for run in range(1, len(events)+1):
        data = (";".join([*raw, f"R {run}"])).encode()
        yield chunked(seed, data, rng), good(seed, data, rows)


def merge_batches():
    for first in range(71000, 71064, 4):
        runs = [item for seed in range(first, first + 4) for item in merge_case(seed)]
        data, answers = zip(*runs)
        yield f"merge-{first}-{first+3}", b"".join(data), len(runs), 0, b"".join(answers)
    yield ("merge-empty", b"R 1\nM 0 1 3;R 1024\nR 0\nR 1025\nR 1;R 2\n", 5, 2,
           b"ok 0 0\nok 0 0\nerror Range\nerror Range\nerror Syntax\n")


def audit_runs(data, output):
    """Every requested width must produce the same event rows for its session."""
    rows = iter(output.splitlines())
    observed, sizes, streams = {}, {}, {}
    for frame in data.splitlines():
        name, records = frame.split(b":", 1)
        width = int(records.replace(b"|", b"").rsplit(b";R ", 1)[1])
        assert next(rows).split()[1] == name[1:]
        header = next(rows)
        size = int(header.split()[2])
        events = [next(rows) for _ in range(size)]
        assert (header, events) == streams.setdefault(name, (header, events))
        observed.setdefault(name, []).append(width)
        sizes[name] = size
    assert next(rows, None) is None
    assert all(widths == list(range(1, sizes[name]+1)) for name, widths in observed.items())
    return {"interleaved": len(streams), "widths": len(data.splitlines())}
