"""Independent full redraw for the ASCII frame fixtures."""

def frames(log):
    for line in log.splitlines():
        op, *a = map(int, line.split())
        if op == 10:
            w, h = a
            panes = {}
            canvas = [0] * (w * h)
            clip = (80, 24, w, h)
        elif op == 11:
            i, x, y, pw, ph, _ = a
            panes[i] = dict(x=x, y=y, w=pw, h=ph, col=0, row=0, show=True,
                            cells=[[0]*pw for _ in range(ph)])
        elif op in (12, 13, 14, 16, 17, 25):
            p = panes[a[0]]
            if op == 12:
                p.update(col=a[1], row=a[2])
            if op == 13:
                for byte in a[2:]:
                    assert 32 <= byte <= 126
                    p["cells"][p["row"]][p["col"]] = a[1] * 2**48 + byte
                    p["col"] = min(p["col"] + 1, p["w"]-1)
            if op == 14:
                for _ in range(a[3]):
                    del p["cells"][a[1]]
                    p["cells"].insert(a[2]-1, [0]*p["w"])
            if op == 16:
                p["show"] = a[1]
            if op == 17:
                p.update(x=a[1], y=a[2])
            if op == 25:
                for x in range(p["col"], min(p["w"], p["col"]+a[1])):
                    p["cells"][p["row"]][x] = 0
        elif op == 18:
            clip = a
        elif op in (22, 24):
            full = [0] * (w*h)
            left, top, cw, ch = clip
            for owner, p in panes.items():
                if not p["show"]:
                    continue
                for y, row in enumerate(p["cells"], p["y"]):
                    if not (24 <= y < 24+h and top <= y < top+ch):
                        continue
                    for x, cell in enumerate(row, p["x"]):
                        if 80 <= x < 80+w and left <= x < left+cw:
                            full[(y-24)*w + x-80] = (owner << 56) | cell
            if op == 24:
                needed = 0
                for y in range(h):
                    changed = [x for x in range(w) if canvas[y*w+x] != full[y*w+x]]
                    while changed:
                        first = last = changed.pop(0)
                        while changed and changed[0] == last+1:
                            last = changed.pop(0)
                        record = ["R", y, first, last+1, *full[y*w+first:y*w+last+1]]
                        needed += len(" ".join(map(str, record))) + 1
                if needed > a[1]:
                    continue
            yield w, canvas, full

def verify(data, output):
    expected = iter(frames(data))
    count = 0
    for line in output.splitlines():
        if line == b"F":
            width, actual, full = next(expected)
        elif line.startswith(b"R "):
            y, start, end, *cells = map(int, line.split()[1:])
            assert len(cells) == end-start and 0 <= start < end <= width
            actual[y*width+start:y*width+end] = cells
        elif line == b".":
            count += 1
            if full != actual:
                i = next(i for i in range(len(full)) if full[i] != actual[i])
                raise AssertionError(f"frame {count} cell {i} got {actual[i]} expected {full[i]}")
    assert count and next(expected, None) is None
