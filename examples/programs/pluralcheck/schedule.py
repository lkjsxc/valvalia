"""Model each round using direct evaluations and slices of a Python list."""
from oracle import evidence, evaluate, representatives


def batches(a, b, maximum, slots, allowance, reverse, early=False):
    points = representatives(a, b, maximum)
    matches = [evaluate(a, n)[2] == evaluate(b, n)[2] for n in points]
    rows = [list(range(i, len(points), slots)) for i in range(slots)]
    r = 0
    seen = set()
    output = []
    while len(seen) < len(points):
        for slot in reversed(range(slots)) if reverse else range(slots):
            before, after = r*allowance, (r+1)*allowance
            indexes = rows[slot][before:after]
            seen.update(indexes)
            passed = "".join(f" {i}={points[i]}{'+' if matches[i] else '-'}" for i in indexes)
            next_pos = slot + slots * min(after, len(rows[slot]))
            status = "more" if next_pos < len(points) else "end"
            first = next((i for i in rows[slot][:after] if not matches[i]), "-")
            output.append(f"round {r} slot {slot}{passed} next {next_pos} {status} first {first}\n")
            if early:
                bad = [i for i in seen if not matches[i]]
                if bad:
                    status = "proved" if set(range(min(bad))) <= seen else "pending"
                    output.append(f"{status} {points[min(bad)]}\n")
                elif len(seen) == len(points):
                    output.append("proved pass\n")
        r += 1
        if early and any(not matches[i] for i in seen):
            break
    failure = next((n for n, ok in zip(points, matches) if not ok), None)
    verdict = evidence(a, b, failure) if failure is not None else "pass\n"
    output.append(f"checked {len(seen)}/{len(points)} {verdict}")
    return "".join(output)


def schedules(stage):
    for a, b, m, w, step in [
        ("$a", "[=3|$b|$a]", 8, 2, 2),
        ("$a", "$a", 0, 4, 3),
        ("$x", "[%3=1|$y|$x]", 12, 3, 1),
        ("$a", "[=98|$z|$a]", 100, 1, 30),
    ]:
        for order in ["forward", "reverse"]:
            want = batches(a, b, m, w, step, order == "reverse")
            yield f"batch {m} {w} {step} {order}", a, b, "fr K\n" + want
    for args, reason in [("1 0 forward", "allowance"), ("5 2 forward", "slots"),
                         ("2 2 next", "order")]:
        yield "batch 0 " + args, "", "", f"error request 1 1 {reason}\n"
    if stage >= 9:
        # Producer zero can have position 2 before producer one delivers 1.
        for a, b, m, w, step in [
            ("$a", "[=1|$b|[=2|$c|$a]]", 100, 2, k) for k in (1, 2, 10)
        ] + [
            ("$a", "[=999999999|$z|$a]", 10**9, 3, 7),
            ("$a", "$a", 5, 4, 1),
            ("$a", "$b", 25, 2, 3),
        ]:
            for order in ["forward", "reverse"]:
                want = batches(a, b, m, w, step, order == "reverse", early=True)
                yield f"first {m} {w} {step} {order}", a, b, "fr K\n" + want


def revisions(sources, versions, m, w, step, reverse):
    """Replay on fresh texts. Keep only the number of surviving rounds."""
    def rows(data):
        return "".join(f"{k}\t{v}\n" for k, v in data.items())

    order = "reverse" if reverse else "forward"
    request = f"edit {m} {w} {step} {order}\n@\n" + rows(sources)
    logs, live, late = [], {}, []
    for v, catalog in enumerate(versions, 1):
        request += ("@" if v == 1 else "+") + "fr\n" + rows(catalog)
        logs.append(f"revision {v} fr\n")
        next_live = {}
        for k in sorted(sources.keys() | catalog.keys()):
            if k not in sources or k not in catalog:
                logs.append(f"fr {k} {'extra' if k not in sources else 'missing'}\n")
                continue
            a, b = sources[k], catalog[k]
            old, version, r = live.get(k, (None, v, 0))
            if old != b:
                version, r = v, 0
            counts = representatives(a, b, m)
            before = min(r*w*step, len(counts))
            logs.append(f"{k} v{version} resume {before}\n")
            for key, number in late:
                if key == k and number != version:
                    logs.append(f"reject v{number} version\n")
            full = batches(a, b, m, w, step, reverse, True)
            trace, preview = full.split("checked ")
            selected = False
            for line in trace.splitlines(True):
                if line.startswith("round "):
                    selected = int(line.split()[1]) == r
                if selected:
                    logs.append(line)
            logs.append("preview " + preview)
            if f"round {r} " in trace:
                r += 1
            if f"round {r} " in trace:
                late.append((k, version))
            next_live[k] = b, version, r
        live = next_live
    return request + ".\n", "".join(logs)


def changes():
    a = "[=61|$item|$file]"
    b = "[=64|$x|$file]"
    for reverse in (False, True):
        yield revisions({"K": "$file", "B": "$z", "A": "$z"}, [
            {"K": a, "A": "$z", "B": "$z"},
            {"K": b, "B": "$z", "X": ""},
            {"A": "$z", "K": a, "B": "$z"},
        ], 70, 2, 4, reverse)
        yield revisions({"K": "$a"}, [{"K": "$a"}, {"K": "$a"}, {"K": "$x"}],
                        1, 4, 2, reverse)
    for w in range(1, 5):
        failures = ["run", "key", "version", "round", "slot"]
        if w > 1:
            failures.append("duplicate")
        failures += ["assignment", "position", "position", "short",
                     "summary", "summary", "summary", "coverage"]
        want = "".join(f"reject {cause}\n" for cause in failures)
        yield (f"audit 10 {w} 2 forward\n@\nK\t$a\n@fr\nK\t$a\n.\n",
               want + f"accepted {2*w}\nreject replay\n")
