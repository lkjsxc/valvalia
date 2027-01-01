"""Held-out multi-recorder sessions. Seed the order separately from chunk cuts."""
import random
from chunks import chunked, good
from drift import flags_for
from intervals import interval_answer
from inverse import inverse_answer
from points import placement
from joins import cartesian
from streams import event_rows, interleave

NEGATIVE = -1000000009


def held_case(seed, shift):
    rng = random.Random(seed)
    count = 32 if seed % 16 == 0 else rng.randint(2, 12)
    devices = rng.sample(range(32), count)
    a, b = devices[:2]
    start = rng.randint(-300, 300) + shift
    streams = []
    for d in devices:
        base = start if d in (a, b) else start+rng.randint(-8, 8)
        marks = [(2, base), (8, base+3), (14, base+rng.randint(10, 16))]
        reset = [(1, base+20), (7, base+24)]
        if d == a:
            first, second = marks, reset

        def event(x, epoch=0):
            value, seg = placement(reset if epoch else marks, x).split()
            return d, epoch, x, None if value == "-" else int(value), seg

        streams.append([event(0), f"M {d} 2 {base}", event(3), event(3), event(7),
                        f"M {d} 8 {base+3}", f"M {d} 8 {base+3}", event(10),
                        f"M {d} 14 {marks[-1][1]}", event(15), event(0, 1),
                        f"M {d} 1 {base+20}", event(4, 1), f"M {d} 7 {base+24}", event(8, 1)])
    records, events = interleave(rng, streams)
    tolerance = rng.randrange(4)
    limit = rng.choice([2, 4, 8, 32])
    records.extend(["D 1 2", f"R {rng.randint(1, len(events))}", f"P {a} 1 2",
                    f"I {a} 0 0 0 16", f"V {a} 0 {start} {start+3}",
                    f"J {a} {b} {tolerance} {limit}"])
    data = ";".join(records).encode()
    rows = event_rows(events, count, True)
    rows += f"p 0 {a} 1 2 {placement(second, 2)}\n"
    rows += "\n".join(interval_answer(1, a, 0, 0, 0, 16, first, flags_for(first, 1, 2))) + "\n"
    rows += f"v 2 {a} 0 {start} {start+3} {inverse_answer(first, start, start+3)}\n"
    rows += cartesian(events, a, b, tolerance, limit, 3)
    if len(records) > 1024 or len(data) > 65536 or len(events) != count * 9:
        raise AssertionError("bad recording shape")
    return chunked(seed, data, random.Random(seed+shift)), good(seed, data, rows)


def held_batches():
    for first in range(101000, 101064, 4):
        cases = [held_case(s, shift) for s in range(first, first+4)
                 for shift in (0, 1000000007, NEGATIVE)]
        data, answers = zip(*cases)
        yield f"held-{first}-{first+3}", b"".join(data), len(cases), 0, b"".join(answers)


def translated(rows, delta):
    """Compare geometry after a shift. Audit source offsets separately."""
    result = []
    for line in rows:
        fields = line.split()
        shifted = ()
        if fields[0].isdigit():
            assert fields.pop().startswith(b"@")
            if fields[4] != b"-":
                shifted = (4,)
        elif fields[0] == b"piece":
            shifted = (3, 4)
        elif fields[0] == b"p":
            shifted = (5,)
        elif fields[0] == b"v":
            shifted = (4, 5)
        for i in shifted:
            fields[i] = str(int(fields[i]) - delta).encode()
        result.append(fields)
    return result


def audit_shifts(output):
    groups = []
    for row in output.splitlines():
        if row.startswith(b"session "):
            groups.append((row.split()[1], []))
        else:
            groups[-1][1].append(row)
    assert groups and len(groups) % 3 == 0
    for i in range(0, len(groups), 3):
        (sid, base), (plus_id, plus), (minus_id, minus) = groups[i:i+3]
        assert sid == plus_id == minus_id
        source = translated(base, 0)
        if source != translated(plus, 1000000007) or source != translated(minus, NEGATIVE):
            raise AssertionError("held recording changed beyond its tick translation")
    return {"held": len(groups) // 3, "translations": len(groups) // 3 * 2}


def alter(output, lost):
    """Change exactly one mapped tick or remove the first emitted match."""
    rows = output.splitlines()
    for index, row in enumerate(rows):
        fields = row.split()
        if lost and fields[0] == b"match":
            del rows[index]
            break
        if not lost and fields[0].isdigit() and fields[4] != b"-":
            fields[4] = str(int(fields[4])+1).encode()
            rows[index] = b" ".join(fields)
            break
    else:
        raise AssertionError("no qualifying row to change")
    return b"\n".join(rows) + b"\n"
