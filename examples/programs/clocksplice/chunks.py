"""Fragment a logical session without moving source byte positions."""
import random


def frame(sid, data, cuts, lf=True):
    positions = [0, *sorted(cuts), len(data)]
    pieces = [data[a:b] for a, b in zip(positions, positions[1:])]
    return f"@{sid}:".encode() + b"|".join(pieces) + (b"\n" if lf else b"")


def chunked(sid, data, rng, lf=True):
    cuts = rng.choices(range(len(data) + 1), k=rng.randint(1, 25))
    return frame(sid, data, cuts, lf)


def good(sid, data, rows):
    records = data.split(b";")
    return (f"session {sid} {len(data)} {len(records)} {max(map(len, records))}\n" + rows).encode()


def bad(sid, offset, reason):
    return f"error {sid} {offset} {reason}\n".encode()


def chunk_batches():
    first = b"M 0 10 -3;E 0 11;M 0 12 0"
    second = b"E 2 17;M 2"
    for sid, data in [(31, first), (32, second)]:
        # Both empty fragments and a final physical line without LF are valid.
        rows = [frame(sid, data, [i], lf=i < len(data)) for i in range(len(data)+1)]
        expected = (good(sid, data, "ok 0 1\n0 0 0 11 -1 1 @10\n") if sid == 31
                    else bad(sid, second.index(b"M"), "Syntax"))
        yield f"splits-{sid}", b"".join(rows), len(rows), 0 if sid == 31 else 2, expected * len(rows)

    rng = random.Random(31000)
    data = b"  M 5 7 -2; E 5 7 ;E 5 2;M 5 2 3;M 5 2 3"
    offset = data.index(b";") + 1
    other = data.index(b";", offset) + 1
    wide = b"E 31 9223372036854775807".ljust(256)
    controls = [
        (data, f"ok 1 2\n5 0 0 7 -2 0 @{offset}\n5 1 1 2 3 0 @{other}\n"),
        (wide, "ok 0 1\n31 0 0 9223372036854775807 - unanchored @0\n"),
        (wide + b" ", (256, "Length")),
        (b"E 0 1;M 0 4", (6, "Syntax")),
        (b"M 0 2 1;E 0 2;M 0 2 3", (14, "Conflict")),
        (b"M 2 3 6;M 2 1 6", (8, "Clock")),
        (b"M 0 1 0;E 32 0", (8, "Range")),
        (b"E 0 0;E 1 \xff", (10, "Encoding")),
        (b"E 3 1;", (6, "Syntax")),
        (b"M 3 12 5;P 3 0 12", "ok 0 0\np 0 3 0 12 5 0\n"),
    ]
    packets, expected = [], []
    for i in range(80):
        sid = i + 31000
        raw, result = controls[i % len(controls)]
        packets.append(chunked(sid, raw, rng, i != 79))
        expected.append(bad(sid, *result) if isinstance(result, tuple) else good(sid, raw, result))
    yield "schedules-31000", b"".join(packets), len(packets), 2, b"".join(expected)


def chunk_limits():
    # Shift length and encoding faults away from the beginning of the frame.
    mark = b"M 2 0 1"
    prefix = mark + b";"
    many = b";".join([mark] * 1024)
    exact = b";".join([mark.ljust(255)] * 256) + b" "
    if len(exact) != 65536:
        raise AssertionError("session boundary changed")
    cases = [
        (prefix + b"E 2 0".ljust(256), f"ok 0 1\n2 0 0 0 1 0 @{len(prefix)}\n"),
        (prefix + b"E 2 0".ljust(257), (len(prefix) + 256, "Length")),
        (many, "ok 0 0\n"), (many+b";E 2 0", (len(many)+1, "Count")),
        (exact, "ok 0 0\n"), (exact+b" ", (len(exact), "Length")),
        (b"", (0, "Syntax")), (b"E 0 1;M 1 2 -", (6, "Range")),
    ]
    payload, answers = [], []
    for i, (data, result) in enumerate(cases):
        sid = 32000 + i
        cuts = [0, len(data)//2, len(data)] + list(range(4093, len(data), 4096))
        payload.append(frame(sid, data, cuts))
        answers.append(bad(sid, *result) if isinstance(result, tuple) else good(sid, data, result))
    yield "chunk-limits", b"".join(payload), len(payload), 2, b"".join(answers)


def frame_errors():
    # Session IDs have one to twenty digits. A bad header has no usable ID.
    invalid = [b"@", b"@:", b"@-1:E 0 2", b"@0", b"@1|2:E 1 3",
               b"@+1:E 0 1", b"@18446744073709551616:E 0 1", b"@" + b"0"*21 + b":E 1 0"]
    sid = 2**64 - 1
    cases = [(s, b"error - 0 Session\n") for s in invalid]
    cases += [
        (b"@0001:E 0 1", good(1, b"E 0 1", "ok 0 1\n0 0 0 1 - unanchored @0\n")),
        (frame(sid, b"M 2 0 -1", [0, 0, 5, 8], False), good(sid, b"M 2 0 -1", "ok 0 0\n")),
        (b"@3:M 2 0;E 2 \xff", bad(3, 0, "Syntax")),
        (b"@4:" + b" "*256 + b"\xff", bad(4, 256, "Length")),
        (b"@5:  |\xff" + b" "*256, bad(5, 2, "Encoding")),
        (b"M 2 0;E 2 \xff", b"error Encoding\n"),
        (b"M 0 1 1;E 0 1", b"ok 0 1\n0 0 0 1 1 0\n"),
        (b"@6:|E| |3| |2||", good(6, b"E 3 2", "ok 0 1\n3 0 0 2 - unanchored @0\n")),
    ]
    packets, answers = zip(*cases)
    yield "framing", b"\n".join(packets), len(packets), 2, b"".join(answers)
