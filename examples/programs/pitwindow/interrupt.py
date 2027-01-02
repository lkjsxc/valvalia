"""Interrupt a signed-off race at every boundary. Recompute from measured actions."""

from dataclasses import replace
import random

from alternatives import witness
from classic import require
from inventory import conserve
import replay
from scenarios import Car, Race, all_plans, apply, exact, fastest


def record(original, actual, grid, prior, driven):
    tyre = grid if original.initial.tyre == 2 else "-"
    return b"D"+original.line()[1:] + (f" {tyre} {replay.events(prior)} {replay.events(driven)}"
            f" {actual.flags or '-'} {actual.pits or '-'}").encode()


def due(race, path):
    n = len(path)
    if not n or not race.windows or race.windows[n-1] == "0":
        return 0
    i = n - 1
    while i > 0 and race.windows[i-1] == race.windows[n-1]:
        i -= 1
    return int(not any(pit for pit, _, _ in path[i:]))


def measure(race, grid, actions):
    car = next(c for c in race.grid() if c.tyre == grid)
    for i, action in enumerate(actions):
        car = apply(race, i, car, action)
        require(isinstance(car, Car) and car.stops <= race.stop_cap, (car, race, actions))
        if race.windows and race.windows[i] != "0":
            if i+1 == len(race.flags) or race.windows[i+1] != race.windows[i]:
                require(not due(race, actions[:i+1]), (race, actions))
    return car


def summary(original, actual, grid, prior, driven):
    cut = len(driven)
    finish = measure(original, grid, prior)
    require(finish.used == 3 and finish.fuel >= original.reserve, finish)
    old = measure(original, grid, prior[:cut])
    now = measure(actual, grid, driven)

    def status(car, pending):
        return (f"{car.time} {car.fuel} {car.wear} {car.tyre} {car.used} "
                f"{car.stops} {pending}{car.inventory()}")

    delta = f"{now.time-old.time} {now.fuel-old.fuel} {now.wear-old.wear} {now.stops-old.stops}"
    if now.stock is not None:
        for a, b in zip(now.stock, old.stock):
            delta += " -" if a is None else f" {a-b}"
    return (f"D {cut} {grid} {finish.time} {replay.events(prior)} {replay.events(driven)}\n"
            f"P {status(old, due(original, prior[:cut]))}\n"
            f"R {status(now, due(actual, driven))}\nX {delta}\n").encode(), now


def script(seed):
    rng = random.Random(seed)
    n, cap = rng.randint(2, 4), rng.randint(3, 4)
    flags = "".join(rng.choice("CGH") for _ in range(n))
    start = Car(cap, 0, 2, 0, 0, stock=(2, 2))
    race = Race(cap, 0, start, flags, "0"+"1"*(n-1), "0"+"1"*(n-1), n-1, bool(seed % 2))
    paths = [(time, witness(race, steps)) for time, steps, _ in all_plans(race)]
    _, (grid, prior) = min(paths)
    same_grid = [path for _, (t, path) in paths if t == grid]
    # The driver can have made a different legal service decision.
    driven = rng.choice(same_grid) if seed % 3 == 0 else prior
    for cut in range(n+1):
        actual = race
        if cut and seed % 5 == 0 and flags[cut-1] != "C":
            actual = replace(actual, flags=flags[:cut-1]+"C"+flags[cut:])
        if cut < n:
            future = [i for i in range(cut, n) if prior[i][0]]
            if seed % 2 and future:
                i = future[0]
                actual = replace(actual, pits=race.pits[:i]+"0"+race.pits[i+1:])
            else:
                letter = rng.choice("CGH".replace(flags[cut], ""))
                actual = replace(actual, flags=actual.flags[:cut]+letter+actual.flags[cut+1:])
        yield race, actual, grid, prior, driven[:cut]


def cases():
    scripts = [list(script(seed)) for seed in range(89000, 89080)]
    records, checks = [], []
    closed = changed = locked = 0
    for cuts in scripts:
        require([len(s[-1]) for s in cuts] == list(range(len(cuts))), cuts[0])
        for args in cuts:
            old, actual, grid, prior, driven = args
            closed += actual.pits != old.pits
            changed += actual.flags != old.flags
            locked += prior[:len(driven)] != driven
            head, car = summary(*args)
            end = fastest(all_plans(actual, len(driven), car, driven), car.time)
            records.append((record(*args), head+end))
            records.append((replay.record(actual, grid, driven), replay.summary(len(driven), car)+end))
            checks.append((args, head, car))
    require(min(closed, changed, locked) > 0, (closed, changed, locked))
    print(f"seeds=89000..89079 cuts={len(checks)} closures={closed} "
          f"forecast_changes={changed} different_actions={locked}")
    for invalid, reason in [
        ("D 4 4 0 2 0 0 0 CC 01 0 .H . CC 00", "D 1 0 273 .H .\n"
         "P 134 3 1 0 1 0 0\nR 134 3 1 0 1 0 0\nX 0 0 0 0\nN"),
        ("D 4 4 0 2 0 0 0 CC 01 0 .H .H CC 00", "I 2 closed"),
        ("D 4 4 0 2 0 0 0 CC 00 0 .H . CC 00", "I 2 planned-closed"),
        ("D 4 4 0 2 0 0 0 CC 01 0 .. . CC 01", "I 2 planned-finish"),
        ("D 4 4 0 2 0 0 0 CC 01 0 .H ... CC 01", "E"),
        ("D 4 4 0 2 0 0 0 CC 01 0 . . CC 01", "E"),
        ("D 4 4 0 2 0 0 0 CC 01 0 .H - CC 11", "E"),
        ("D 4 4 0 2 0 0 0 CC 01 0 .H - CX 01", "E"),
        ("D 4 4 0 2 0 0 0 CC 01 0 .H - C 01", "E"),
        ("D 4 4 0 2 0 0 0 CC 01 0 .H - CC 0", "E"),
        ("D 4 4 0 2 0 0 0 CC 01 0 .H - CC 02", "E"),
        ("D 4 4 0 2 0 0 0 CC 01 0 .H - CC 01 x", "E"),
        ("D 1 0 0 0 0 3 0 C 1 1 - B - C 1", "D 0 0 139 B -\n"
         "P 0 0 0 0 3 0 0\nR 0 0 0 0 3 0 0\nX 0 0 0 0\nB"),
    ]:
        records.append((invalid.encode(), (reason+"\n").encode()))
    inputs, check = exact(records)

    def validate(lines, data):
        counts = check(lines, data)
        offset = feasible = blocked = 0
        for i, (args, head, car) in enumerate(checks):
            _, actual, grid, prior, driven = args
            size = len(records[2*i][1])
            item = data[offset:offset+size]
            require(item.startswith(head), item)
            require(item.splitlines()[0].split()[4:] ==
                    [replay.events(prior).encode(), replay.events(driven).encode()], item)
            suffix = item[len(head):]
            offset += size
            size = len(records[2*i+1][1])
            replayed = data[offset:offset+size]
            offset += size
            require(replayed == replay.summary(len(driven), car)+suffix, replayed)
            if suffix == b"N\n":
                blocked += 1
            else:
                conserve(actual, suffix, len(driven), car, driven)
                feasible += 1
        require(feasible and blocked and feasible+blocked == len(checks), counts)
        return dict(counts, scripts=80, cuts=len(checks), feasible=feasible, infeasible=blocked)
    return inputs, validate
