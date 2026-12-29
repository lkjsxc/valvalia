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


def edges(loops):
    for path in loops:
        yield from zip(path, path[1:]+path[:1])


def interior(x, y, loops):
    # Count rightward ray hits via oriented areas, without solving for x.
    odd = False
    for (a,b),(c,d) in edges(loops):
        if (b > y) != (d > y):
            cross = (c-a)*(y-b) - (d-b)*(x-a)
            if (cross > 0) == (d > b):
                odd = not odd
    return odd


def spans(loops):
    import math
    ys = [p[1] for ring in loops for p in ring]
    if not ys:
        return
    for j in range(math.floor(min(ys)), math.ceil(max(ys))):
        y = j + Q(1,2)
        xs = sorted({a+(c-a)*(y-b)/(d-b) for (a,b),(c,d) in edges(loops)
                     if min(b,d) <= y < max(b,d)})
        inside = []
        for l,r in zip(xs,xs[1:]):
            if interior((l+r)/2,y,loops):
                if inside and inside[-1][1] == l:
                    inside[-1] = (inside[-1][0],r)
                else:
                    inside.append((l,r))
        for l,r in inside:
            yield j,l,r


def samples():
    from shapes import tube, union
    # The lower and upper tangent corners lie exactly on scan lines.
    diamond = ([(0,0,0),(2,2,0),(0,4,0),(-2,2,0),(0,2,2)],
               [(0,1,2),(0,2,3),(0,1,4),(1,2,4),(2,3,4),(3,0,4)])
    return [box(), tube(), union(tube(), box(4,4,0,6,6,2)), diamond, SLOPE]


def filled(shape, heights):
    for k in heights:
        loops = list(rings(shape,k))
        yield from describe(k, loops)
        for j,l,r in spans(loops):
            yield f"span {j} {l} {r}\n"


def fills():
    from pathlib import Path
    from shapes import tube
    assert obj(tube()) == (Path(__file__).parent/"fixtures/tube.obj").read_text()
    for k in [0,1]:
        assert list(spans(list(rings(box(),k)))) == [(0,0,2),(1,0,2)]
        assert list(spans(list(rings(tube(),k)))) == [
            (j,l,r) for j in range(10)
            for l,r in ([(0,3),(7,10)] if 3 <= j < 7 else [(0,10)])]
    for shape in samples():
        yield "fill 0 2\n"+obj(shape), "".join(filled(shape, range(2)))
    yield "crossings 0 1\n0 2 5", "error 0 odd-crossings 0\n"
    yield "crossings 0 1\n0 2 2 3 4 4", "span 0 0 3\n"


def route(shape, k):
    from itertools import groupby
    loops = list(rings(shape, k))
    yield from describe(k, loops)
    end = None
    for j, group in groupby(spans(loops), key=lambda t:t[0]):
        intervals = [(l,r) for _,l,r in group]
        directed = [(r,l) for l,r in reversed(intervals)] if j%2 else intervals
        assert sorted(tuple(sorted(pair)) for pair in directed) == intervals
        y = j + Q(1,2)
        for a,b in directed:
            start = (a,y)
            if end:
                yield f"travel {point(end)} {point(start)}\n"
            end = (b,y)
            yield f"fill {point(start)} {point(end)}\n"


def routes():
    for shape in samples() + [box(-2,-3,0,4,0,2)]:
        expected = "".join(line for k in range(2) for line in route(shape,k))
        yield "route 0 2\n" + obj(shape), expected


def active(shape, heights):
    for k in heights:
        ids = [i for i, _, _ in cuts(shape, k)]
        yield "active" + "".join(f" {i}" for i in ids) + "\n"
        yield from describe(k, rings(shape,k))


def sweeps():
    from shapes import union, permute
    tied = union(*(box(4*i,0,-i,4*i+2,3,2) for i in range(4)))
    for shape in [permute(tied), SLOPE]:
        expected = "".join(active(shape,range(-3,4)))
        for mode in ["scan","sweep"]:
            yield f"{mode} -3 7\n"+obj(shape), expected
