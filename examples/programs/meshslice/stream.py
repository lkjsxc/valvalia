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


def schedule(mode, heights):
    if mode == "serial":
        return [heights]
    if mode == "bands":
        return list(bands(heights))
    parts = [heights[i::4] for i in range(4)]
    if mode == "reverse":
        parts.reverse()
    return parts


def ordered(shape, heights, mode, budget=1024):
    parts = schedule(mode, heights)
    counts = {k:len(list(cuts(shape,k))) for k in heights}
    bodies = {k:"".join(route(shape,k)) if counts[k]<=budget else "" for k in heights}
    # Compute storage by set difference after each completed step.
    high = size = active = 0
    delivered = set()
    rounds = max(map(len,parts))+1
    for step in range(rounds):
        produced = {k for part in parts for k in part[:step+1]}
        waiting = produced - delivered
        high = max(high, len(waiting))
        size = max(size, sum(len(bodies[k]) for k in waiting))
        active = max(active, sum(counts[part[min(step,len(part)-1)]] for part in parts if part))
        for k in heights:
            if k not in produced:
                break
            delivered.add(k)
    assert delivered == set(heights)
    for i,k in enumerate(heights):
        if not bodies[k]:
            yield f"error layer {k} line 0 segment-limit {counts[k]} {budget}\n"
            marker = f"incomplete {i}\n"
            break
        yield bodies[k]
    else:
        marker = f"complete {len(heights)}\n"
    for i, part in enumerate(parts):
        yield receipt(shape, i, part)
    yield f"buffer {high} {size} visits {sum(counts.values())} active {active} rounds {rounds}\n"
    yield marker


LATE = union(box(0,0,0,2,1,7), box(3,0,4,5,1,6))


def streams(modes=("serial","bands","interleave")):
    for shape, heights, limit in [(GAP,range(-1,9),1024), (LATE,range(0,8),8)]:
        for mode in modes:
            budget = "" if limit==1024 else f" {limit}"
            request = f"{mode} {heights.start} {len(heights)}{budget}\n"+obj(shape)
            yield request, "".join(ordered(shape,heights,mode,limit))
