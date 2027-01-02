"""All exact stop/reserve optima from whole legal paths, before dominance filtering."""

from dataclasses import replace

from classic import require
from inventory import seeded
from replay import events
from scenarios import Car, Race, all_plans, apply, compliant, exact


def witness(race, steps):
    actions = tuple(a for a, _ in steps)
    grid = actions[0][1] if race.initial.tyre == 2 else race.initial.tyre
    return grid, actions


def answer(race):
    plans = list(all_plans(race))
    table = []
    previous = {}
    for reserve in range(race.reserve, race.cap + 1):
        feasible = [(time, steps, car) for time, steps, car in plans if car.fuel >= reserve]
        for stops in sorted({car.stops for _, _, car in feasible}):
            group = [(time, steps, car) for time, steps, car in feasible if car.stops == stops]
            best = min(t for t, _, _ in group)
            require(previous.get(stops, -1) <= best, (race, stops, reserve))
            previous[stops] = best
            winners = [(witness(race, s), c) for t, s, c in group if t == best]
            (tyre, actions), end = min(winners, key=lambda win: win[0])
            keep = not any(c.stops < stops and t <= best for t, _, c in feasible)
            table.append(f"{reserve} {stops} {int(keep)} {best} {len(winners)} "
                         f"{end.fuel} {end.wear} {end.tyre} {tyre} {events(actions)}{end.inventory()}")
    if not table:
        return b"N\n"
    return (f"A {len(table)}\n" + "\n".join(table)+"\n").encode()


def decode(race, grid, events_text):
    car = next(c for c in race.grid() if c.tyre == grid)
    trace = []
    for i, code in enumerate("" if events_text == "-" else events_text):
        if code == ".":
            action = (0, car.tyre, 0)
        elif "A" <= code <= "N":
            action = (1, *divmod(ord(code)-ord("A"), 7))
        else:
            require("O" <= code <= "T", code)
            action = (2, car.tyre, ord(code)-ord("O")+1)
        car = apply(race, i, car, action)
        require(isinstance(car, Car), (race, i, code, car))
        trace.append((action, car))
    require(len(trace) == len(race.flags) and compliant(race, [a for a, _ in trace]), trace)
    require(car.used == 3 and car.fuel >= race.reserve, car)
    return tuple(trace), car


def verify(race, data):
    by_reserve = {}
    previous = {}
    header, *rows = data.decode("ascii").splitlines()
    require(header == f"A {len(rows)}", header)
    keep_count = 0
    for row in rows:
        fields = row.split()
        r, k, keep, time = map(int, fields[:4])
        require(fields[4] == "overflow" or int(fields[4]) > 0, row)
        _, car = decode(race, int(fields[8]), fields[9])
        require((car.stops, car.time, car.fuel, car.wear, car.tyre) ==
                (k, time, *map(int, fields[5:8])), row)
        require(car.inventory().split() == fields[10:] and car.fuel >= r, row)
        require(keep == int(r not in by_reserve or time < by_reserve[r]), row)
        require(time >= previous.get(k, -1), row)
        by_reserve[r] = min(time, by_reserve.get(r, time))
        previous[k] = time
        keep_count += keep
    times = list(by_reserve.values())
    require(times == sorted(times), times)
    return len(rows), keep_count


def cases():
    trade = Race(4, 0, Car(0, 0, 1, 3, 0, stock=(0, 0)), "CCCC", "1111", "0000", 4, True)
    repeat = Race(1, 0, Car(0, 0, 0, 3, 0), "CCCC", "1111")
    races = [trade, replace(trade, reserve=2), repeat, replace(repeat, flags="", pits="")]
    races.extend(seeded(i) for i in range(87000, 87120))
    records = [(b"A"+r.line()[1:], answer(r)) for r in races]
    require(records[0][1].startswith(b"A 13\n0 1 1 540 1 0 4 1 1 R... 0 0\n"
                                     b"0 2 1 538 1 0 4 1 1 P.P. 0 0\n"), records[0])
    require(records[2][1] == b"A 1\n0 4 1 556 16 0 1 0 0 BBBB\n", records[2])
    long = replace(repeat, flags="C"*64, pits="1"*64)
    races.append(long)
    records.append((b"A"+long.line()[1:], b"A 1\n0 64 1 8896 overflow 0 1 0 0 "+b"B"*64+b"\n"))
    records.extend([(records[2][0]+b" 1", b"B\n"), (records[2][0]+b" 0", b"E\n")])
    inputs, check = exact(records)

    def validate(lines, data):
        counts = check(lines, data)
        offset = plans = nondominated = 0
        for r, (_, expected) in zip(races, records):
            item = data[offset:offset + len(expected)]
            if item.startswith(b"A "):
                total, keep = verify(r, item)
                plans += total
                nondominated += keep
            offset += len(expected)
        require(plans > nondominated > 1, counts)
        return dict(counts, replayed=plans, nondominated=nondominated)
    return inputs, validate
