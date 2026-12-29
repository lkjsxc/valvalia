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
