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
