"""Independent enumeration of small races and accounting for reported traces."""

from dataclasses import dataclass, replace
import itertools

import classic
from classic import require


@dataclass(frozen=True)
class Car:
    fuel: int
    wear: int
    tyre: int
    used: int
    time: int
    stops: int = 0
    stock: tuple[int | None, int | None] | None = None

    def inventory(self):
        if self.stock is None:
            return ""
        return "".join(" -" if n is None else f" {n}" for n in self.stock)


@dataclass(frozen=True)
class Race:
    cap: int
    reserve: int
    initial: Car
    flags: str
    pits: str
    windows: str | None = None
    stop_cap: int = 64
    splash: bool = False
    limit: int = 4096

    def line(self):
        a = self.initial
        settings = "" if self.limit == 4096 else f" {self.limit}"
        if self.windows is not None or a.stock is not None or self.stop_cap < 64:
            tags = self.windows if self.windows is not None else "0"*len(self.flags)
            settings = f" {self.limit} {tags or '-'} {self.stop_cap}"
            if a.stock is not None:
                settings += a.inventory() + f" {int(self.splash)}"
        return (f"P {self.cap} {a.fuel} {self.reserve} {a.tyre} {a.wear} {a.used} "
                f"{a.time} {self.flags or '-'} {self.pits or '-'}{settings}").encode()

    def grid(self):
        if self.initial.tyre != 2:
            return [self.initial]
        return [replace(self.initial, tyre=t, used=1 << t) for t in (0, 1)]


def translate(record):
    cap, fuel, reserve = map(int, record[:3].decode())
    flags = record[3:].decode()
    return Race(cap, reserve, Car(fuel, 0, 2, 0, 0), flags, "0" + "1" * (len(flags) - 1))


def same_classic(data, cases):
    old = [line for line in cases if line not in classic.BAD]
    expected = b"".join(row for row in data.splitlines(keepends=True) if row != b"E\n")

    def check(inputs, result):
        require(len(inputs) == len(old) and result == expected, "translation differs")
        counts = classic.inspect(old, result)
        require(counts[-1] == 0 and counts[0] > 0, counts)
        if len(cases) == 5505:
            require(len(old) == 5494 and counts == (2043, 575, 3451, 0), counts)
        return dict(valid=len(old), replayed=counts[0])
    return check


def apply(race, i, before, action):
    """Each action is a (pit, tyre, amount) triple. Validate every balance."""
    pit, tyre, add = action
    fuel, wear, time = before.fuel, before.wear, before.time
    flag = race.flags[i]
    stock = before.stock
    if pit:
        if race.pits[i] == "0":
            return "closed"
        if not 0 <= add <= race.cap - fuel:
            return "tank"
        if pit == 1:
            if stock is not None and stock[tyre] is not None:
                if stock[tyre] == 0:
                    return "stock"
                stock = tuple(n - 1 if j == tyre else n for j, n in enumerate(stock))
            wear = 0
        else:
            require(pit == 2 and race.splash and add > 0 and tyre == before.tyre, action)
            time -= 4
        fuel += add
        time += (6 if flag == "C" else 21) + add * 2
    else:
        require((tyre, add) == (before.tyre, 0), action)
    require(tyre in (0, 1), tyre)
    pace, burn, damage = {
        "C": (130, 1, 1),
        "G": ((90+2*wear, 94+wear)[tyre], 2, 1),
        "H": ((97+2*wear, 96+wear)[tyre], 3, 2),
    }[flag]
    time += fuel + pace
    if fuel < burn:
        return "fuel"
    if wear + damage > (4, 6)[tyre]:
        return "wear"
    return Car(fuel - burn, wear + damage, tyre, before.used | (1 << tyre),
               time, before.stops + int(bool(pit)), stock)


def choices(race, i, car):
    yield (0, car.tyre, 0)
    if race.pits[i] == "1":
        for tyre, add in itertools.product([0, 1], range(race.cap - car.fuel + 1)):
            yield (1, tyre, add)
        if race.splash:
            for add in range(1, race.cap - car.fuel + 1):
                yield (2, car.tyre, add)


def compliant(race, actions):
    if sum(bool(a[0]) for a in actions) > race.stop_cap:
        return False
    if race.windows is not None:
        for tag, indices in itertools.groupby(range(len(actions)), race.windows.__getitem__):
            if tag != "0" and not any(actions[i][0] for i in indices):
                return False
    return True


def all_plans(race, start=0, initial=None, prefix=()):
    """Expand each legal path. Keep duplicate states and filter only at the finish."""
    def extend(i, car, steps):
        if i == len(race.flags):
            if (car.used == 3 and car.fuel >= race.reserve
                    and compliant(race, prefix + tuple(a for a, _ in steps))):
                yield car.time, steps, car
            return
        for action in choices(race, i, car):
            after = apply(race, i, car, action)
            if isinstance(after, Car):
                yield from extend(i+1, after, steps + ((action, after),))

    for car in race.grid() if initial is None else [initial]:
        yield from extend(start, car, ())


def render(time, steps, last, count, elapsed):
    stops = sum(bool(a[0]) for a, _ in steps)
    rows = [f"F {time} {count} {last.fuel} {last.wear} {last.tyre} {stops}{last.inventory()}"]
    for i, ((pit, tyre, add), car) in enumerate(steps, 1):
        rows.append(f"{i} {pit} {tyre} {add} {car.fuel} {car.wear} "
                    f"{car.time - elapsed} {car.time}{car.inventory()}")
        elapsed = car.time
    return ("\n".join(rows)+"\n").encode()


def fastest(plans, elapsed):
    best, count, first = None, 0, None
    for time, steps, car in plans:
        key = tuple(action for action, _ in steps)
        if best is None or time < best:
            best, count, first = time, 0, None
        if time == best:
            count += 1
            if first is None or key < first[0]:
                first = (key, steps, car)
    if not count:
        return b"N\n"
    return render(best, first[1], first[2], count, elapsed)


def tiny_answer(race):
    return fastest(all_plans(race), race.initial.time)


def replace_field(line, index, value):
    fields = line.split(b" ")
    fields[index] = str(value).encode()
    return b" ".join(fields)


def limits(limit):
    # Each numeric bound and its neighbours, including both tyre-specific wear limits.
    records = []
    base = Race(6, 1, Car(1, 1, 0, 3, 17), "C", "1")
    for name, pos, low, high in [
            ("cap", 1, 1, 6), ("fuel", 2, 0, 6), ("reserve", 3, 0, 6),
            ("wear", 5, 0, 4), ("time", 7, 0, 1_000_000_000)]:
        for x in sorted({low-1, low, low+1, high-1, high, high+1}):
            if low <= x <= high:
                alt = (replace(base, **{name: x}) if pos in (1, 3) else
                       replace(base, initial=replace(base.initial, **{name: x})))
                records.append((alt.line(), tiny_answer(alt)))
            else:
                records.append((replace_field(base.line(), pos, x), b"E\n"))
    for t in range(-1, 4):
        for used in range(-1, 5):
            r = replace(base, initial=Car(1, 0, t, used, 0), pits="0")
            valid = (t, used) in {(0, 1), (0, 3), (1, 2), (1, 3), (2, 0)}
            records.append((r.line(), tiny_answer(r) if valid else b"E\n"))
    for age in (-1, 0, 1, 5, 6, 7):
        r = replace(base, initial=Car(1, age, 1, 2, 17))
        records.append((r.line(), tiny_answer(r) if 0 <= age <= 6 else b"E\n"))
    # Keep the earlier 16-lap extended controls in the final population.
    # At length 17 the record is now valid but cannot finish on one fuel tick.
    for n in sorted({0, 1, 15, 16, 17, limit-1, limit, limit+1}):
        r = replace(base, flags="C"*n, pits="0"*n)
        records.append((r.line(), tiny_answer(r) if n <= limit else b"E\n"))
    for car in (Car(0, 4, 0, 3, 90), Car(1, 6, 1, 2, 0), Car(1, 0, 2, 0, 0)):
        r = replace(base, initial=car, flags="", pits="")
        records.append((r.line(), tiny_answer(r)))
    for raw in (b"P", b"P ", b"P  6 1 1 0 1 3 17 C 1", base.line() + b" ",
                base.line() + b" extra", base.line().replace(b" 6 ", b" 06 "),
                base.line().replace(b" 6 ", b" +6 "), base.line().replace(b"C", b"?"),
                base.line()[:-1]+b"2", base.line()[:-1]+b"11", base.line()[:-1]+b"-",
                base.line().replace(b"17", b"9"*40), b"P 6 4 1 2 0 0 0 C 1",
                b"P 6 4 1 2 1 0 0 C 0", b"P 6 4 1 2 0 0 1 C 0",
                b"P 6 4 1 0 1 1 0 - 0", b"P 6 4 1 0 1 1 0 X 0",
                b"P 6 4 1 0 1 1 0 C \xff", b"P 6 4 1 0 1 1 0 C 1\r"):
        records.append((raw, b"E\n"))
    for r in (Race(6, 1, Car(4, 1, 0, 1, 96), "CHG", "101"),
              Race(5, 0, Car(3, 4, 0, 3, 0), "H", "0"),
              Race(5, 0, Car(3, 4, 0, 3, 0), "H", "1")):
        records.append((r.line(), tiny_answer(r)))
    return records


def exact(records):
    cases, answers = zip(*records)
    expected = b"".join(answers)

    def validate(inputs, data):
        require(list(cases) == inputs, "fixture order")
        if data != expected:
            for i, (a, b) in enumerate(itertools.zip_longest(expected.splitlines(),
                                                            data.splitlines()), 1):
                require(a == b, (i, a, b))
            raise ValueError("wrong delimiter")
        return {kind: sum(row.startswith(kind.encode()) for row in answers)
                for kind in sorted({x.split()[0].decode() for x in answers})}
    return list(cases), validate
