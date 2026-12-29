"""Independent specification by offline partition and lookahead."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Result:
    kind: str
    name: str
    first: int
    last: int
    time: int
    reason: str

    def render(self, label):
        return (f"{label} {self.kind} {self.name} {self.first} {self.last}"
                f" {self.time} {self.reason}\n")


def answers(bindings, wait, keys, end, closed=True):
    """Partition at gaps first. Pick the longest match in the whole group.
    Independently find the shortest observation ruling out every extension.
    A suffix can never be decided before the decision that exposed it.
    """
    words = tuple(k for _, k in keys)
    cuts = [0] + [i for i in range(1, len(keys))
                  if keys[i][0] - keys[i-1][0] >= wait] + [len(keys)]
    result = []
    previous = 0
    for first, stop in zip(cuts, cuts[1:]):
        if first == stop:
            continue
        deadline = keys[stop-1][0] + wait
        expiry = min(end, deadline)
        start = first
        while start < stop:
            tail = words[start:stop]
            match = max((p for p in bindings if tail[:len(p)] == p), key=len, default=())
            if match:
                name, kind, width = bindings[match], "action", len(match)
            else:
                name, kind, width = tail[0], "literal", 1
            # For each longer alternative, count how many initial keys
            # agree. The last such alternative fails one key later.
            certain = width
            for candidate in bindings:
                if len(candidate) <= len(match):
                    continue
                common = 0
                for a, b in zip(candidate, tail):
                    if a != b:
                        break
                    common += 1
                certain = max(certain, common + 1)
            if certain > len(tail):
                if not closed and stop == len(keys) and end < deadline:
                    break
                reason = "timeout" if expiry == deadline else "end"
                at = expiry
            else:
                reason = "mismatch" if certain > width else "exact" if match else "unbound"
                at = keys[start + certain - 1][0]
            previous = max(previous, at)
            result.append(Result(kind, name, start+1, start+width, previous, reason))
            start += width
    return result


def differences(left, right, count, previous=0):
    def expand(trace):
        positions = {}
        for r in trace:
            for i in range(r.first, r.last + 1):
                assert i not in positions
                positions[i] = (r.kind, r.name, r.first, r.last, r.time)
        assert list(positions) == list(range(1, len(positions)+1))
        return positions

    a, b = expand(left), expand(right)
    first = "none"
    timing = ""
    for i in range(1, count + 1):
        if first == "none" and a[i][:4] != b[i][:4]:
            first = str(i)
        if i > previous and a[i][4] != b[i][4]:
            timing += f"timing {i} {a[i][4]} {b[i][4]}\n"
    return f"first {first}\n" + timing


OLD = ("old", 2, {("g",): "go", ("g", "g"): "top", ("g", "x"): "cross"})
NEW = ("new", 2, {("g",): "go", ("x", "g"): "back"})


def document(maps, keys, end):
    text = ""
    for label, wait, bindings in maps:
        text += f"map {label} {wait}\n"
        for sequence, action in bindings.items():
            text += f"bind {action} {' '.join(sequence)}\n"
    text += "".join(f"key {time} {key}\n" for time, key in keys)
    return text + f"end {end}"


def paired(keys, end, maps=(OLD, NEW)):
    result = ""
    traces = []
    for label, wait, bindings in maps:
        trace = answers(bindings, wait, keys, end)
        traces.append(trace)
        result += "".join(r.render(label) for r in trace)
    return document(maps, keys, end), result + differences(*traces, len(keys))


def exhaustive():
    from itertools import product, accumulate
    count = 0
    for n in range(1, 5):
        for words in product("gx", repeat=n):
            for gaps in product(range(4), repeat=n-1):
                keys = list(zip(accumulate(gaps, initial=0), words))
                yield paired(keys, keys[-1][0] + 3)
                count += 1
    assert count == 1170


def batched(events, end, maps=(OLD, NEW), audit=False, stale=False):
    """Expected progress from a fresh replay, discarding every open tail."""
    mode = "delivery" if audit else "batches"
    body = f"show {mode}\n" + document(maps, [], 0).rsplit("end ", 1)[0]
    keys = []
    passes = []
    now = sent = 0
    for event in [*events, None]:
        if isinstance(event, tuple):
            now, word = event
            keys.append(event)
            body += f"key {now} {word}\n"
            continue
        if event == "pass" or sent != len(keys):
            sent = len(keys)
            passes.append(("keys", sent, now))
        if event == "pass":
            body += "pass\n"
        elif event is not None:
            now = event
            body += f"advance {now}\n"
            passes.append(("advance", sent, now))
        elif end is None:
            body += "cancel"
        else:
            body += f"end {end}"
            passes.append(("end", sent, end))

    text = ""
    if audit:
        text = f"script @id maps 1 {maps[0][0]} 2 {maps[1][0]}\n"
    through = 0
    logs = [[], []]
    for step, (kind, n, at) in enumerate(passes, 1):
        if audit:
            if step > 1:
                text += "reject stale pass\n"
            elif stale:
                text += "reject cancelled script\n"
            text += "reject duplicate map range deadline\nretry saved\n"
        text += f"pass {step} {kind} {at}\n"
        for i, (label, wait, bindings) in enumerate(maps):
            rows = answers(bindings, wait, keys[:n], at, kind == "end")
            cut = len(logs[i])
            assert logs[i] == rows[:cut]
            next_key = 1 + sum(r.last - r.first + 1 for r in rows)
            expiry = "-" if next_key > n else str(keys[n-1][0] + wait)
            text += f"{label} next {next_key} seen {n} expiry {expiry}\n"
            text += "".join(r.render(label) for r in rows[cut:])
            logs[i] = rows
        if audit:
            text += "reject published\n"
        common = min(log[-1].last if log else 0 for log in logs)
        assert through <= common <= n
        text += f"settled {common}\n" + differences(*logs, common, through)
        through = common
    if end is None:
        text += "cancelled\n"
    else:
        assert through == len(keys)
    return body, text


FAILED = (
    ("left", 5, {tuple("abc"): "three", ("a",): "one", tuple("bd"): "pair"}),
    ("right", 7, {tuple("abc"): "three", ("b",): "bit"}),
)


def splits():
    for maps, keys, end in [
        ((OLD, NEW), [(0, "g"), (1, "x"), (2, "g")], 3),
        ((OLD, NEW), [(0, "g"), (2, "g")], 6),
        (FAILED, [(0, "a"), (1, "b"), (3, "d"), (3, "a")], 9),
        (FAILED, [(0, "a"), (1, "b"), (5, "c")], 10),
        (FAILED, [], 0),
    ]:
        for i in range(len(keys) + 1):
            yield batched([*keys[:i], "pass", *keys[i:]], end, maps)
