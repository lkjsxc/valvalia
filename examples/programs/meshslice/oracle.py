"""Independent rescan and exact coordinate graph, indexed only by position."""
from fractions import Fraction as Q
from shapes import box, obj

SLOPE = ([(-4,-2,-2), (5,-1,-1), (1,5,0), (-1,1,3)],
         [(0,1,2), (0,1,3), (0,2,3), (1,2,3)])


def cuts(shape, k):
    p, f = shape
    z = k + Q(1, 2)
    for number, t in enumerate(f, 1):
        ends = []
        for i, j in zip(t, t[1:]+t[:1]):
            a, b = p[i], p[j]
            if (a[2] < z) != (b[2] < z):
                r = (z-a[2]) / (b[2]-a[2])
                ends.append(tuple(u + (v-u)*r for u, v in zip(a[:2], b[:2])))
        if ends:
            a, b = ends
            yield number, a, b


def point(p):
    return f"{p[0]},{p[1]}"


def segments(shape, heights):
    for k in heights:
        edges = list(cuts(shape, k))
        unique = {p for _,a,b in edges for p in (a,b)}
        yield f"layer {k} {len(unique)}\n"
        for i, a, b in edges:
            yield f"segment {i} {point(a)} {point(b)}\n"


def sections():
    for shape, heights in [(box(), range(-1,3)), (SLOPE, range(-3,4)),
                           (box(-64,-64,-64,64,64,64), range(-1,1))]:
        yield (f"segments {heights.start} {len(heights)}\n"+obj(shape),
               "".join(segments(shape, heights)))


def rings(shape, k):
    from collections import defaultdict
    graph = defaultdict(set)
    for _, a, b in cuts(shape, k):
        graph[a].add(b)
        graph[b].add(a)
    assert all(len(row) == 2 for row in graph.values())
    # Every point is distinct on these simple loops. Start at the least
    # point still unseen and take its lesser neighbour before the other.
    remaining = set(graph)
    while remaining:
        root = min(remaining)
        cycle = [root, min(graph[root])]
        while True:
            v, = graph[cycle[-1]] - {cycle[-2]}
            if v == root:
                break
            cycle.append(v)
        remaining.difference_update(cycle)
        yield cycle


def describe(k, loops):
    yield f"layer {k}\n"
    for ring in loops:
        yield "loop " + " ".join(map(point, ring+[ring[0]])) + "\n"


def contours():
    from shapes import union, tube, permute
    for shape in [SLOPE, union(box(), box(3,-2,0,5,2,2)),
                  union(box(-4,-4,-1,4,4,3), box()), tube()]:
        expected = "".join(row for k in range(-1,3) for row in describe(k, rings(shape,k)))
        for version in [shape, permute(shape)]:
            yield "loops -1 4\n" + obj(version), expected
