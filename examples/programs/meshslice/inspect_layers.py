"""Diagnostic oracle. Components use graph walks over incident face numbers."""
from collections import defaultdict
from fractions import Fraction as Q

from oracle import SLOPE, cuts, interior, point, rings, spans
from shapes import box, obj, tube, union


def components(faces):
    edges = defaultdict(list)
    graph = defaultdict(set)
    for number, face in enumerate(faces):
        for a,b in zip(face,face[1:]+face[:1]):
            edges[tuple(sorted([a,b]))].append(number)
    for incident in edges.values():
        for i in incident:
            graph[i].update(incident)
    groups = []
    unseen = set(range(len(faces)))
    while unseen:
        group = set()
        stack = [min(unseen)]
        while stack:
            i = stack.pop()
            if i not in group:
                group.add(i)
                stack.extend(graph[i]-group)
        groups.append(group)
        unseen.difference_update(group)
    return groups,edges


def details(shape, k, row):
    cycles = list(rings(shape,k))
    parents = [[j for j, other in enumerate(cycles)
                if i!=j and interior(*ring[0],[other])] for i, ring in enumerate(cycles)]
    for i,ring in enumerate(cycles):
        possible = parents[i]
        depth = len(possible)
        role = "outer" if depth==0 else ("hole" if depth%2 else "island")
        parent = 1+max(possible,key=lambda j:len(parents[j]),default=-1)
        left = tuple(map(min,zip(*ring)))
        right = tuple(map(max,zip(*ring)))
        yield (f"ring {i+1} {role} parent {parent} depth {depth} points {len(ring)} "
               f"bounds {point(left)} {point(right)}\n")
    rows = defaultdict(list)
    for j,l,r in spans(cycles):
        rows[j].append((l,r))
    split = sum(len(v)>1 for v in rows.values())
    yield f"rows {len(rows)} split {split} spans {sum(map(len,rows.values()))}\n"
    if row is not None:
        yield f"row {row} y {row+Q(1,2)}\n"
        if not rows[row]:
            yield "clear\n"
        def region(l,r):
            y = row+Q(1,2)
            split = min((x for path in cycles for x,v in path if v==y and l<x<r), default=r)
            members = [i for i,ring in enumerate(cycles) if interior((l+split)/2,y,[ring])]
            return 1+max(members,key=lambda i:len(parents[i]),default=-1)
        for i,(l,r) in enumerate(rows[row]):
            if i:
                a = rows[row][i-1][1]
                yield f"gap {a} {l} region {region(a,l)}\n"
            yield f"solid {l} {r} region {region(l,r)}\n"


def inspect(shape, heights, row):
    p, f = shape
    groups, edges = components(f)
    line = lambda i: len(p)+i+1
    for n,group in enumerate(groups,1):
        zs = [p[v][2] for i in group for v in f[i]]
        degrees = [len(ids) for ids in edges.values() if ids[0] in group]
        yield (f"surface {n} line {line(min(group))} faces {len(group)} edges {len(degrees)} "
               f"z {min(zs)} {max(zs)} open {degrees.count(1)} "
               f"branch {sum(d>2 for d in degrees)}\n")
    seen = {}
    valid = all(len(ids)==2 for ids in edges.values())
    for i,t in enumerate(f):
        key = frozenset(t)
        if key in seen:
            valid = False
            yield f"line {line(i)} duplicate {line(seen[key])}\n"
        else:
            seen[key]=i
    if not valid:
        yield "invalid-surface\n"
    events = defaultdict(list)
    for k in heights:
        active = {i-1 for i,a,b in cuts(shape,k)}
        z = k+Q(1,2)
        defects=[]
        for (i,j), ids in edges.items():
            a,b=p[i],p[j]
            if len(ids)==2 or (a[2]<z)==(b[2]<z):
                continue
            n = next(t for t,group in enumerate(groups,1) if ids[0] in group)
            position = point([(a[r]*(b[2]-z)+b[r]*(z-a[2]))/(b[2]-a[2]) for r in [0,1]])
            label = "open" if len(ids)==1 else "branch"
            lines = " ".join(str(line(v)) for v in ids)
            defects.append(f"{label} surface {n} edge {i+1} {j+1} at {position} lines {lines}\n")
        if not active:
            state = "empty"
        elif defects:
            state = "broken"
        elif valid:
            state = "closed"
        else:
            state = "skipped"
        events[state].append(k)
        yield f"layer {k} {state}\n"
        for n,group in enumerate(groups,1):
            if group & active:
                yield f"surface {n} segments {len(group & active)}\n"
        yield from defects
        if state=="closed":
            yield from details(shape,k,row)
    yield "layers"+"".join(f" {s} {len(events[s])}" for s in ["closed","empty","broken","skipped"])+"\n"
    for state in ["empty","broken"]:
        if events[state]:
            yield f"first-{state} {events[state][0]}\n"


def cases():
    p,f=box()
    for shape,row in [
        (tube(),4), (SLOPE,-1), (box(),5), (tube(),None),
        (box(-64,-64,-64,64,64,64),63),
        (union(tube(),box(4,4,0,6,6,2)),4),
        (union(box(),box(-4,0,1,-2,2,2)),0),
        ((p,f[:-1]),None), ((p,f[1:]),None),
        ((p,[f[0],f[0][::-1]]),None),
        ((p,[(0,4,1),(4,0,3),(0,4,2)]),None),
    ]:
        optional = "" if row is None else " "+str(row)
        yield f"inspect -1 4{optional}\n"+obj(shape), "".join(inspect(shape,range(-1,3),row))
    yield "inspect 0 1 -65\n"+obj(box()), "error 0 row\n"
