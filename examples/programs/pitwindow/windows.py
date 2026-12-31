"""Pit closures, contiguous service intervals and full-race stop caps."""

from dataclasses import replace
import random

from classic import require
from scenarios import Car, Race, apply, all_plans, fastest, tiny_answer
import replay


def seeded(seed):
    rng = random.Random(seed)
    n = rng.randint(1, 5)
    cap = rng.randint(2, 5)
    tyre = rng.choice([0, 1, 2])
    wear = 0 if tyre == 2 else rng.randrange(5+2*tyre)
    used = 0 if tyre == 2 else rng.choice([1 << tyre, 3])
    start = Car(rng.randint(1, cap), wear, tyre, used, 0)
    flags = "".join(rng.choice("CCGH") for _ in range(n))
    pits = "".join(rng.choice("0111") for _ in range(n))
    if tyre == 2:
        pits = "0" + pits[1:]
    tags = "".join(rng.choice("000112") for _ in range(n))
    return Race(cap, rng.randrange(2), start, flags, pits, tags, rng.randint(0, n))


def cases():
    races = [seeded(s) for s in range(85000, 85300)]
    adjacent = Race(3, 0, Car(3, 0, 0, 3, 0), "CCC", "111", "112", 2)
    races.extend([adjacent, replace(adjacent, stop_cap=1),
                  replace(adjacent, pits="110"), replace(adjacent, pits="101"),
                  replace(adjacent, windows="101"), replace(adjacent, windows="000", stop_cap=0),
                  replace(adjacent, windows="122", stop_cap=64)])
    records = [(r.line(), tiny_answer(r)) for r in races]
    expected = [b"F", b"N", b"N", b"F", b"F", b"F", b"F"]
    require([ans[:1] for _, ans in records[300:]] == expected, records[300:])
    race = Race(3, 0, Car(3, 0, 2, 0, 0), "GCC", "010", "011", 1)
    start = race.grid()[0]
    actions = ((0, 0, 0), (1, 1, 1))
    for i, action in enumerate(actions):
        start = apply(race, i, start, action)
    answer = fastest(all_plans(race, 2, start, actions), start.time)
    require(answer.startswith(b"F "), answer)
    records.append((replay.record(race, 0, actions), replay.summary(2, start) + answer))
    for control, answer in [
        ("R 3 3 0 0 0 3 0 CCC 111 4096 112 2 - ..A", "I 2 window"),
        ("R 3 3 0 0 0 3 0 CCC 111 4096 112 1 - A.A", "I 3 stops"),
        ("R 3 3 0 0 0 3 0 CCC 110 4096 112 2 - A.A", "I 3 closed"),
        ("P 3 3 0 0 0 3 0 CCC 110 4096 111 65", "E"),
        ("P 3 3 0 0 0 3 0 CCC 110 4096 111 -1", "E"),
        ("P 3 3 0 0 0 3 0 CCC 110 4096 113 2", "E"),
        ("P 3 3 0 0 0 3 0 CCC 110 4096 11 2", "E"),
        ("P 3 3 0 0 0 3 0 CCC 110 4096 1111 2", "E"),
        ("P 3 3 0 0 0 3 0 CCC 110 4096 111", "E"),
        ("P 3 3 0 0 0 3 0 - - 4096 - 0", "F 0 1 3 0 0 0"),
    ]:
        records.append((control.encode(), (answer+"\n").encode()))
    return records
