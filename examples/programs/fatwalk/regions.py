"""Two hand-mapped cards and interval witnesses independent of the readers."""
import struct

from images import Volume, golden


def geometries():
    # (name, offset in sectors, sector count). The first volume has no slack.
    yield "single", golden(), [
        ("reserved", 0, 1), ("fat0", 1, 16), ("root", 17, 1),
        ("data", 18, 4085), ("slack", 4103, 0),
    ]
    v = Volume(stride=2, copies=2, reserved=3, slots=17, wide=True)
    v.deleted(0, 16)
    v.put(16, "LAST.BIN", 4097, 1024)
    v.link(4097)
    v.put(17, "PADDING", 0)
    # Include one final sector inside the volume and seven bytes outside.
    struct.pack_into("<I", v.raw, 32, 8232)
    v.raw.extend(b"?" * 512 + b"outside")
    yield "partial", v.raw, [
        ("reserved", 0, 3), ("fat0", 3, 17), ("fat1", 20, 17),
        ("root", 37, 2), ("data", 39, 8192), ("slack", 8231, 1),
    ]


def intervals(text):
    result = []
    for line in text.decode().split("\n"):
        if line.startswith("map\t"):
            _, label, start, length = line.split("\t")
            result.append((label, int(start), int(length)))
    return result


def boundaries(regions, wanted):
    """Use ordered cuts for the expectation and half-open membership for the result."""
    cursor = 0
    for name, start, size in regions:
        if start != cursor or size < 0:
            raise AssertionError(f"gap or overlap at {cursor}")
        cursor += size
    expected = [(label, first * 512, count * 512) for label, first, count in wanted]
    if regions != expected or cursor != sum(n * 512 for _, _, n in wanted):
        raise AssertionError("sector map differs from hand layout")
    cuts = {start for _, start, _ in expected} | {cursor}
    for cut in cuts:
        for at in (cut - 1, cut, cut + 1):
            found = [label for label, start, n in regions if start <= at < start + n]
            want = []
            if 0 <= at < cursor:
                want = [next(label for label, start, count in wanted if at // 512 < start + count)]
            if found != want:
                raise AssertionError(f"incorrect membership at byte {at}")
    return 3 * len(cuts)


def audit(data, text):
    sector, stride, reserved, copies, roots, small, width, big = struct.unpack_from(
        "<HBHBHHxH8xI", data, 11)
    wanted = [("reserved", 0, reserved)]
    for k in range(copies):
        wanted.append((f"fat{k}", reserved + k*width, width))
    root = reserved + copies * width
    count = (roots*32+sector-1)//sector
    base = root + count
    clusters, tail = divmod((small or big) - base, stride)
    wanted += [("root", root, count), ("data", base, clusters*stride),
               ("slack", base + clusters*stride, tail)]
    return boundaries(intervals(text), wanted)


def exercise(replay):
    checks = 0
    for name, data, layout in geometries():
        text = replay.inventory("layout-" + name, data)
        rows = intervals(text)
        checks += boundaries(rows, layout)
        if name == "partial":
            if b"/PADDING" in text or b"/LAST.BIN" not in text:
                raise AssertionError("rounded root slots")
            changed = [(label, start + (512 if label == "data" else 0), length)
                       for label, start, length in rows]
            replay.reject("gap or overlap", boundaries, changed, layout)
    if checks != 36:
        raise AssertionError("incomplete boundary checks")
    print(f"maps=2 boundary_checks={checks}")
