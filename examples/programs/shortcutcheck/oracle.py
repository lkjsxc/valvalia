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
