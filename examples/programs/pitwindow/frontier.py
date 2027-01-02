"""Exhaust forecasts and construct exact multiplicities at the u64 boundary."""

from itertools import product

from classic import require
from scenarios import Car, Race, apply, render, tiny_answer


def tiny(quick=False):
    records = []
    for size in range(5):
        for symbols in product("GHC", repeat=size):
            if quick and len(set(symbols)) > 1:
                continue
            flags = "".join(symbols)
            for cap in range(1, 7):
                for race in (Race(cap, 0, Car(cap, 0, 2, 0, 0), flags, ("0"+"1"*size)[:size]),
                             Race(cap, 1, Car(cap//2, 1, 0, 1, 0), flags, "1"*size)):
                    records.append((race.line(), tiny_answer(race)))
    require(len(records) == (156 if quick else 1452), len(records))
    return records


def tied(n, used):
    # A one-unit tank must be filled at every lap. Every fit costs the
    # same under caution. With one compound used, exclude one constant word.
    car = Car(0, 0, int(used == 2), used, 0)
    race = Race(1, 0, car, "C"*n, "1"*n)
    count = 2**n - int(used != 3)
    steps = []
    for i in range(n):
        tyre = int(used == 1 and i == n - 1)
        action = (1, tyre, 1)
        car = apply(race, i, car, action)
        require(isinstance(car, Car), (i, car))
        steps.append((action, car))
    require(car.time == n*139 and car.fuel == 0 and car.used == 3, car)
    return race.line(), render(car.time, steps, car, count if count < 2**64 else "overflow", 0)


def boundaries():
    tie = [tied(n, used) for n, used in ((12, 1), (13, 1), (63, 1), (63, 3),
                                       (64, 1), (64, 2), (64, 3))]
    require(b"18446744073709551615" in tie[4][1] and b"overflow" in tie[-1][1], tie[-1][0])
    one = Race(1, 0, Car(1, 0, 0, 3, 0), "C", "0")
    split = Race(1, 0, Car(0, 0, 0, 3, 0), "C", "1")
    for n in (-1, 0, 1, 2, 4095, 4096, 4097):
        ans = tiny_answer(one) if 1 <= n <= 4096 else b"E\n"
        tie.append((one.line()+f" {n}".encode(), ans))
    tie.append((split.line()+b" 1", b"B\n"))
    tie.append((split.line()+b" 2", tiny_answer(split)))
    tie.append((b"P 1 1 0 2 0 0 0 G 0 1", b"B\n"))
    tie.append((b"P 1 1 0 2 0 0 0 G 0 2", b"N\n"))
    return tie
