"""Model messages without carrying sweep state from one height to the next."""
from shapes import box, union, obj
from oracle import cuts, route

GAP = union(box(0,0,0,2,1,4), box(-2,-1,6,1,1,8))


def bands(heights):
    q, remainder = divmod(len(heights),4)
    offset = 0
    for i in range(4):
        size = q + (i < remainder)
        yield heights[offset:offset+size]
        offset += size


def receipt(shape, worker, part):
    counts = [len(list(cuts(shape,k))) for k in part]
    return (f"end {worker} {len(part)} {sum(counts)} "
            f"{counts[-1] if counts else 0} {max(counts,default=0)}\n")


def rehearse(shape, heights):
    parts = list(bands(heights))
    for step in range(max(map(len,parts))+1):
        yield f"step {step}\n"
        for worker, part in enumerate(parts):
            if step < len(part):
                yield f"worker {worker}\n"
                yield from route(shape,part[step])
            elif step == len(part):
                yield receipt(shape,worker,part)


def steps():
    for shape, heights in [(GAP,range(-1,9)), (box(),range(2))]:
        yield (f"steps {heights.start} {len(heights)}\n"+obj(shape),
               "".join(rehearse(shape,heights)))
