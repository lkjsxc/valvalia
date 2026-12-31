"""Round five input population and independent lap replay."""

from functools import lru_cache
import itertools
from pathlib import Path
import random

HERE = Path(__file__).resolve().parent
SEEDS = range(73000, 73064)
BAD = [b"", b"100", b"000G", b"770C", b"230G", b"203C", b"111X",
       b"660G\r", b"660\xff", b"660" + b"H" * 17, b"C" * 4100]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def short_races():
    for n in range(1, 4):
        for flags in itertools.product("GCH", repeat=n):
            for cap in range(1, 7):
                for start, reserve in itertools.product(range(cap + 1), repeat=2):
                    yield f"{cap}{start}{reserve}{''.join(flags)}".encode()


def long_race(seed):
    rng = random.Random(seed)
    cap = rng.randint(4, 6)
    fuel = rng.randint(3, cap)
    reserve = rng.randint(0, cap - 3)
    flags = "".join(rng.choice("GGHHC") for _ in range(rng.randint(9, 16)))
    return f"{cap}{fuel}{reserve}{flags}".encode()


def replay(case, header, lines):
    cap, fuel, reserve = map(int, case[:3].decode())
    elapsed = wear = stops = 0
    compounds = set()
    tyre = None
    for lap, flag in enumerate(case[3:].decode(), 1):
        row = next(lines)
        number, pit, fitted, add, left, used, delta, total = map(int, row.split())
        require(number == lap and fitted in (0, 1) and pit in (0, 1), row)
        require(0 <= add <= cap - fuel, row)
        service = 0
        if pit:
            require(lap > 1, row)
            stops += 1
            wear = 0
            fuel += add
            service = (6 if flag == "C" else 21) + 2 * add
        else:
            require(add == 0 and (lap == 1 or fitted == tyre), row)
        tyre = fitted
        compounds.add(tyre)
        pace = {"G": (90, 94), "C": (130, 130), "H": (97, 96)}[flag][tyre]
        degradation = 0 if flag == "C" else wear * (2 - tyre)
        cost = service + fuel + pace + degradation
        elapsed += cost
        fuel -= "CGH".index(flag) + 1
        wear += 1 + (flag == "H")
        require(fuel >= 0 and wear <= (4, 6)[tyre], row)
        require((fuel, wear, cost, elapsed) == (left, used, delta, total), row)
    require(len(compounds) == 2 and fuel >= reserve, case)
    time_sum, ties, remaining, age, final, count = map(int, header.split()[1:])
    require(ties > 0 and (time_sum, remaining, age, final, count)
            == (elapsed, fuel, wear, tyre, stops), header)
    return ties


def inspect(cases, data):
    require(data.endswith(b"\n"), "missing final newline")
    lines = iter(data[:-1].split(b"\n"))
    wins = errors = tied = 0
    for case in cases:
        header = next(lines)
        if case in BAD:
            require(header == b"E", (case, header))
            errors += 1
        elif header == b"N":
            require(case not in LONG, case)
        else:
            require(header.startswith(b"F "), (case, header))
            tied += replay(case, header, lines) > 1
            wins += 1
        if case in CONTROLS:
            require(header == CONTROLS[case], (case, header))
    require(next(lines, None) is None, "extra output")
    return wins, tied, len(cases) - wins - errors, errors


LONG = [long_race(s) for s in SEEDS]
CONTROLS = {
    b"220CC": b"F 269 2 0 1 1 1",  # two free grid choices, a change even with no fuel added
    b"331GH": b"N",                # cannot carry three for heat plus the reserve
    b"331GG": b"F 215 2 1 1 1 1",
}


def cases():
    fixed = (HERE / "races.txt").read_bytes().splitlines()
    short = list(short_races())
    require(len(fixed) == 9 and CONTROLS.keys() <= set(fixed), "fixed cases")
    require(len(short) == 5421 and len(set(LONG)) == 64, "generated cases")
    return fixed + short + BAD + LONG


def opening():
    """Keep *every* minimum action string from a backward search for this fixture."""
    cap, fuel, reserve = 6, 6, 1
    forecast = "GCHGGHCGHGGCCGHG"

    @lru_cache(None)
    def paths(i, fuel, age, tyre, used):
        if i == len(forecast):
            return (0, [()]) if used == 3 and fuel >= reserve else (None, [])
        flag = forecast[i]
        best, wins = None, []
        options = [(0, tyre, 0)]
        if i:
            options.extend((1, t, add) for t in (0, 1) for add in range(cap - fuel + 1))
        for pit, fitted, add in options:
            start = 0 if pit else age
            end = start + 1 + (flag == "H")
            left = fuel + add - ("CGH".index(flag) + 1)
            if left < 0 or end > (4, 6)[fitted]:
                continue
            rest, suffixes = paths(i+1, left, end, fitted, used | (1 << fitted))
            if rest is None:
                continue
            cost = {"C": (130, 130), "G": (90, 94), "H": (97, 96)}[flag][fitted]
            cost += (flag != "C") * start * (2 - fitted) + fuel + add
            cost += pit * (6 if flag == "C" else 21) + 2 * add + rest
            if best is None or cost < best:
                best, wins = cost, []
            if cost == best:
                wins.extend(((pit, fitted, add), *suffix) for suffix in suffixes)
        return best, wins

    times = [(t, plan) for grid in (0, 1)
             for t, plans in [paths(0, fuel, 0, grid, 1 << grid)] for plan in plans]
    winners = sorted(plan for t, plan in times if t == min(times)[0])
    require(min(times)[0] == 1850 and len(set(winners)) == len(winners) == 2, times)
    stops = [(i, tyre, add) for i, (pit, tyre, add) in enumerate(winners[0], 1) if pit]
    require(stops == [(2, 1, 2), (5, 0, 5), (7, 0, 6), (10, 0, 5),
                      (13, 0, 3), (15, 0, 6)], stops)
    return winners


def validate(inputs, data):
    counts = inspect(inputs, data)
    require(counts == (2043, 575, 3451, 11), counts)
    first = data.splitlines()[:17]
    require(first[0] == b"F 1850 2 1 3 0 6", first[0])
    actions = tuple(tuple(map(int, lap.split()[1:4])) for lap in first[1:])
    winners = opening()
    require(actions == winners[0], actions)
    return dict(zip(("finished", "tied", "no_finish", "errors"), counts))
