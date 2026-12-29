"""Gather one tap from each eligible input, working backwards in output time."""
from dataclasses import dataclass, field


@dataclass
class Track:
    key: str
    start: int
    left: str
    right: str
    data: list
    changes: list = field(default_factory=list)

    def active(self, channel, t):
        initial = (self.left, self.right)[channel]
        return max(((when, name) for when, side, name in self.changes
                    if side == channel and when <= t), default=(-1, initial))[1]


def sheet(filters, tracks):
    rows = ["filter " + k + " " + " ".join(map(str, v)) for k, v in filters.items()]
    for tr in tracks:
        rows.append(f"track {tr.key} {tr.start} {tr.left} {tr.right} " +
                    " ".join(map(str, tr.data)))
        for when, side, name in tr.changes:
            rows.append(f"change {tr.key} {when} {'LR'[side]} {name}")
    return "\n".join(rows)


def gather(filters, tracks, channel):
    end = max((t + len(filters[tr.active(channel, t)]) for tr in tracks
               for t in range(tr.start, tr.start + len(tr.data))), default=0)
    values = []
    for pos in range(end):
        total = 0
        for tr in tracks:
            for t in range(min(pos, tr.start + len(tr.data) - 1), max(tr.start, pos - 63) - 1, -1):
                response = filters[tr.active(channel, t)]
                delay = pos - t
                if delay < len(response):
                    total += tr.data[t - tr.start] * response[delay]
        values.append(total)
    return values


def level(total):
    raw = (abs(total) // 256) * (-1 if total < 0 else 1)
    return max(-32768, min(32767, raw)), not -32768 <= raw <= 32767


def mono(totals):
    clipped = sum(level(x)[1] for x in totals)
    return "".join(f"{x} {level(x)[0]}\n" for x in totals) + f"frames {len(totals)} clips {clipped}\n"


def frames(filters, tracks):
    from itertools import zip_longest
    return list(zip_longest(*(gather(filters, tracks, c) for c in range(2)), fillvalue=0))


def stereo(sums):
    clips = [sum(level(row[c])[1] for row in sums) for c in range(2)]
    return "".join(f"{l} {r} {level(l)[0]} {level(r)[0]}\n" for l, r in sums) + (
        f"frames {len(sums)} clips {clips[0]} {clips[1]}\n")


def wav(sums):
    import struct
    data = b"".join(struct.pack("<hh", level(l)[0], level(r)[0]) for l, r in sums)
    header = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", len(data)+36, b"WAVE",
                         b"fmt ", 16, 1, 2, 8000, 32000, 4, 16, b"data", len(data))
    return (header + data).hex() + "\n"


def decode(blob, expected):
    import io
    import wave
    binary = bytes.fromhex(blob.decode())
    with wave.open(io.BytesIO(binary), "rb") as sound:
        assert sound.getparams()[:4] == (2, 2, 8000, (len(expected)-44)//4)
        assert sound.getcomptype() == "NONE"
        assert sound.readframes(sound.getnframes()+1) == expected[44:]
    assert binary[:44] == expected[:44]
