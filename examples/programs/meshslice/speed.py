"""Time complete application calls, including input and checked IR startup."""
from time import monotonic
from shapes import box, obj, union
from oracle import route, cuts


def workload():
    return union(*(box(6*i-48,0,2*i,6*i-45,2,2*i+1+i%3) for i in range(16)))


def budget(shape, heights, mode):
    points, triangles = shape
    if mode == "full":
        return len(triangles)*len(heights)
    # Each nonhorizontal endpoint is consumed once if it is in range.
    # At each height each nonexhausted list also has one future comparison.
    planes = [[points[i][2] for i in face] for face in triangles]
    tests = len(planes)
    for bound in min,max:
        events = [bound(v) for v in planes if min(v) < max(v)]
        tests += sum(e <= heights[-1] for e in events)
        tests += sum(any(e > k for e in events) for k in heights)
    return tests


def compare(run, program, rust, label):
    shape = workload()
    heights = range(32)
    visits = sum(1 for k in heights for _ in cuts(shape,k))
    expected = "".join(line for k in heights for line in route(shape,k))
    for mode in ["full","incremental"]:
        tests = budget(shape,heights,mode)
        data = f"{mode} 0 32\n"+obj(shape)
        answer = expected + f"tests {tests} visits {visits} layers 32 bytes {len(expected)}\n.\n"
        for name, command in [(label,program),("rust", [rust])]:
            start = monotonic()
            got = run(command,data)
            elapsed = monotonic()-start
            assert got == answer, (name,got[-120:],answer[-120:])
            print(f"speed {name} {mode} {elapsed:.6f}s tests={tests} visits={visits} bytes={len(expected)}",flush=True)
