"""Represent each individual unit by its own price, priority and offset."""
from collections import Counter


def snapshot(units, symbols):
    out = ""
    for s in symbols:
        for side in "BS":
            rows = [u for u in units if u[:2] == (s, side)]
            prices = sorted({u[2] for u in rows}, reverse=side == "B")
            out += f"book {s} {side} {prices[0] if prices else 0}"
            for price in prices:
                queue = Counter((t, i) for _, _, p, t, _, i in rows if price == p)
                out += f" {price}={sum(queue.values())}"
                for (t, i), left in sorted(queue.items()):
                    out += f"/{i}:{left}@{t}"
            out += "\n"
    return out


def answer(line):
    header, *records = line.split("|")
    mode, symbols, slots, span, reverse, fault = header.split()
    out = ""
    units = []
    for record in records:
        n, op, s, i, side, price, qty = record.split()
        units.extend((s, side, int(price), int(n), k, i) for k in range(int(qty)))
        out += f"step {n} ok\n" + snapshot(units, symbols)
    return out
