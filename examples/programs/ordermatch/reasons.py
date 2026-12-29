"""Answer the ID query from individual units, before a change or a fill."""
from collections import Counter


def front(units, symbol, side, price, priority):
    sign = -1 if side == "B" else 1
    places = Counter((sign * p, t, i) for s, d, p, t, _, i in units
                     if s == symbol and d == side and (sign * p, t) < (sign * price, priority))
    return {i: (p * sign, t, places[p, t, i]) for p, t, i in sorted(places)}


def totals(rows, at):
    early = sum(q for p, _, q in rows.values() if p == at)
    better = sum(q for p, _, q in rows.values() if p != at)
    return f"{better} {early}"


def movement(n, units, old, price, qty, t):
    s, side, p, priority, *_ = old[0]
    prior = front(units, s, side, p, priority)
    new = front(units, s, side, price, t)
    reason = ("reprice" if price != p else "grow" if qty > len(old)
              else "reduce" if qty < len(old) else "same")
    text = f"place {n} {reason} {totals(prior, p)} {totals(new, price)}\n"
    for tag, a, b in [("lost", new, prior), ("gained", prior, new)]:
        for i, (p, t, q) in a.items():
            if i not in b:
                text += f"{tag} {n} {i} {p} {t} {q}\n"
    return text


def contest(n, seq, eligible, runner):
    _, _, p, t, _, i = eligible[0]
    sizes = Counter(u[-1] for u in eligible)
    text = f"contest {n}.{seq} {i} {p} {t} {sizes[i]} "
    if runner == "-":
        return text + "- 0 0 0 only\n"
    _, _, price, priority, *_ = next(u for u in eligible if u[-1] == runner)
    why = "time" if p == price else "price"
    return text + f"{runner} {price} {priority} {sizes[runner]} {why}\n"


def ahead(units, s, side, price, priority):
    out = ""
    for i, (p, t, q) in front(units, s, side, price, priority).items():
        why = "time" if p == price else "price"
        out += f"ahead {i} {p} {t} {q} {why}\n"
    return out
