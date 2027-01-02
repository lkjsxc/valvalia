"""Stock conservation, service decisions and the original unlimited-stock model."""

from dataclasses import replace
import random

from classic import require
from scenarios import Car, Race, apply, compliant, exact, render, tiny_answer
import windows


def seeded(seed):
    race = windows.seeded(seed)
    rng = random.Random(seed + 100000)
    stock = tuple(rng.choice([0, 1, 2, None]) for _ in range(2))
    return replace(race, initial=replace(race.initial, stock=stock), splash=rng.choice([True, False]))


def conserve(race, record, begin=0, initial=None, prefix=()):
    """Apply decisions from the reported rows. Check every balance and the header."""
    header, *rows = record.decode("ascii").splitlines()
    fields = header.split()
    require(fields[0] == "F" and len(rows) == len(race.flags)-begin, header)
    require(fields[2] == "overflow" or int(fields[2]) > 0, header)
    car = race.initial if initial is None else initial
    if car.tyre == 2:
        require(rows, header)
        car = race.grid()[int(rows[0].split()[2])]
    elapsed = car.time
    steps = []
    for i, row in enumerate(rows, begin):
        action = tuple(map(int, row.split()[1:4]))
        car = apply(race, i, car, action)
        require(isinstance(car, Car), (i, row, car))
        steps.append((action, car))
    require(car.used == 3 and car.fuel >= race.reserve, car)
    require(compliant(race, prefix + tuple(a for a, _ in steps)), header)
    require(render(car.time, steps, car, fields[2], elapsed) == record, (race, record))
    return steps, car


def cases():
    fuel = Race(2, 0, Car(0, 2, 0, 3, 0, stock=(0, 0)), "G", "1", "1", 1, True)
    hard = Race(3, 0, Car(3, 4, 0, 1, 0, stock=(0, 1)), "H", "1", "0", 1, True)
    require(tiny_answer(fuel) == b"F 117 1 0 3 0 1 0 0\n1 2 0 2 0 3 117 117 0 0\n", fuel)
    require(tiny_answer(hard) == b"F 120 1 0 2 1 1 0 0\n1 1 1 0 0 2 120 120 0 0\n", hard)
    races = [fuel, hard, replace(fuel, splash=False), replace(hard, splash=False)]
    races.extend(seeded(s) for s in range(86000, 86180))
    records = [(r.line(), tiny_answer(r)) for r in races]
    # Unlimited stocks with fuel-only disabled. All original columns must agree.
    for seed in range(86200, 86264):
        base = windows.seeded(seed)
        race = replace(base, initial=replace(base.initial, stock=(None, None)))
        old, new = tiny_answer(base), tiny_answer(race)
        require(new.replace(b" - -\n", b"\n") == old, (base, new, old))
        races.extend([base, race])
        records.extend([(base.line(), old), (race.line(), new)])
    boundary = replace(fuel, initial=replace(fuel.initial, stock=(63, 64)))
    races.append(boundary)
    records.append((boundary.line(), tiny_answer(boundary)))
    for text, expected in [
        ("R 2 0 0 0 2 3 0 G 1 4096 1 1 0 0 1 - P",
         "R 1 0 3 0 3 117 1 0 0\nF 117 1 0 3 0 0 0 0"),
        ("R 2 0 0 0 2 3 0 G 1 4096 1 1 0 0 1 - C", "I 1 stock"),
        ("R 2 0 0 0 3 3 0 G 1 4096 1 1 0 0 1 - P", "R 1 0 4 0 3 119 1 0 0\nF 119 1 0 4 0 0 0 0"),
        ("R 2 0 0 0 4 3 0 G 1 4096 1 1 0 0 1 - P", "I 1 wear"),
        ("R 2 0 0 0 2 3 0 G 1 4096 1 1 0 0 0 - P", "E"),
        ("R 2 0 0 0 2 3 0 G 1 4096 1 1 0 0 1 - U", "E"),
        ("R 6 0 0 1 1 3 0 H 1 4096 0 1 - - 1 - T",
         "R 1 3 3 1 3 132 1 - -\nF 132 1 3 3 1 0 - -"),
        ("R 3 0 0 2 0 0 0 - - 4096 - 0 0 0 1 1 -", "R 0 0 0 1 2 0 0 0 0\nN"),
    ]:
        records.append((text.encode(), (expected+"\n").encode()))
    for invalid in ["65 0 0", "0 65 1", "-1 1 0", "0 -1 1", "1 1 2", "1 1 -1", "1 1", "- 1 01"]:
        records.append((b"P 2 0 0 0 2 3 0 G 1 4096 1 1 "+invalid.encode(), b"E\n"))
    inputs, check = exact(records)

    def validate(lines, data):
        counts = check(lines, data)
        offset = replayed = 0
        for r, (_, expected) in zip(races, records):
            item = data[offset:offset + len(expected)]
            if item.startswith(b"F "):
                conserve(r, item)
                replayed += 1
            offset += len(expected)
        require(replayed == counts["F"], counts)
        return dict(counts, replayed=replayed, unlimited_pairs=64)
    return inputs, validate
