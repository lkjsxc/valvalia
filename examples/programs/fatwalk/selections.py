"""One immutable inventory, seeded filters and a compact batch request encoder."""
from random import Random
import struct

from images import Volume

ANY = 0xffffffff
FIRST = 640900
COUNT = 100
SIZES = (128, 1, 7, 31)


def fixture():
    v = Volume(copies=2, slots=96)
    v.put(0, "SUB", 2, attr=16)
    v.chain(2, 3)
    for i in range(80):
        c = 20 + i*3
        size = 512
        if i % 12 == 1:
            v.link(c, 0xfff7)
        elif i % 12 == 2:
            v.chain(c, c+1, end=c)
        elif i % 12 == 3:
            v.link(c)
            v.raw[v.tables[1] + c*2] ^= 1
        elif i % 12 == 4:
            v.link(c)
            size = 513
        elif i % 12 == 5:
            c = 8
            v.link(c)
        elif i % 12 == 6:
            c = size = 0
        else:
            v.link(c)
        parent = 2 if i < 23 else 0
        slot = i if parent else i - 22
        v.put(slot, f"T{i}.JPG", c, size, parent=parent)
    return v


def filters(v):
    directed = [
        (ANY, 0, 0, len(v.raw)), (0, 0, 0, len(v.raw)), (v.root, 0, 0, len(v.raw)),
        (ANY, 0, v.root + 31, v.root + 32), (ANY, 0, v.root + 32, v.root + 33),
        (ANY, 0, v.offset(20)-1, v.offset(20)), (ANY, 0, v.offset(20), v.offset(20)+1),
        (ANY, 3, v.offset(8), v.offset(9)),
    ]
    for i in range(COUNT):
        rng = Random(FIRST+i)
        if i < len(directed):
            yield directed[i]
            continue
        directory = rng.choice((ANY, ANY, 0, v.root))
        status = rng.choice((0, 0, 0, 1, 2, 3, 4, 5, 6, 7))
        low, high = 0, len(v.raw)
        if i % 4:
            low, high = sorted(rng.sample(range(v.root, v.offset(265)), 2))
        yield directory, status, low, high


def request(filt, limit, start=0, token=0, auto=True):
    return struct.pack("<7IQ", *filt, limit, start, int(auto), token)


def query_batch(records):
    return b"FQ1\0" + b"".join(records)


def parse_pages(result):
    for line in result.decode().splitlines():
        tag, index, start, following, stamp, listing = line.split("\t")
        if tag != "page":
            raise ValueError(tag)
        slots = [] if listing == "-" else list(map(int, listing.split(",")))
        yield int(index), int(start), int(following), int(stamp), slots


def expected(text, query):
    from reports import expand, fields, records

    parent, state, low, high = query
    layout = {tag: int(start) for tag, start, _ in fields(text, "map")}
    slots = {uid: (int(at), int(directory)) for uid, at, directory, *_ in fields(text, "slot")}
    hits = []
    for uid, _, _, _, runs, status in records(text):
        at, directory = slots[uid]
        base = status.split("+")[0]
        match = [True, status == "ok", base != "ok", "+shared=" in status,
                 base == "mirror", base == "loop", base == "bad", base == "short"][state]
        if parent not in (ANY, directory) or not match:
            continue
        # This fixture has 512-byte clusters. Include the physical short slot.
        regions = [(at, at+32)] + [(layout["data"] + 512*(c-2), layout["data"] + 512*(c-1))
                                  for c in expand(runs)]
        if any(left < high and low < right for left, right in regions):
            hits.append(at)
    return hits


def audit(text, queries, result):
    pages = list(parse_pages(result))
    p = 0
    for i, query in enumerate(queries):
        linear = expected(text, query)
        for j, limit in enumerate(SIZES):
            merged = []
            while True:
                index, start, following, stamp, listing = pages[p]
                p += 1
                if (index != i * len(SIZES) + j or start != len(merged)
                        or listing != linear[start:start+limit]):
                    raise AssertionError("incorrect page")
                merged.extend(listing)
                if not following:
                    if stamp or merged != linear:
                        raise AssertionError("incomplete page sequence")
                    break
                if not stamp or following != len(merged) or following >= len(linear):
                    raise AssertionError("bad continuation")
    if p != len(pages):
        raise AssertionError("trailing page")
    return p


def exercise(replay):
    v = fixture()
    text = replay.inventory("query-inventory", v.raw)
    queries = list(filters(v))
    payload = query_batch(request(f, limit) for f in queries for limit in SIZES)
    result = replay.operation("query-all", v.raw, "query", payload)
    pages = audit(text, queries, result)
    changed = result.replace(b"page\t0\t0\t", b"page\t0\t1\t", 1)
    replay.reject("incorrect page", audit, text, queries, changed)
    one = query_batch([request(queries[0], 7, auto=False)])
    result = replay.operation("query-first", v.raw, "query", one)
    page, = parse_pages(result)
    _, _, start, stamp, _ = page
    if start != 7 or not stamp:
        raise AssertionError("missing continuation")
    resume = query_batch([request(queries[0], 7, start, stamp, False)])
    result = replay.operation("query-next", v.raw, "query", resume)
    second, = parse_pages(result)
    if second[-1] != expected(text, queries[0])[7:14]:
        raise AssertionError("incorrect resumed page")
    changed = bytearray(v.raw)
    changed[-1] ^= 1
    replay.operation("query-alien", changed, "query", resume, refusal="continuation")
    invalid = query_batch([request(queries[0], 1), request((ANY, 0, 0, len(v.raw)+1), 1)])
    replay.operation("query-interval", v.raw, "query", invalid, refusal="interval")
    changed_filter = query_batch([request((ANY, 1, 0, len(v.raw)), 7, start, stamp)])
    replay.operation("query-filter", v.raw, "query", changed_filter, refusal="continuation")
    for label, bad, reason in [
        ("empty", query_batch([request((ANY, 0, 123, 123), 1)]), "interval"),
        ("limit", query_batch([request(queries[0], 129)]), "query"),
        ("stall", query_batch([request(queries[0], 0)]), "query"),
        ("cut", one[:-1], "query"),
        ("count", query_batch([request(queries[0], 1)] * 513), "query"),
        ("skip", query_batch([request(queries[0], 7, start+1, stamp)]), "continuation"),
    ]:
        replay.operation("query-" + label, v.raw, "query", bad, refusal=reason)
    print(f"selections={len(queries)} sizes={SIZES} pages={pages} refusals=9 seeds={FIRST}..{FIRST+COUNT-1}")
