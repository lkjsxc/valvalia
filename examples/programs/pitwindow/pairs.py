"""Enumerate all pairs of legal paths with equal pre-announcement decisions."""

from collections import defaultdict
from dataclasses import replace
import random

from alternatives import decode, witness
from classic import require
from replay import events
from scenarios import Car, Race, all_plans, exact, tiny_answer


def record(a, b, cut):
    return b"T" + a.line()[1:] + f" {cut+1} {b.flags or '-'} {b.pits or '-'}".encode()


def branch(which, car, actions):
    return (f"{which} {car.time} {car.fuel} {car.wear} {car.tyre} {car.stops} "
            f"{events(actions)}{car.inventory()}\n")


def answer(a, b, cut):
    right = defaultdict(list)
    for time, steps, car in all_plans(b):
        grid, actions = witness(b, steps)
        right[grid, actions[:cut]].append((time, actions, car))
    count = 0
    best = first = None
    for t1, trace, left in all_plans(a):
        grid, x = witness(a, trace)
        for t2, y, other in right[grid, x[:cut]]:
            if a == b and x != y:
                continue
            score = (max(t1, t2), t1 + t2)
            if best is None or score < best:
                best, first, count = score, None, 0
            if score == best:
                count += 1
                if first is None or (grid, x, y) < first[0]:
                    first = ((grid, x, y), left, other)
    if not count:
        return b"N\n"
    (grid, x, y), left, other = first
    return (f"T {best[0]} {best[1]} {count} {grid}\n"
            + branch(1, left, x) + branch(2, other, y)).encode()


def verify(a, b, cut, data):
    header, *lines = data.decode("ascii").splitlines()
    _, worst, total, count, grid = header.split()
    require(count == "overflow" or int(count) > 0, header)
    require(len(lines) == 2, data)
    paths, times = [], []
    for i, (line, race) in enumerate(zip(lines, (a, b)), 1):
        trace, car = decode(race, int(grid), line.split()[6])
        paths.append(tuple(action for action, _ in trace))
        times.append(car.time)
        require(line+"\n" == branch(i, car, paths[-1]), line)
    require(paths[0][:cut] == paths[1][:cut], paths)
    require((max(times), sum(times)) == (int(worst), int(total)), header)
    if a == b:
        require(paths[0] == paths[1], paths)
    return paths


def seeded(seed):
    rng = random.Random(seed)
    n = rng.randint(2, 4)
    cut = rng.randrange(n)
    capacity = rng.randint(3, 4)
    opens = set(rng.sample(range(n), 2))
    flags = "".join(rng.choice("CCGH") for _ in range(n))
    pits = "".join("1" if i in opens else "0" for i in range(n))
    tyre = rng.choice([0, 1, 2])
    if tyre == 2:
        pits = "0"+pits[1:]
    stock = tuple(rng.choice([1, 2, None]) for _ in range(2))
    car = Car(capacity, 0, tyre, 0 if tyre == 2 else 3, 0, stock=stock)
    tags = "0"*n if seed % 3 else "1"*n
    a = Race(capacity, 0, car, flags, pits, tags, 2, bool(seed % 2))
    if seed % 4 == 0 and "1" in pits[cut:]:
        b = replace(a, pits=pits[:cut]+pits[cut:].replace("1", "0", 1))
    else:
        changed = rng.choice("GHC".replace(flags[cut], ""))
        b = replace(a, flags=flags[:cut] + changed + flags[cut+1:])
    require(a != b, seed)
    return a, b, cut


def cases():
    pairs = [seeded(seed) for seed in range(88000, 88060)]
    first = Race(4, 0, Car(0, 0, 0, 3, 0), "CC", "10")
    second = replace(first, flags="CH")
    informed = max(int(tiny_answer(r).split()[1]) for r in (first, second))
    require(informed == 273 and answer(first, second, 1).startswith(b"T 281 529 1 0\n"), informed)
    pairs.extend([(first, second, 1), (first, second, 0)])
    singles = []
    for a, _, cut in pairs[:12]+[(first, second, 2)]:
        pairs.append((a, a, cut))
        single = tiny_answer(a)
        both = answer(a, a, cut)
        if single.startswith(b"F "):
            require(single.split()[1:3] == [both.split()[1], both.split()[3]], a)
            path = verify(a, a, cut, both)[0]
            require([tuple(map(int, row.split()[1:4])) for row in single.splitlines()[1:]]
                    == list(path), single)
        else:
            require(single == both == b"N\n", a)
        singles.append((a.line(), single))
    records = [(record(a, b, cut), answer(a, b, cut)) for a, b, cut in pairs]
    # One free initial stay then 32 binary tyre choices on each branch.
    left = Race(1, 0, Car(1, 0, 0, 3, 0), "C"*33, "1"*33)
    right = replace(left, pits="0"+"1"*32)
    pairs.append((left, right, 0))
    events_text = "."+"B"*32
    records.append((record(left, right, 0), (f"T 4579 9158 overflow 0\n"
                    f"1 4579 0 1 0 32 {events_text}\n2 4579 0 1 0 32 {events_text}\n").encode()))
    records.extend(singles)
    for tail in [b" 0 CH 10", b" 4 CH 10", b" 3 CH 10", b" 2 CH 00", b" 2 XH 10",
                 b" 2 H 10", b" 2 CH 1", b" 2 CH 12", b" 2 CH", b" 2 CH 10 x"]:
        records.append((b"T"+first.line()[1:]+tail, b"E\n"))
    records.append((b"T"+first.line()[1:]+b" 1 2 CH 10", b"B\n"))
    records.append((b"T 4 4 0 2 0 0 0 CC 01 1 GC 11", b"E\n"))
    inputs, check = exact(records)

    def validate(lines, data):
        counts = check(lines, data)
        offset = replayed = 0
        for (a, b, cut), (_, expected) in zip(pairs, records):
            item = data[offset:offset + len(expected)]
            if item.startswith(b"T "):
                verify(a, b, cut, item)
                replayed += 2
            offset += len(expected)
        require(replayed == counts["T"]*2, counts)
        return dict(counts, replayed=replayed, seeded_pairs=60, identical=13)
    return inputs, validate
