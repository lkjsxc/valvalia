"""Small, independent model. Copy all mutable board data at the clock edge."""
from copy import deepcopy
from dataclasses import dataclass
from itertools import product

DIRECTIONS = [(0, 0), (0, -1), (1, 0), (0, 1), (-1, 0)]


@dataclass
class Robot:
    at: int
    energy: int
    full: bool = False


class Board:
    def __init__(self, line):
        op, w, h, limit, a, ea, b, eb, tiles, cargo = line.split()
        assert op == "M" and int(w) * int(h) == len(tiles) == len(cargo)
        self.w, self.limit = int(w), int(limit)
        self.robots = [Robot(int(a), int(ea)), Robot(int(b), int(eb))]
        self.tiles = tiles
        self.layer = list(map(int, cargo))
        self.time = self.status = self.delivered = 0
        self.total = sum(self.layer)

    def neighbor(self, at, direction):
        dx, dy = DIRECTIONS[direction]
        x, y = at % self.w + dx, at // self.w + dy
        if 0 <= x < self.w and 0 <= y < len(self.tiles) // self.w:
            return y * self.w + x

    def actions(self, i):
        bot = self.robots[i]
        allowed = {0: bot.at}
        other = self.robots[1-i]
        open_tiles = {'0', '2', '3', '4', '5', '7'}
        for robot in self.robots:
            if self.tiles[robot.at] in '57':
                open_tiles.add(str(int(self.tiles[robot.at]) + 1))
        for d in range(1, 5):
            dst = self.neighbor(bot.at, d)
            if not bot.energy or dst is None or self.layer[dst] == 4:
                continue
            if dst == other.at and other.energy < 12:
                allowed[7] = bot.at
            if self.tiles[dst] == '4' and self.layer[dst] < 2:
                allowed[d+7] = bot.at
            if self.tiles[dst] in open_tiles:
                allowed[d] = dst
        loose = self.layer[bot.at] & 1
        if loose and not bot.full:
            allowed[5] = bot.at
        if bot.full and (not loose or self.tiles[bot.at] == '2'):
            allowed[6] = bot.at
        return allowed

    def legal(self):
        return "L " + " / ".join(" ".join(map(str, sorted(self.actions(i)))) for i in range(2))

    def destinations(self, pair):
        # Enumerate give-way and proceed options. Pick the largest jointly
        # feasible moving set. A tie between two single moves blocks both.
        start = tuple(r.at for r in self.robots)
        options = [{p, self.actions(i).get(pair[i], p)} for i, p in enumerate(start)]
        feasible = {}
        for x, y in product(*options):
            if x != y and (y, x) != start:
                count = (x != start[0]) + (y != start[1])
                feasible.setdefault(count, []).append((x, y))
        best = feasible[max(feasible)]
        return best[0] if len(best) == 1 else start

    def energy(self):
        return sum(bot.energy for bot in self.robots)

    def advance(self, pair):
        assert self.status == 0
        result, accepted, delta = deepcopy(self), 0, 0
        result.time += 1
        braced = set()
        flux = [0, 0]
        for i, dst in enumerate(self.destinations(pair)):
            order, bot = pair[i], result.robots[i]
            if self.actions(i).get(order) != dst:
                continue
            accepted |= 1 << i
            if dst != bot.at:
                bot.energy -= 1
                delta -= 1
                bot.at = dst
            elif order == 5:
                bot.full = True
                result.layer[dst] ^= 1
            elif order == 6:
                bot.full = False
                if self.tiles[dst] == '2':
                    result.delivered += 1
                else:
                    result.layer[dst] |= 1
            elif order == 7:
                flux[i] -= 1
                flux[1-i] += 1
            elif order > 7:
                target = self.neighbor(dst, order - 7)
                if target in braced:
                    accepted ^= 1 << i
                else:
                    braced.add(target)
                    result.layer[target] += 2
                    bot.energy -= 1
                    delta -= 1
        lost = 0
        for i, robot in enumerate(result.robots):
            robot.energy += flux[i]
            if not pair[i] and self.tiles[robot.at] == '3':
                gain = min(2, 12-robot.energy)
                robot.energy += gain
                delta += gain
            old = self.robots[i].at
            if old != robot.at and self.tiles[old] == '4' and result.layer[old] < 2:
                lost += result.layer[old]
                result.layer[old] = 4
        if any(result.layer[bot.at] == 4 for bot in result.robots):
            result.status = 3
        elif lost:
            result.status = 4
        elif result.delivered == self.total:
            result.status = 1
        elif result.time >= self.limit:
            result.status = 2
        assert result.energy() == self.energy() + delta
        assert all(0 <= bot.energy <= 12 for bot in result.robots)
        assert self.total == (lost + result.delivered + sum(r.full for r in result.robots)
                              + sum(v & 1 for v in result.layer))
        return result, accepted

    def record(self):
        values = [self.time, self.status, self.delivered]
        for bot in self.robots:
            values.extend((bot.at, bot.energy, int(bot.full)))
        values.extend((''.join(map(str, self.layer)), self.energy()))
        return 'S ' + ' '.join(map(str, values))
