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


def spans(entries, lo, hi):
    """Collect each minute's keys before combining equal neighbours."""
    groups = []
    for minute in range(lo, hi):
        active = sorted(k for k, (start, end) in entries.items() if start <= minute < end)
        if groups and groups[-1][2] == active:
            groups[-1][1] += 1
        else:
            groups.append([minute, minute + 1, active])
    return groups


def show(entries, people, lo, hi):
    out = []
    totals = [0, 0, 0]
    for start, end, keys in spans(entries, lo, hi):
        active = " ".join(f"{i}.{n}={people[i]}" for i, n in keys)
        out.append(f"span {start} {end} {active or '-'}")
        totals[min(2, len(keys))] += end - start
    out.append("totals " + " ".join(map(str, totals)))
    return out


def pairs():
    inputs, outputs = [], []
    for a in (0, 30, 60, 90):
        for b in (0, 30, 60, 90):
            for order in (1, -1):
                inputs += ["reset", "zone Fixed 0",
                           "series 1 A Ari Fixed 0 00:00 60 earlier daily 1",
                           "series 2 B Bea Fixed 0 01:00 60 earlier daily 1",
                           "verify", "batch 0 120"]
                starts = {1: a, 2: b}
                for number in [1, 2][::order]:
                    h, m = divmod(starts[number], 60)
                    inputs.append(f"move {number} 0 0 {h:02}:{m:02} earlier")
                inputs += ["end", "show 0 120"]
                trial = {(i, 0): (t, t + 60) for i, t in starts.items()}
                gap = next(((x, y) for x, y, keys in spans(trial, 0, 120) if not keys), None)
                if gap:
                    outputs.append(f"reject gap {gap[0]} {gap[1]}")
                    trial = {(1, 0): (0, 60), (2, 0): (60, 120)}
                else:
                    outputs.append("commit")
                outputs += show(trial, {1: "Ari", 2: "Bea"}, 0, 120)
    return lines(inputs), lines(outputs)
