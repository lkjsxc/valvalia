"""Dictionary model. All handles are plain integers."""


class Field:
    def __init__(self):
        self.next = 0
        self.free = []
        self.clock = 0
        self.commands = []
        self.queue = []
        self.thresholds = {"damage": 1, "heal": 1}
        self.live = {}
        self.rows = {"p": [], "v": []}
        self.current = {}

    def allocate(self):
        if self.free:
            key = self.free.pop()
        elif self.next < 256:
            key = self.next
            self.next += 1
        else:
            return None
        self.current[key % 256] = key
        self.live[key] = {}
        return key

    def release(self, key):
        if key not in self.live:
            return False
        for tag in self.rows:
            self.erase(tag, key)
        del self.live[key]
        if key < 512:
            self.current[key % 256] += 256
            self.free.append(key + 256)
        return True

    def erase(self, tag, key):
        if self.live[key].pop(tag, None) is not None:
            slots = self.rows[tag]
            slots[slots.index(key)] = slots[-1]
            slots.pop()

    def inspect(self, key, emit):
        for tag in self.rows:
            emit(tag, key, *self.live.get(key, {}).get(tag, ["-"]))

    def advance(self, emit):
        for key, row in sorted(self.live.items()):
            if "p" not in row or "v" not in row:
                continue
            old = row["v"].copy()
            for i, velocity in enumerate(old):
                # Tile the line with alternating orientations.
                tile, offset = divmod(row["p"][i] + velocity + 100, 200)
                sign = 1 if tile % 2 == 0 else -1
                row["p"][i] = (offset - 100) * sign
                row["v"][i] = sign * (velocity if offset else abs(velocity))
            if old != row["v"]:
                emit("wall", key, row.get("m", 1))

    def contacts(self):
        from itertools import combinations
        for i, j in combinations(sorted(k for k, row in self.live.items() if "p" in row), 2):
            x, y = self.live[i]["p"]
            u, v = self.live[j]["p"]
            if (u - x) ** 2 + (v - y) ** 2 <= 16:
                yield i, j

    def resolve(self, emit):
        for i, j in self.contacts():
            a, b = self.live[i], self.live[j]
            if "v" not in a or "v" not in b:
                continue
            gaps = [abs(x - y) for x, y in zip(a["p"], b["p"])]
            axis = gaps.index(max(gaps))
            u, v = a["v"], b["v"]
            u[axis], v[axis] = v[axis], u[axis]
            emit("hit", i, j, "xy"[axis])

    def state(self, emit):
        emit("state", self.clock)
        for key, row in sorted(self.live.items()):
            emit("entity", key, *row.get("p", "--"), *row.get("v", "--"),
                 *(row.get(k, "-") for k in "mhl"))
        emit("end")

    def tick(self, emit):
        self.clock += 1
        emit("tick", self.clock)
        self.advance(emit)
        self.resolve(emit)
        self.deliver(emit)
        for key, row in sorted(self.live.items()):
            if "l" in row:
                row["l"] -= 1
                if row["l"] == 0:
                    self.commands.append(("expire", [key]))
        for op, args in self.commands:
            if op == "spawn":
                key = self.allocate()
                if key is None:
                    emit("full")
                    continue
                emit(op, key)
                self.live[key].update(p=args[:2], v=args[2:4], m=args[4], h=args[5], l=args[6])
                for tag in self.rows:
                    self.rows[tag].append(key)
            else:
                key = args[0]
                parts = set(self.live.get(key, {}))
                if self.release(key):
                    emit(op, key)
                    for tag in "lhmvp":
                        if tag in parts:
                            emit("drop", key, tag)
                else:
                    emit("stale", op, key)
        self.commands.clear()
        self.state(emit)

    def deliver(self, emit):
        ready = [item for item in self.queue if item[0] <= self.clock]
        self.queue = [item for item in self.queue if item[0] > self.clock]
        for _, tag, key, amount in ready:
            row = self.live.get(key, {})
            if amount < self.thresholds[tag]:
                emit("filtered", tag, key)
            elif "h" not in row:
                emit("miss", tag, key)
            else:
                delta = amount if tag == "heal" else -amount
                row["h"] = min(1000, max(0, row["h"] + delta))
                emit(tag, key, delta, row["h"])
        self.commands.extend(("death", [k]) for k, row in sorted(self.live.items())
                             if row.get("h") == 0)

    def image(self):
        yield from (1, self.clock, *self.thresholds.values(), self.next)
        for key in self.current.values():
            if key in self.live:
                yield key // 256
            elif key in self.free:
                yield -(key // 256)
            else:
                yield -3
        yield len(self.free)
        yield from (key % 256 for key in self.free)
        for tag, keys in self.rows.items():
            yield len(keys)
            for key in keys:
                yield from (key, *self.live[key][tag])
        for tag in "mhl":
            values = [(key, row[tag]) for key, row in sorted(self.live.items()) if tag in row]
            yield len(values)
            for pair in values:
                yield from pair
        yield len(self.commands)
        for op, args in self.commands:
            yield int(op == "spawn")
            yield from args
        yield len(self.queue)
        for due, op, key, amount in self.queue:
            yield from (key, -amount if op == "damage" else amount, due - self.clock - 1)

    def restore(self, a):
        from collections import deque
        words = deque(a)
        n = words.popleft
        self.__init__()
        assert n() == 1
        self.clock = n()
        self.thresholds = {"damage": n(), "heal": n()}
        self.next = n()
        for i in range(self.next):
            status = n()
            key = i + 256 * min(2, abs(status))
            self.current[i] = key
            if status >= 0:
                self.live[key] = {}
        self.free = [self.current[n()] for _ in range(n())]
        for tag in "pvmhl":
            for _ in range(n()):
                key = n()
                if tag in self.rows:
                    self.rows[tag].append(key)
                    self.live[key][tag] = [n(), n()]
                else:
                    self.live[key][tag] = n()
        for _ in range(n()):
            if n():
                self.commands.append(("spawn", [n() for _ in range(7)]))
            else:
                self.commands.append(("remove", [n()]))
        for _ in range(n()):
            key, delta, delay = n(), n(), n()
            op = "damage" if delta < 0 else "heal"
            self.queue.append((self.clock + delay + 1, op, key, abs(delta)))
        assert not words

    def execute(self, op, a, emit):
        if op == "new":
            key = self.allocate()
            emit("full" if key is None else f"new {key}")
        elif op == "has":
            emit(op, a[0], str(a[0] in self.live).lower())
        elif op == "del":
            emit(op, a[0], str(self.release(a[0])).lower())
        elif op in ("p", "v", "unpos", "unvel"):
            key = a[0]
            tag = "v" if "v" in op else "p"
            if key not in self.live:
                emit("stale", key)
            elif op.startswith("un"):
                self.erase(tag, key)
            else:
                if tag not in self.live[key]:
                    self.rows[tag].append(key)
                self.live[key][tag] = a[1:]
        elif op == "inspect":
            self.inspect(a[0], emit)
        elif op == "audit":
            for key in self.current.values():
                self.inspect(key, emit)
            for tag, rows in self.rows.items():
                for index, key in enumerate(rows):
                    emit(tag.upper(), index, key)
        elif op == "mass":
            if a[0] in self.live:
                self.live[a[0]]["m"] = a[1]
            else:
                emit("stale", a[0])
        elif op == "join":
            for key, row in sorted(self.live.items()):
                if "p" in row and "v" in row:
                    emit("row", key, *row["p"], *row["v"], row.get("m", "-"))
            emit("end")
        elif op == "move":
            self.advance(emit)
            self.execute("join", [], emit)
        elif op == "plan":
            from itertools import permutations
            names = ["motion", "contacts", "events", "age", "commit"]
            for order in permutations(range(5)):
                if all(order.index(i) < order.index(j) for i, j in zip(a[::2], a[1::2])):
                    for i in order:
                        emit("run", names[i])
                    break
            else:
                emit("cycle")
        elif op == "pairs":
            for pair in self.contacts():
                emit("pair", *pair)
            emit("end")
        elif op == "collide":
            self.resolve(emit)
            self.execute("join", [], emit)
        elif op in ("spawn", "remove"):
            self.commands.append((op, a))
        elif op == "state":
            self.state(emit)
        elif op == "tick":
            self.tick(emit)
        elif op == "filter":
            self.thresholds = dict(zip(("damage", "heal"), a))
        elif op in self.thresholds:
            self.queue.append((self.clock + 1 + a[2], op, a[0], a[1]))
        elif op == "save":
            emit("load", *self.image())
        elif op == "load":
            self.restore(a)
        else:
            raise ValueError(op)


def simulate(text):
    field = Field()
    lines = []

    def emit(*args):
        lines.append(" ".join(map(str, args)) + "\n")

    for line in text.splitlines():
        if line.strip():
            op, *args = line.split()
            if op == "reset":
                field = Field()
            else:
                field.execute(op, list(map(int, args)), emit)
    return "".join(lines)
