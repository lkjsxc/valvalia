"""A backward oracle for the held-out race book. Time and counts use Python integers."""

from dataclasses import replace
from itertools import groupby

from classic import require
from scenarios import Car, apply, choices, render


def select(candidates):
    """Costs are integers or (worst, sum) pairs. Count ties before choosing a path."""
    winner = None
    for cost, count, path in candidates:
        if winner is None or cost < winner[0]:
            winner = cost, count, path
        elif cost == winner[0]:
            winner = cost, winner[1]+count, min(winner[2], path)
    return winner


def count(n):
    return n if n < 2**64 else "overflow"


class Oracle:
    def __init__(self, race):
        self.race = race
        self.n = len(race.flags)
        self.layers = [{} for _ in range(self.n+1)]
        # Index each required interval by its one-past-the-end boundary.
        self.credit = [0]*self.n
        for tag, indices in groupby(range(self.n), race.windows.__getitem__):
            run = list(indices)
            if tag != "0":
                for i in run:
                    self.credit[i] = run[-1]+1
        self.need = frozenset(self.credit) - {0}
        self.first = self.key(race.initial, self.need)

    def key(self, car, need):
        k = car.stops if self.race.stop_cap < self.n else 0
        return replace(car, time=0, stops=k), need

    def next_laps(self, i, state):
        car, need = state
        for action in choices(self.race, i, car):
            after = apply(self.race, i, car, action)
            if not isinstance(after, Car) or after.stops > self.race.stop_cap:
                continue
            left = need - {self.credit[i]} if action[0] else need
            if i+1 not in left:
                yield action, after.time, self.key(after, left)

    def visit(self, i, state):
        layer = self.layers[i]
        if state not in layer:
            if i == self.n:
                car, need = state
                legal = not need and car.used == 3 and car.fuel >= self.race.reserve
                layer[state] = (0, 1, ()) if legal else None
            else:
                layer[state] = select(self.suffixes(i, state))
        return layer[state]

    def suffixes(self, i, state):
        for decision, elapsed, after in self.next_laps(i, state):
            best = self.visit(i+1, after)
            if best is not None:
                yield best[0]+elapsed, best[1], (decision,)+best[2]

    def continuation(self, actions):
        state = self.first
        for i, action in enumerate(actions):
            state = next(s for a, _, s in self.next_laps(i, state) if a == action)
        return self.visit(len(actions), state)

    def profile(self):
        sizes = [len(layer) for layer in self.layers]
        peak = max(sizes)
        require(peak <= self.race.limit, (self.race, sizes))
        live = max(a+b for a, b in zip([0]+sizes, sizes))
        packed = ((64+1+11)//12)*8
        fields = [self.n, self.race.limit, peak, live, live*packed] + sizes
        return "M " + " ".join(map(str, fields)) + "\n"

    def trace(self, path, begin=0):
        car = self.race.initial
        steps = []
        for i, action in enumerate(path):
            car = apply(self.race, i, car, action)
            require(isinstance(car, Car), (i, action, car))
            if i >= begin:
                steps.append((action, car))
        return steps, car

    def finish(self, best, prefix=()):
        before = self.trace(prefix)[1]
        steps, end = self.trace(prefix + best[2], len(prefix))
        require(end.time == before.time+best[0], (before, end))
        return render(end.time, steps, end, count(best[1]), before.time).decode()


def policy(left, right, cut):
    """Search backwards through decisions whose two futures are both legal."""
    cache = {}

    def common(i, state):
        if i == cut:
            a, b = left.visit(i, state), right.visit(i, state)
            if a is None or b is None:
                return None
            return (max(a[0], b[0]), a[0]+b[0]), a[1]*b[1], (a[2], b[2])
        if (i, state) not in cache:
            cache[i, state] = select(children(i, state))
        return cache[i, state]

    def children(i, state):
        for action, elapsed, new in left.next_laps(i, state):
            best = common(i+1, new)
            if best is not None:
                (worst, total), ways, (a, b) = best
                yield (worst+elapsed, total+2*elapsed), ways, ((action,)+a, (action,)+b)

    require(left.race.initial.tyre != 2 and left.first == right.first, left.race)
    require(left.race.flags[:cut] == right.race.flags[:cut] and
            left.race.pits[:cut] == right.race.pits[:cut] and left.race != right.race, cut)
    return common(0, left.first)
