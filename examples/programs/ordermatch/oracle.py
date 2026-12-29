"""Represent each individual unit by its own price, priority and offset."""
from collections import Counter
import reasons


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
    mode, symbols, slots, span, reverse, fault, *request = header.split()
    detail = ""
    accounts = {}
    log, last, cancelled = {}, {}, set()
    out = ""
    if int(mode) >= 9 and int(fault) >= 4 and int(fault) not in (11,25):
        causes = {4: "run", 5: "trade-count", 6: "coverage", 7: "seller",
                  8: "batch", 9: "symbol", 10: "trade-order", 12: "slots",
                  13: "depth", 14: "terms", 15: "state", 16: "command",
                  17: "repeated-slot", 18: "runner-up", 19: "remainder", 20: "directory",
                  21: "status", 22: "membership", 23: "priority", 24: "queue-order"}
        out += f"reject 1 {causes[int(fault)]}\n"
    units = []
    seen = set()
    moved = False
    for record in records:
        if record.startswith("M "):
            moved = True
            continue
        n, op, s, i, *args = record.split()
        if fault == "25" and int(n) == int(span) + 1:
            out += "reject 2 past\n"
        if moved and fault == "11":
            out += f"reject {1 + (int(n)-1)//int(span)} assignment\n"
        moved = False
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
        before = len(old)
        prior = old[0][3] if old else 0
        if op == "C":
            accounts[key][4] += before
            cancelled.add(key)
            log[key] += f"action {n} C 0 {before} 0 {prior} {prior} cancel\n"
            out += snapshot(units, symbols)
            continue
        side = args.pop(0) if op == "N" else old[0][1]
        price, qty = map(int, args)
        if not old:
            accounts[key] = [qty, 0, 0, 0, 0]
        else:
            accounts[key][1 if qty > before else 2] += abs(qty-before)
        keep = bool(old and price == old[0][2] and qty <= len(old))
        t = prior if keep else int(n)
        effect = "keep" if keep else ("reset" if old else "enter")
        log.setdefault(key, "")
        log[key] += f"action {n} {op} {price} {before} {qty} {prior} {t} {effect}\n"
        last[key] = side, price, t
        if request and request[0] == s+i and old:
            detail += reasons.movement(n, units, old, price, qty, t)
        if keep:
            units.extend(old[:qty])
            out += snapshot(units, symbols)
            continue
        incoming = [(s, side, price, int(n), k, i) for k in range(qty)]
        direction = 1 if side == "B" else -1
        eligible = sorted((u for u in units if u[0] == s and u[1] != side
                           and direction * (u[2] - price) <= 0),
                          key=lambda u: (direction*u[2], u[3], u[4]))
        slips = ""
        seq = 0
        while eligible and incoming:
            _, resting, p, t, _, j = eligible[0]
            runner = next((u[-1] for u in eligible if u[-1] != j), "-")
            if request and request[0] in (s+i, s+j, s+runner):
                detail += reasons.contest(n, seq+1, eligible, runner)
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
            for role, party in zip("BS", [buy, sell]):
                accounts[s, party][3] += taken
                slips += f"receipt {n}.{seq} {s} {role} {party} {p} {taken}\n"
                log[s, party] += f"fill {n}.{seq} {buy} {sell} {p} {taken} {j} {t} {runner}\n"
        if int(mode) >= 6 and slips:
            out += (f"invalid receipts {n}\n" if int(fault) in (1,2,3) else slips)
        units.extend(incoming)
        out += snapshot(units, symbols)
    if int(mode) >= 5:
        for s in symbols:
            for key, (side, price, t) in last.items():
                if s != key[0] or request and "".join(key) != request[0]:
                    continue
                out += f"why {s} {key[1]} {side}\n" + log[key]
                left = sum((u[0], u[-1]) == key for u in units)
                better = earlier = 0
                state = "cancelled" if key in cancelled else "filled"
                if left:
                    state = "live"
                    for sym, d, p, priority, _, _ in units:
                        if (sym, d) == (s, side):
                            better += (p > price if side == "B" else p < price)
                            earlier += (p == price and priority < t)
                out += f"end {state} {price} {left} {t} {better} {earlier}\n"
                if request:
                    out += detail
                    if left:
                        out += reasons.ahead(units, s, side, price, t)
            if int(mode) >= 7:
                for key, (start, up, down, filled, removed) in accounts.items():
                    if key[0] != s:
                        continue
                    left = sum((u[0], u[-1]) == key for u in units)
                    assert start + up == down + removed + filled + left
                    out += f"account {s} {key[1]} {start} {up} {down} {filled} {removed} {left}\n"
    return out
