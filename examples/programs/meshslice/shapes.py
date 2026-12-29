"""Small triangle soups made from labelled, closed solids."""
from pathlib import Path


def box(x=0, y=0, z=0, X=2, Y=2, Z=2):
    p = [(a, b, c) for c in (z, Z) for a, b in ((x,y), (X,y), (X,Y), (x,Y))]
    f = []
    for i, j, k, l in [(0,1,2,3), (4,5,6,7), (0,1,5,4), (1,2,6,5),
                       (2,3,7,6), (3,0,4,7)]:
        f.extend([(i,j,k), (k,l,i)])
    return p, f


def obj(shape):
    p, f = shape
    return ("".join(f"v {x} {y} {z}\n" for x,y,z in p)
            + "".join(f"f {i+1} {j+1} {k+1}\n" for i,j,k in f))


def faults():
    p, f = box()
    valid = obj((p,f))
    assert valid == (Path(__file__).parent/"fixtures/box.obj").read_text()
    yield "edges 0 1\n"+valid, "edges 18\n"
    yield "closed 0 1\n"+obj((p, [t[::-1] for t in f])), "closed\n"
    hole = obj((p,f[:-1]))
    yield "edges 0 1\n"+hole, ("edges 18\nline 12 open 5 8 1\n"
                               "line 17 open 4 8 1\nline 19 open 4 5 1\n")
    yield "closed 0 1\n"+hole, "error 12 open 5 8 1\n"
    repeats = obj((p,[f[0],f[0][::-1]]))
    yield "edges 0 1\n"+repeats, "edges 3\nline 10 duplicate 9\n"
    yield "closed 0 1\n"+repeats, "error 10 duplicate 9\n"
    fork = obj((p,[(0,1,2),(1,0,4),(0,1,7)]))
    yield "edges 0 1\n"+fork, ("edges 7\nline 9 branch 1 2 3\n"
        "line 9 open 2 3 1\nline 9 open 1 3 1\nline 10 open 1 5 1\n"
        "line 10 open 2 5 1\nline 11 open 2 8 1\nline 11 open 1 8 1\n")
    yield "closed 0 1\n"+fork, "error 9 branch 1 2 3\n"


def chains():
    for a,b,result in [(0,2,"3 2 0 1"), (0,3,"2 3 0 1"),
                       (1,2,"0 1 2 3"), (1,3,"0 1 3 2")]:
        yield (f"chains 0 1\n0 1\n2 3\n{a} {b}\n{1-a} {5-b}", f"loop {result}\n")
    for edges, expected in [
        ("0 1\n1 2\n3 0\n2 3", "loop 2 1 0 3"),
        ("1 2\n2 3", "error 1 unmatched-end"),
        ("0 1\n1 2\n1 3", "error 3 branching-end"),
        ("2 2", "error 1 self-edge"),
        ("0 1\n1 0", "error 2 short-loop"),
        ("0 1024", "error 1 node"),
    ]:
        yield "chains 0 1\n"+edges, expected+"\n"
