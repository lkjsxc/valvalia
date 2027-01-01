"""Verify ownership, source positions, sort keys and ordinals from raw rows."""
from collections import Counter


def audit_recording(frame, answer):
    header, fragments = frame[1:].split(b":", 1)
    raw = fragments.replace(b"|", b"")
    records = raw.split(b";")
    fields = answer[0].split()
    assert fields == [b"session", header, str(len(raw)).encode(), str(len(records)).encode(),
                      str(max(map(len, records))).encode()]
    pos = 0
    devices = {}
    original = []
    for record in records:
        words = record.split()
        if words[0] in (b"M", b"E"):
            d, sample = map(int, words[1:3])
            previous, epoch = devices.get(d, (0, 0))
            epoch += int(sample < previous)
            devices[d] = sample, epoch
            if words[0] == b"E":
                original.append((d, epoch, sample, pos))
        pos += len(record)+1
    resets = sum(epoch for _, epoch in devices.values())
    assert answer[1] == f"ok {resets} {len(original)}".encode()
    mapped, order, observed = [], [], []
    for row in answer[2:2+len(original)]:
        d, n, e, x, t, seg, offset = row.split()
        d, n, e, x = map(int, (d, n, e, x))
        observed.append(n)
        assert offset.startswith(b"@") and original[n] == (d, e, x, int(offset[1:]))
        if t == b"-":
            assert seg in (b"before", b"after", b"unanchored")
            order.append((1, 0, d, n))
        else:
            order.append((0, int(t), d, n))
            mapped.append((int(t), d, n))
    assert sorted(observed) == list(range(len(original)))
    assert sorted(order) == order
    assert len(answer) == 2 + len(original)
    return {"sessions": 1, "events": len(original), "mapped": len(mapped),
            "unmapped": len(original)-len(mapped),
            "devices": len(devices), "records": len(records), "buffer": max(map(len, records)),
            "session_bytes": len(raw)}


def audit_batch(data, output):
    totals = Counter()
    peaks = Counter()
    answers = []
    for row in output.splitlines():
        if row.startswith(b"session "):
            answers.append([])
        answers[-1].append(row)
    for frame, answer in zip(data.splitlines(), answers, strict=True):
        run = audit_recording(frame, answer)
        totals.update(run)
        peaks |= Counter(run)
    if not totals["sessions"]:
        raise AssertionError("missing sessions")
    return {**totals, **{"peak_"+k: v for k, v in peaks.items()}}
