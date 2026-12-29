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
    seen = set()
    for record in records:
        n, op, s, i, *args = record.split()
        key = s, i
        old = [u for u in units if (u[0], u[-1]) == key]
        status = "ok"
        if op == "N" and key in seen:
            status = "duplicate"
        elif op != "N" and not old:
            status = "closed" if key in seen else "absent"
        out += f"step {n} {status}\n"
        if status != "ok":
            out += snapshot(units, symbols)
            continue
        seen.add(key)
        if old:
            units = [u for u in units if (u[0], u[-1]) != key]
        if op == "C":
            out += snapshot(units, symbols)
            continue
        side = args.pop(0) if op == "N" else old[0][1]
        price, qty = map(int, args)
        if old and price == old[0][2] and qty <= len(old):
            units.extend(old[:qty])
            out += snapshot(units, symbols)
            continue
        incoming = [(s, side, price, int(n), k, i) for k in range(qty)]
        direction = 1 if side == "B" else -1
        eligible = sorted((u for u in units if u[0] == s and u[1] != side
                           and direction * (u[2] - price) <= 0),
                          key=lambda u: (direction*u[2], u[3], u[4]))
        seq = 0
        while eligible and incoming:
            _, resting, p, t, _, j = eligible[0]
            taken = 0
            while eligible and eligible[0][-1] == j and incoming:
                units.remove(eligible.pop(0))
                incoming.pop(0)
                taken += 1
            seq += 1
            a = (j, sum(u[0] == s and u[-1] == j for u in units))
            b = (i, len(incoming))
            (buy, bl), (sell, sl) = (a, b) if resting == "B" else (b, a)
            out += f"trade {n}.{seq} {s} {buy} {sell} {resting} {p} {taken} {bl} {sl}\n"
        units.extend(incoming)
        out += snapshot(units, symbols)
    return out
