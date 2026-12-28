"""Read a narrow fragment of canonical, already checked valvalia IR.

The only special input is an empty three-word pool and a checkpoint selector.
There is no catalogue of methods, recipes, sizes or cleanup costs.
"""

from dataclasses import dataclass, field
import operator
import shlex


class Unknown(Exception):
    """A missing premise or an unsupported operation."""


class Refused(Exception):
    """A concrete violation of the requested protocol."""


class Trap(Exception):
    """An explicit IR trap reached on this path."""


def require(ok, why):
    if not ok:
        raise Unknown(why)


@dataclass
class Function:
    name: str
    arity: int
    result: int
    locals: list = field(default_factory=list)
    code: list = field(default_factory=list)
    skip: dict = field(default_factory=dict)


class Unit:
    def __init__(self, ir):
        lines = iter(ir.splitlines())
        require(next(lines) == "valvalia-ir 1", "expected valvalia IR")
        self.types = []
        self.functions = []
        self.by_name = {}
        fn = None
        for line in lines:
            if not line:
                continue
            head, *args = shlex.split(line)
            if head in ("source", "seal-members"):
                continue
            if head == "type":
                self.types.append(args)
            elif head == "fn":
                name, arity, result = args
                fn = Function(name, int(arity), int(result))
                self.by_name[name] = len(self.functions)
                self.functions.append(fn)
                blocks = []
            elif head == "local":
                fn.locals.append((args[0], int(args[1])))
            elif head == "endfn":
                require(not blocks, "unclosed control structure")
                fn = None
            elif head.startswith("@") and fn:
                pc = len(fn.code)
                op, *words = args
                if op in ("else", "end"):
                    fn.skip[blocks.pop()] = pc + 1
                if op in ("if", "else", "loop"):
                    blocks.append(pc)
                fn.code.append((head, op, words))
            else:
                raise Unknown("unsupported IR record " + head)

        require(self.types[4] == ["usize", "int", "64", "unsigned"], "need u64 usize")
        pool = ["Pool", "struct", "move", "cap", "4", "live", "4", "peak", "4"]
        require(self.types.count(pool) == 1, "expected one cap/live/peak Pool")
        self.pool = self.types.index(pool)
        self.linear = {i for i, t in enumerate(self.types) if t[1:3] == ["struct", "consume"]}

    def bind(self, name, param):
        require(name in self.by_name, "no emitted function " + name)
        root = self.by_name[name]
        f = self.functions[root]
        require((f.arity, f.result) == (2, 0) and f.locals[1] == ("stop", 4),
                "expected (pool, stop: usize) -> ()")
        p, ty = f.locals[0]
        require(p == param and self.types[ty][1:] == ["ref", "mut", str(self.pool)],
                "wrong provider parameter")
        return root


# Preserve these as symbols through assignments, tuple fields and calls.
# The only eliminations are the two comparisons in binary().
POOL, CAP, STOP = object(), object(), object()
MAX = (1 << 64) - 1
OPS = {"+": operator.add, "-": operator.sub, "*": operator.mul,
       "/": operator.floordiv, "%": operator.mod, ">": operator.gt,
       "==": operator.eq, "!=": operator.ne}


@dataclass(frozen=True)
class Owner:
    ordinal: int
    acquisition: str
    payload: tuple
    held: int


@dataclass(frozen=True)
class Attempt:
    phase: str
    ordinal: int
    live: int
    need: int
    path: str


@dataclass(frozen=True)
class Failure:
    low: int
    high: int
    attempt: Attempt
    trap: str
    location: str


class Trace:
    def __init__(self, unit, root, stop, cap):
        self.unit, self.root, self.stop, self.cap = unit, root, stop, cap
        self.fields = [CAP, 0, 0]
        self.tested = set()
        self.owners = []
        self.stack = []
        self.cleanup = {}
        self.phase = None
        self.pending = None
        self.attempts = []
        self.failures = []
        self.site = ""

    def read(self, value, place):
        if not place:
            return value
        if value is POOL and place[:2] == ["deref", "field"] and len(place) == 3:
            return self.fields[int(place[2])]
        if isinstance(value, Owner):
            value = value.payload
        require(isinstance(value, tuple) and place[0] == "field", "unresolved read")
        return self.read(value[int(place[1])], place[2:])

    def store(self, place, value):
        require(self.phase and place[:2] == ["deref", "field"] and len(place) == 3
                and type(value) is int, "unaccounted pool write")
        index = int(place[2])
        _, live, peak = self.fields
        if index == 2:
            require(value == max(live, peak), "wrong peak store")
        elif index == 1:
            if value > live:
                require(self.pending and self.pending.need == value <= self.cap,
                        "increase without matching capacity guard")
                self.pending = None
            else:
                require(value < live and not self.pending, "unmatched release")
            self.changes.append(value - live)
        else:
            raise Unknown("capacity overwritten")
        self.fields[index] = value

    def binary(self, op, x, y, ty):
        if x is STOP and op == "==" and type(y) is int and y > 0:
            require(not self.pending, "selector during pending charge")
            self.tested.add(y)
            return self.stop == y
        if y is CAP and op == ">" and type(x) is int:
            live = self.fields[1]
            require(self.phase and not self.pending and x > live, "ambiguous capacity test")
            self.pending = Attempt(*self.phase, live, x, self.site)
            self.attempts.append(self.pending)
            return x > self.cap
        require(type(x) in (int, bool) and type(y) in (int, bool) and op in OPS,
                "unsupported comparison or calculation " + op)
        require(op not in ("/", "%") or y != 0, "division by zero")
        value = OPS[op](x, y)
        require((type(value) is bool and ty == 1) or
                (type(value) is int and ty == 4 and 0 <= value <= MAX),
                "outside checked usize arithmetic")
        return value

    def action(self, target, args, callers):
        """Recognize an owner boundary by its checked signature at the root."""
        f = self.unit.functions[target]
        start = self.fields[1]
        site = self.site
        edge = f"{site}->f{target}"
        opening = f.result in self.unit.linear
        if opening:
            require(args and args[0] is POOL and all(type(v) in (int, bool) for v in args[1:]),
                    "non-scalar acquisition inputs")
            if self.cleanup:
                raise Refused(f"{edge} acquired after settlement began")
            ordinal = len(self.owners) + 1
            self.phase = ("hold", ordinal)
        else:
            require(f.result == 0 and len(args) == 3 and isinstance(args[0], Owner)
                    and args[1] is POOL and type(args[2]) is bool, "unclassified pool call")
            owner, _, cancel = args
            ordinal = owner.ordinal
            require(self.stack, "settlement without tracked owner")
            if self.stack[-1] is not owner:
                raise Refused(f"{edge} settled #{ordinal} before #{self.stack[-1].ordinal}")
            if cancel != bool(self.stop):
                raise Refused(f"{edge} owner #{ordinal} cancel={cancel} at stop={self.stop}")
            self.phase = ("cancel" if cancel else "commit", ordinal)

        self.changes = []
        result = self.call(target, args, callers)
        self.site = site
        self.phase = None
        require(not self.pending, "charge without store")
        if opening:
            n = self.fields[1] - start
            require(n > 0 and self.changes == [n], "expected one held allocation")
            owner = Owner(ordinal, edge, result, n)
            self.owners.append(owner)
            self.stack.append(owner)
            return owner

        # Temporary acquisitions can nest or follow one another. Measure
        # their high water above the full prefix, before its owner is freed.
        require(self.changes and self.changes[-1] == -owner.held, "missing owner release")
        temp = []
        live = high = 0
        for delta in self.changes[:-1]:
            if delta > 0:
                temp.append(delta)
            else:
                require(temp and temp.pop() == -delta, "unmatched temporary release")
            live += delta
            high = max(high, live)
        require(not temp and (cancel or high == 0), "scratch survives or used on success")
        self.stack.pop()
        self.cleanup[ordinal] = (target, high)
        return result

    def call(self, index, args, callers=()):
        require(index not in callers, f"recursive call to f{index}")
        f = self.unit.functions[index]
        env = dict(enumerate(args))
        prefix = self.site + " / " if callers else ""
        pc = 0
        while pc < len(f.code):
            loc, op, w = f.code[pc]
            self.site = f"{prefix}f{index}.{pc}{loc}"
            pc += 1
            if op in ("drop", "drop-if", "end"):
                # No custom destruction records are admitted by this parser.
                continue
            if op == "else" or op == "if" and not env[int(w[0])]:
                pc = f.skip[pc - 1]
                continue
            if op == "if":
                continue
            if op == "trap":
                raise Trap(w[0])
            if op == "return":
                return env[int(w[0])]
            if op == "assign":
                value, dest = env[int(w[0])], int(w[1])
                if len(w) == 2:
                    env[dest] = value
                else:
                    require(env[dest] is POOL, "unresolved assignment")
                    self.store(w[2:], value)
                continue
            require(op in ("int", "read", "struct", "unit", "unary", "binary", "borrow", "call"),
                    "unsupported instruction " + op)
            d = int(w[0])
            ty = f.locals[d][1]
            if op == "int":
                require(ty in (1, 4), "only bool and usize literals")
                value = bool(int(w[1])) if ty == 1 else int(w[1]) & MAX
            elif op == "unit":
                value = None
            elif op == "struct":
                require(ty != self.unit.pool, "second provider")
                value = tuple(env[int(k)] for k in w[1:])
            elif op == "read":
                value = self.read(env[int(w[2])], w[3:])
            elif op == "borrow":
                require(w[1] == "mut" and w[3:] == ["deref"] and env[int(w[2])] is POOL,
                        "unresolved loan")
                value = POOL
            elif op == "unary":
                require(w[1] == "!" and ty == 1, "unsupported unary operation")
                value = not env[int(w[2])]
            elif op == "binary":
                value = self.binary(w[1], env[int(w[2])], env[int(w[3])], ty)
            elif op == "call":
                target = int(w[1])
                actual = [env[int(k)] for k in w[2:]]
                if index == self.root and (POOL in actual or ty in self.unit.linear):
                    value = self.action(target, actual, callers + (index,))
                else:
                    value = self.call(target, actual, callers + (index,))
            env[d] = value
        raise Unknown("no return")

    def run(self):
        self.call(self.root, [POOL, STOP])
        require(not self.stack and not self.pending and self.fields[1] == 0, "outstanding debt")
        self.peak = max((a.need for a in self.attempts), default=0)
        require(self.fields[2] == self.peak, "observed peak disagrees with live stores")

    def partition(self):
        # On the full-capacity path, each new high water cuts off one
        # interval. On that interval the first failed comparison must lead
        # to a trap with no further cap tests. Check that path separately.
        low = 0
        for i, attempt in enumerate(self.attempts):
            if attempt.need <= low:
                continue
            high = attempt.need - 1
            failed = Trace(self.unit, self.root, self.stop, high)
            try:
                failed.run()
            except Trap as err:
                require(failed.attempts == self.attempts[:i + 1] and failed.pending == attempt,
                        "first failure is not a terminal capacity trap")
                self.failures.append(Failure(low, high, attempt, str(err), failed.site))
            else:
                raise Unknown("capacity shortfall did not trap")
            low = high + 1


@dataclass
class Answer:
    verdict: str
    reason: str
    paths: list = field(default_factory=list)
    recipes: list = field(default_factory=list)
    minimum: int | None = None

    def frontier(self):
        """Earliest checkpoint, then first failed attempt within it."""
        low = 0
        for path in self.paths[1:] + self.paths[:1]:
            for fail in path.failures:
                if fail.high >= low:
                    yield low, fail.high, path.stop, fail
                    low = fail.high + 1

    def first(self, cap):
        for low, high, stop, failure in self.frontier():
            if low <= cap <= high:
                return stop, failure
        return None


def advise(unit, name, param, slots):
    trace = None
    try:
        root = unit.bind(name, param)
        paths = []
        stop = 0
        while True:
            trace = Trace(unit, root, stop, MAX)
            trace.run()
            if not stop:
                full = trace
                count = len(full.owners)
                require(full.tested == set(range(1, count + 1)), "noncanonical checkpoint tests")
            else:
                if trace.owners != full.owners[:stop]:
                    raise Refused(f"stop={stop} does not cancel the first {stop} acquisitions")
                for i, (target, high) in trace.cleanup.items():
                    require(full.cleanup[i][0] == target, "different settlement method")
                    if i < stop:
                        require(paths[i].cleanup[i][1] == high, "prefix-dependent scratch")
            trace.partition()
            paths.append(trace)
            if stop == count:
                break
            stop += 1
        recipes = [(o.held, paths[o.ordinal].cleanup[o.ordinal][1]) for o in full.owners]
        prefix = minimum = 0
        for i, (n, h) in enumerate(recipes, 1):
            prefix += n
            minimum = max(minimum, prefix + h)
            require(paths[i].peak == minimum, "prefix peak disagrees with actual path")
        require(full.peak == prefix, "success peak disagrees with held sum")
        answer = Answer("accepted", "", paths, recipes, minimum)
        if slots is not None and slots < minimum:
            stop, fail = answer.first(slots)
            a = fail.attempt
            answer.verdict = "refused"
            answer.reason = (f"stop={stop} {a.phase} #{a.ordinal} at {a.path} "
                             f"live={a.live} add={a.need - a.live} short={a.need - slots}")
        return answer
    except Refused as err:
        return Answer("refused", str(err))
    except (Unknown, Trap, RecursionError, MemoryError) as err:
        site = f" at {trace.site}" if trace else ""
        return Answer("unknown", f"{type(err).__name__} {err}{site}")
