"""Write and independently verify a full, reproducible JSON Lines race book."""

from collections import defaultdict
from copy import deepcopy
from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
import random
import statistics
import sys

from classic import require
from inventory import conserve
import interrupt
from oracle import Oracle, count, policy
import pairs
import replay
from scenarios import Car, Race, render

SEEDS = range(90000, 90096)


def fixture(seed):
    rng = random.Random(seed)
    n = (16, 32, 64)[(seed - SEEDS.start)//32]
    cut = 2*rng.randrange(n//4, n//2)
    family = seed % 4
    if family == 0:
        # Force a stop per lap. One spare hard set gives equal-cost witnesses.
        flags = "C"+"".join(rng.choice("CG") for _ in range(n-1))
        a = Race(2, 0, Car(0, 0, 0, 3, seed, stock=(n, 1)), flags,
                 "1"*n, "12"*(n//2), n, False, 12)
        b = replace(a, flags=flags[:cut]+flags[cut:].translate(str.maketrans("CG", "GC")))
    elif family == 1:
        # Every second pit is closed. The preceding stop must cover both laps.
        blocks = [rng.choice(["GC", "CG"]) for _ in range(n//2)]
        flags = "".join(blocks)
        a = Race(3, 0, Car(0, 0, 1, 3, seed, stock=(1, n//2)), flags,
                 "10"*(n//2), "1122"*(n//4), n//2, False, 24)
        b = replace(a, flags=flags[:cut]+flags[cut:cut+2][::-1]+flags[cut+2:])
    elif family == 2:
        # Choose between refuelling and resetting hard wear in heat.
        flags = "".join(rng.choice("GH") for _ in range(n))
        a = Race(3, 0, Car(0, 1, 1, 3, seed, stock=(0, None)), flags,
                 "1"*n, "0"*n, n, True, 16)
        b = replace(a, flags=flags[:cut]+flags[cut:].translate(str.maketrans("GH", "HG")))
    else:
        # A late caution or closure changes the need to carry fuel ahead.
        blocks = [rng.choice([("GG", "11"), ("CC", "10"), ("GC", "11"), ("CC", "11")])
                  for _ in range(n//2)]
        flags, pits = ("".join(x) for x in zip(*blocks))
        a = Race(2, 0, Car(0, 0, 0, 3, seed, stock=(None, 0)), flags,
                 pits, "1100"*(n//4), n, True, 16)
        change = ("GG", "11") if pits[cut+1] == "0" else ("CC", "10")
        b = replace(a, flags=flags[:cut]+change[0]+flags[cut+2:],
                    pits=pits[:cut]+change[1]+pits[cut+2:])
    return a, b, cut


def entry(seed):
    a, b, cut = fixture(seed)
    oracles = (Oracle(a), Oracle(b))
    grid, start = a.initial.tyre, a.initial.time
    runs = []

    def add(line, reply):
        runs.append([line.decode("ascii"), reply])

    singles = []
    for engine in oracles:
        best = engine.visit(0, engine.first)
        require(best is not None, seed)
        singles.append(best[2])
        add(b"M"+engine.race.line()[1:], engine.profile()+engine.finish(best))

    (worst, total), ways, paths = policy(*oracles, cut)
    header = f"T {worst+start} {total+2*start} {count(ways)} {grid}\n"
    results = [oracle.trace(path)[1] for oracle, path in zip(oracles, paths)]
    add(pairs.record(a, b, cut), header + pairs.branch(1, results[0], paths[0])
        + pairs.branch(2, results[1], paths[1]))
    for race, actions, end in zip((a, b), paths, results):
        replayed = replay.summary(len(actions), end) + render(end.time, (), end, 1, end.time)
        add(replay.record(race, "-", actions), replayed.decode())
    locked = paths[0][:cut]
    change = (a, b, grid, singles[0], locked)
    head, _ = interrupt.summary(*change)
    tail = oracles[1].continuation(locked)
    require(locked+tail[2] == paths[1], seed)
    add(interrupt.record(*change), head.decode()+oracles[1].finish(tail, locked))
    return dict(seed=seed, laps=len(a.flags), state_cap=a.limit, announcement=cut+1, runs=runs)


def review(expected, actual):
    """Reject wrong balances and noncanonical ties before checking exact bytes."""
    seed = expected["seed"]
    a, b, cut = fixture(seed)
    require(set(expected) == set(actual), seed)
    for key in expected.keys()-{"runs"}:
        require(actual[key] == expected[key], (seed, key))
    for i, race in enumerate((a, b)):
        text = actual["runs"][i][1].split("\n", 1)[1].encode("ascii")
        try:
            steps, _ = conserve(race, text)
        except ValueError as error:
            raise ValueError("intermediate balance") from error
        canonical = expected["runs"][i][1].splitlines()[2:]
        ordered = [tuple(map(int, row.split()[1:4])) for row in canonical]
        require([action for action, _ in steps] == ordered, "canonical tie order")
    pair = actual["runs"][2][1].encode("ascii")
    paths = pairs.verify(a, b, cut, pair)
    for i, race in enumerate((a, b)):
        line = actual["runs"][i+3][0]
        require(line.encode() == replay.record(race, "-", paths[i]), line)
    require(actual["runs"] == expected["runs"], (seed, "book mismatch"))


def mutants(original):
    def reject(item, reason):
        try:
            review(original, item)
        except ValueError as error:
            require(str(error) == reason, error)
            print("detected", reason)
        else:
            raise ValueError("changed book accepted")

    wrong = deepcopy(original)
    lines = wrong["runs"][0][1].splitlines()
    lap = lines[2].split()
    lap[-2] = str(int(lap[-2])+1)
    lines[2] = " ".join(lap)
    wrong["runs"][0][1] = "\n".join(lines)+"\n"
    reject(wrong, "intermediate balance")

    # Swap the chosen first fit under caution. Regenerate every balance so
    # this alternative finishes legally with exactly the same winning time.
    tied = deepcopy(original)
    race = fixture(tied["seed"])[0]
    profile, finish = tied["runs"][0][1].split("\n", 1)
    steps, end = conserve(race, finish.encode())
    actions = [a for a, _ in steps]
    require(actions[0][:2] == (1, 0) and race.flags[0] == "C", actions)
    actions[0] = (1, 1, actions[0][2])
    new, last = Oracle(race).trace(actions)
    require(last.time == end.time and int(finish.split()[2]) >= 2, last)
    alternate = render(last.time, new, last, finish.split()[2], race.initial.time)
    conserve(race, alternate)
    tied["runs"][0][1] = profile+"\n"+alternate.decode("ascii")
    reject(tied, "canonical tie order")


def profiles(entries):
    groups = defaultdict(list)
    for item in entries:
        for _, reply in item["runs"][:2]:
            header = reply.splitlines()[0].split()
            n, limit, peak, live, size, *layers = map(int, header[1:])
            require(n == item["laps"] and limit == item["state_cap"], header)
            require(len(layers) == n+1 and max(layers) == peak <= limit, header)
            require(max(x+y for x, y in zip(layers, layers[1:])) == live, header)
            require(size == live*48, header)
            groups[n].append((limit, peak, live, size))
    for n, values in sorted(groups.items()):
        limits, peaks, live, sizes = zip(*values)
        print(f"laps={n} profiles={len(peaks)} limits={sorted(set(limits))} "
              f"peak_median={statistics.median(peaks)} peak_max={max(peaks)} "
              f"adjacent_max={max(live)} packed_bytes_max={max(sizes)}")


def cases():
    entries = [entry(seed) for seed in SEEDS]
    pairs_in_order = [run for item in entries for run in item["runs"]]
    inputs = [s.encode("ascii") for s, _ in pairs_in_order]
    expected = "".join(t for _, t in pairs_in_order).encode("ascii")
    require(len(inputs) == 96*6, len(inputs))
    profiles(entries)
    mutants(entries[0])

    def unpack(lines, data):
        stream = io.BytesIO(data)
        records = iter(lines)
        for item in entries:
            received = []
            for _, reply in item["runs"]:
                raw = b"".join(stream.readline() for _ in range(reply.count("\n")))
                received.append([next(records).decode("ascii"), raw.decode("ascii")])
            yield dict(item, runs=received)
        require(not stream.read() and next(records, None) is None, "extra book data")

    def validate(lines, data):
        require(inputs == lines, "book input order")
        for i, observed in enumerate(unpack(lines, data)):
            review(entries[i], observed)
        require(data == expected, "book output differs from backward oracle")
        return dict(races=96, profiles=192, pairs=96, replays=192, replans=96)

    def save(build, data):
        file = build / "race-book.jsonl"
        content = "".join(json.dumps(item, sort_keys=True, separators=(",", ":"))+"\n"
                          for item in unpack(inputs, data)).encode("ascii")
        file.write_bytes(content)
        verify(file)
    return inputs, validate, save


def verify(file):
    data = file.read_bytes()
    items = [json.loads(line) for line in data.splitlines()]
    require(len(items) == len(SEEDS), "incomplete book")
    for seed, actual in zip(SEEDS, items):
        review(entry(seed), actual)
    mutants(items[0])
    print(f"verified races={len(items)} seeds=90000..90095 sha256={hashlib.sha256(data).hexdigest()}")


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
