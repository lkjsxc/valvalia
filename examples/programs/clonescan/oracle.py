"""An interval oracle. The relation is defined without a name lookup table."""
import itertools


def compatible(a, b):
    names = []
    for x, y in zip(a, b, strict=True):
        if x[0] != y[0]:
            return False
        if x[0] == "name":
            names.append((x[1], y[1]))
        elif x[1] != y[1]:
            return False
    return all((x == z) == (y == w)
               for (x, y), (z, w) in itertools.combinations(names, 2))


def intervals(a, b, minimum):
    accepted = set()
    for n in range(minimum, min(len(a), len(b)) + 1):
        for i in range(len(a) - n + 1):
            for j in range(len(b) - n + 1):
                if compatible(a[i:i+n], b[j:j+n]):
                    accepted.add((i, j, n))
    return sorted((i, j, n) for i, j, n in accepted
                  if (i, j, n+1) not in accepted and (i-1, j-1, n+1) not in accepted)


def positions(hits):
    return "".join(f"hit {i} {j} {n}\n" for i, j, n in hits) + f"complete {len(hits)}\n"


def short():
    samples = [b" ".join(xs) for n in range(4)
               for xs in itertools.product([b"a", b"b", b"+"], repeat=n)]
    assert len(samples) == 40
    yield from itertools.product(samples, samples, [1, 2])


def evidence(a, b, hits):
    lines = []
    for i, j, n in hits:
        x, y = i+n, j+n
        fields = ["match", i, x, j, y, a[i][2], a[x-1][3], b[j][2], b[y-1][3], n]
        pairs = dict.fromkeys(f"{u[1]}={v[1]}" for u, v in zip(a[i:x], b[j:y]) if u[0] == "name")
        lines.append(" ".join(map(str, [*fields, *pairs])))
    return "".join(line + "\n" for line in lines) + f"complete {len(hits)}\n"


def code(t):
    if t[0] == "name":
        return 197
    n = {"keyword": 1, "number": 2, "punct": 3}[t[0]]
    for c in t[1].encode():
        n = (n * 31 + c) % 256
    return n


def windows(tokens, n):
    return [sum(map(code, tokens[i:i+n])) % 256 for i in range(len(tokens)-n+1)]


def buckets(a, b, n):
    right = windows(b, n)
    return "".join(f"window {i} {v}" + "".join(f" {j}" for j, w in enumerate(right) if v == w)
                   + "\n" for i, v in enumerate(windows(a, n)))


def audit(a, b):
    total = valid = stopped = 0
    for n in range(1, 4):
        for i in range(len(a)-n+1):
            for j in range(len(b)-n+1):
                total += 1
                if compatible(a[i:i+n], b[j:j+n]):
                    valid += 1
                    if not i or not j or not compatible(a[i-1:i+n], b[j-1:j+n]):
                        stopped += 1
    return f"spans {total} {valid} {stopped}\n"


def metrics(a, b, n, variant):
    pairs = compared = resumed = work = 0
    for i, left in enumerate(windows(a, n)):
        work += 1
        for j, right in enumerate(windows(b, n)):
            if variant != 11 and left != right:
                continue
            pairs += 1
            length = 0
            while (i+length < len(a) and j+length < len(b) and
                   compatible(a[i:i+length+1], b[j:j+length+1])):
                length += 1
            tested = length + (i+length < len(a) and j+length < len(b))
            compared += tested + (length >= n and i > 0 and j > 0)
            if variant == 31:
                resumed += (work + tested + 1) // 8 - work // 8
            work += tested + 2
    return pairs, compared, resumed, int(resumed > 0)


def coverage(a, b, n, detail):
    candidates = []
    left, right = windows(a, n), windows(b, n)
    work = len(left)
    comparisons = 0
    for i, x in enumerate(left):
        for j, y in enumerate(right):
            if x != y:
                continue
            # Enumerate all possible ends, avoiding the searcher's cursor.
            limit = min(len(a)-i, len(b)-j)
            length = max(k for k in range(limit+1)
                         if compatible(a[i:i+k], b[j:j+k]))
            candidates.append((i, j, length))
            tested = length + (length < limit)
            work += tested + 2
            comparisons += tested + (length >= n and i > 0 and j > 0)
    text = f"coverage {len(left)} {len(candidates)} {comparisons} {work}\n"
    hits = intervals(a, b, n)
    if detail:
        text += "".join(f"candidate {i} {j} {k}\n" for i, j, k in candidates)
        count = sum(len({t[1] for t in a[i:i+k] if t[0]=="name"}) for i, j, k in hits)
        text += f"checked {len(hits)} {count}\n"
    return text + evidence(a, b, hits)
