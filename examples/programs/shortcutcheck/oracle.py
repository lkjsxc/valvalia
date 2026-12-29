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


def answers(bindings, wait, keys, end):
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
                reason = "timeout" if expiry == deadline else "end"
                at = expiry
            else:
                reason = "mismatch" if certain > width else "exact" if match else "unbound"
                at = keys[start + certain - 1][0]
            previous = max(previous, at)
            result.append(Result(kind, name, start+1, start+width, previous, reason))
            start += width
    return result


def differences(left, right, count):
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
        if a[i][4] != b[i][4]:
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
