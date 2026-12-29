"""Build answers without segment inversion or an index."""


def resolve(local, initial, changes, later):
    hits = []
    for utc in range(local - 720, local + 721):
        offset = initial
        for when, after in changes:
            if utc >= when:
                offset = after
        if utc + offset == local:
            hits.append(utc)
    return hits[-1 if later else 0] if hits else None


def clock_matrix():
    inputs, outputs = [], []
    for offset in (60, -60):
        inputs += ["reset", "zone Jump 0", f"change Jump 120 {offset}"]
        for minute in range(59, 182):
            for choice in ("earlier", "later"):
                time = f"{minute // 60:02}:{minute % 60:02}"
                inputs.append(f"at Jump 0 {time} 75 {choice}")
                start = resolve(minute, 0, [(120, offset)], choice == "later")
                outputs.append("skip" if start is None else f"at {start} {start + 75}")
    return lines(inputs), lines(outputs)


def lines(rows):
    return "".join(row + "\n" for row in rows).encode()
