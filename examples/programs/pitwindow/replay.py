"""Split every driven trace. Rejoin its explicit events and its optimized suffix."""

from dataclasses import replace
import random

import classic
from classic import require
from scenarios import Car, Race, all_plans, apply, render, translate


def events(actions):
    codes = []
    for pit, tyre, add in actions:
        if pit == 2:
            codes.append(chr(ord("O") + add - 1))
        else:
            codes.append(chr(ord("A") + 7*tyre + add) if pit else ".")
    return "".join(codes) or "-"


def record(race, grid, actions):
    return b"R" + race.line()[1:] + f" {grid} {events(actions)}".encode()


def summary(i, car):
    return (f"R {i} {car.fuel} {car.wear} {car.tyre} {car.used} {car.time} "
            f"{car.stops}{car.inventory()}\n").encode()


def seeded(seed):
    rng = random.Random(seed)
    cap = rng.randint(3, 6)
    n = rng.randint(2, 4)
    flags = "".join(rng.choice("GHC") for _ in range(n))
    race = Race(cap, 0, Car(cap, 0, 2, 0, 0), flags, "0" + "1" * (n - 1))
    plans = list(all_plans(race))
    best = min(t for t, _, _ in plans)
    return race, sorted(tuple(a for a, _ in trace) for t, trace, _ in plans if t == best)


def split(race, winners):
    actions = winners[0]
    tyre = actions[0][1]
    grid = race.grid()[tyre]
    cars = [grid]
    for i, action in enumerate(actions):
        after = apply(race, i, cars[-1], action)
        require(isinstance(after, Car), (race, i, action, after))
        cars.append(after)
    final = cars[-1]
    require(final.used == 3 and final.fuel >= race.reserve, final)
    for i, car in enumerate(cars):
        # A faster continuation would improve the global winner. Every equally
        # fast continuation occurs in the complete set of winners for this grid.
        count = sum(w[0][1] == tyre and w[:i] == actions[:i] for w in winners)
        suffix = tuple(zip(actions[i:], cars[i+1:]))
        expected = summary(i, car) + render(final.time, suffix, final, count, car.time)
        yield record(race, tyre, actions[:i]), expected

        # Re-submit just the remaining event stream from the measured cut state.
        tail = replace(race, initial=replace(car, stops=0), flags=race.flags[i:], pits=race.pits[i:])
        end = replace(final, stops=final.stops - car.stops)
        expected = summary(len(suffix), end) + render(end.time, (), end, 1, end.time)
        yield record(tail, "-", actions[i:]), expected


def cases():
    records = list(split(translate(classic.cases()[0]), classic.opening()))
    for seed in range(82000, 82100):
        records.extend(split(*seeded(seed)))
    print(f"seeds=82000..82099 plus opening cuts={len(records)//2}")
    # The valid twin finishes with one stop. Change one input at a time.
    for fields, answer in [
        ("4 4 0 0 1 3 25 GGG 010 - .C.", "R 3 0 2 0 3 334 1\nF 334 1 0 2 0 0"),
        ("4 1 0 0 1 3 25 GGG 010 - .C.", "I 1 fuel"),
        ("4 4 0 0 4 3 25 GGG 010 - .C.", "I 1 wear"),
        ("4 4 0 0 1 3 25 GGG 000 - .C.", "I 2 closed"),
        ("4 4 0 0 1 3 25 GGG 010 - .D.", "I 2 tank"),
        ("4 4 0 0 1 3 25 GGG 010 - ..A", "I 3 closed"),
        ("4 2 0 0 1 3 25 GGG 010 - ..A", "I 2 fuel"),
        ("4 4 0 0 1 3 25 GGG 010 - ..", "R 2 0 3 0 3 217 0\nN"),
        ("4 4 0 0 1 3 25 GGG 010 - .Z.", "E"),
        ("4 4 0 0 1 3 25 GGG 010 - ....", "E"),
        ("4 4 0 0 1 3 25 GGG 010 0 .C.", "E"),
        ("4 4 0 2 0 0 0 GGG 010 - .C.", "E"),
        ("4 4 0 2 0 0 0 GGG 010 2 .C.", "E"),
    ]:
        records.append((("R "+fields).encode(), (answer+"\n").encode()))
    return records
