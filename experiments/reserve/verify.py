"""Check reserve evidence against canonical, already admitted valvalia IR.

No producer imports. Only typed, acyclic direct calls with plain data and a
single exclusive parameter origin. Both input and output are advisory.
"""

from dataclasses import dataclass, field
import hashlib
import json
import operator
import re


class Unsupported(Exception):
    pass


class Invalid(Exception):
    pass


class Short(Exception):
    pass


def need(ok, reason):
    if not ok:
        raise Unsupported(reason)


def require(ok, reason):
    if not ok:
        raise Invalid(reason)


def equal(a, b):
    # Keep booleans distinct from 0 and 1. Compare every key and occurrence.
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


@dataclass
class Body:
    name: str
    params: int
    result: int
    locals: list = field(default_factory=list)
    code: list = field(default_factory=list)
    jump: dict = field(default_factory=dict)
    loan: list = field(default_factory=list)


def decode(ir):
    lines = iter(ir.splitlines())
    need(next(lines) == "valvalia-ir 1", "IR revision")
    types, bodies = [], []
    for line in lines:
        if not line:
            continue
        need(re.fullmatch(r'(?:[^\s"\\#]+|"[^"\\]*")(?: (?:[^\s"\\#]+|"[^"\\]*"))*', line),
             "outside canonical unescaped IR")
        tag, *args = [s.strip('"') for s in re.findall(r'"[^"]*"|\S+', line)]
        if tag == "type":
            types.append(args)
        elif tag == "fn":
            name, count, result = args
            f = Body(name, int(count), int(result))
            bodies.append(f)
            blocks = []
        elif tag == "local":
            f.locals.append((args[0], int(args[1])))
        elif tag == "return-leaf":
            f.loan.append(args)
        elif tag.startswith("@"):
            pc = len(f.code)
            f.code.append(args)
            if args[0] in ("else", "end"):
                f.jump[blocks.pop()] = pc + 1
            if args[0] in ("if", "loop", "else"):
                blocks.append(pc)
        else:
            need(tag in ("source", "seal-members", "endfn"), "unknown record " + tag)
    return types, bodies


# Walk both arms, even after a return. Enumerate effects, transfers and
# branches before doing any arithmetic or using a proposed exit or cost.
SITES = set("borrow read assign call if binary struct drop drop-if return trap".split())
OTHER = set("unit int unary else end".split())


class Program:
    def __init__(self, ir, name, param):
        types, self.bodies = decode(ir)
        i, = [i for i, b in enumerate(self.bodies) if b.name == name]
        self.root = i
        f = self.bodies[i]
        pool, = [j for j, t in enumerate(types) if
                 t == ["Pool", "struct", "move", "cap", "4", "live", "4", "peak", "4"]]
        ref = f.locals[0][1]
        need((f.params, f.result, f.locals[:2]) == (2, 0, [(param, ref), ("stop", 4)])
             and types[ref][1:] == ["ref", "mut", str(pool)]
             and types[4] == ["usize", "int", "64", "unsigned"], "entry or provider")
        self.provider = [i, 0, ref, pool]
        self.linear = {j for j, t in enumerate(types) if t[1:3] == ["struct", "consume"]}

        def plain(j):
            t = types[j]
            return j in (0, 1, 4) or (j != pool and t[1] == "struct" and
                                      t[2] in ("copy", "move") and all(
                                          plain(int(k)) for k in t[4::2]))

        seen = set()
        self.rows = []

        def walk(index, callers):
            need(index not in callers, "recursive edge")
            if index in seen:
                return
            seen.add(index)
            b = self.bodies[index]
            need(not b.loan and b.result != ref, f"returned loan f{index} {b.loan}")
            for op, *w in b.code:
                if op == "call":
                    walk(int(w[1]), callers | {index})
            for pc, (op, *w) in enumerate(b.code):
                at = f"f{index}.{pc}"
                need(op in SITES | OTHER, f"{at} unsupported {op}")
                if op in SITES:
                    self.rows.append([index, pc, op, *w])
                if op == "borrow":
                    need(w[1] == "mut" and w[3:] == ["deref"] and
                         b.locals[int(w[2])][1] == ref, at + " unresolved borrow")
                if op in ("drop", "drop-if"):
                    need(len(w) == 1, at + " projected drop")
            for _, j in b.locals:
                need(j == ref or plain(j) or
                     (j in self.linear and all(plain(int(k)) for k in types[j][4::2])),
                     f"f{index} unsupported storage t{j}")

        walk(i, set())
        self.rows.sort()
        self.count = sum(op == "call" and f.locals[int(w[0])][1] in self.linear
                         for op, *w in f.code)
        need(self.count, "no acquisition")


MAX = 2**64 - 1
STOP, CAP = object(), object()
ARITH = {"+": operator.add, "*": operator.mul, "-": operator.sub,
         "/": operator.floordiv, "%": operator.mod, ">": operator.gt,
         "==": operator.eq, "!=": operator.ne}


@dataclass(frozen=True)
class Ticket:
    site: str
    target: int
    inputs: tuple
    payload: tuple
    held: int


class Path:
    def __init__(self, program, stop, cap=MAX):
        self.p, self.stop, self.cap = program, stop, cap
        # No other instruction may construct a reference from scratch.
        # Assignments, direct calls and checked deref reborrows transport this token.
        self.origin = object()
        self.live = self.peak = 0
        self.pending = None
        self.tested = set()
        self.guards, self.writes, self.delta = [], [], []
        self.owners, self.stack, self.settled, self.methods = [], [], [], {}

    def binary(self, op, x, y, at, guarded):
        if x is STOP:
            need(op == "==" and type(y) is int and 1 <= y <= self.p.count
                 and not self.pending, at + " selector")
            self.tested.add(y)
            return y == self.stop
        if y is CAP:
            need(op == ">" and guarded and type(x) is int and x > self.live
                 and not self.pending, at + " capacity guard")
            self.guards.append([at, self.live, x])
            self.pending = x
            return x > self.cap
        need(type(x) is type(y) is int and op in ARITH, at + " operands")
        result = ARITH[op](x, y)
        need(0 <= result <= MAX, at + " usize overflow")
        return result

    def write(self, at, field, value):
        need(type(value) is int and (self.pending or 0) <= self.cap, at + " failed store")
        if field == 1:
            if value > self.live:
                require(value == self.pending, at + " unguarded charge")
                self.pending = None
            else:
                require(value < self.live and not self.pending, at + " bad release")
            self.delta.append(value - self.live)
            self.live = value
        else:
            require(field == 2 and value == max(self.live, self.peak), at + " provider write")
            self.peak = value
        self.writes.append([at, self.p.root, 0, field, value])

    def action(self, at, target, args):
        b = self.p.bodies[target]
        first = len(self.delta)
        if b.result in self.p.linear:
            need(args[0] is self.origin and all(type(x) in (bool, int) for x in args[1:]),
                 at + " acquisition arguments")
            require(not self.settled, at + " acquisition after settlement")
            payload = self.call(target, args, at + "/")
            changes = self.delta[first:]
            require(len(changes) == 1 and changes[0] > 0 and not self.pending,
                    at + " acquisition charge")
            ticket = Ticket(at, target, tuple(args[1:]), payload, changes[0])
            self.stack.append(ticket)
            self.owners.append(ticket)
            return ticket

        need(b.result == 0 and len(args) == 3 and args[1] is self.origin and
             isinstance(args[0], Ticket) and type(args[2]) is bool, at + " settlement")
        owner, _, cancel = args
        require(self.stack and owner is self.stack[-1], at + " settlement order")
        require(cancel == bool(self.stop), at + " wrong disposition")
        self.call(target, [owner.payload, self.origin, cancel], at + "/")
        changes = self.delta[first:]
        require(changes and changes[-1] == -owner.held and not self.pending,
                at + " owner release")
        scratch, high, depth = [], 0, 0
        for n in changes[:-1]:
            if n > 0:
                scratch.append(n)
            else:
                require(scratch and scratch.pop() == -n, at + " scratch release")
            depth += n
            high = max(high, depth)
        require(not scratch and (cancel or not high), at + " scratch balance")
        self.stack.pop()
        self.settled.append([owner.site, at, cancel, high])
        self.methods[owner.site] = (target, high)

    def call(self, index, args, prefix):
        f = self.p.bodies[index]
        env = dict(enumerate(args))
        pc = 0
        while pc < len(f.code):
            at = f"{prefix}f{index}.{pc}"
            op, *w = f.code[pc]
            pc += 1
            if op in ("drop", "drop-if", "end"):
                continue  # All reachable types have no user cleanup.
            if op == "else" or op == "if" and env[int(w[0])] is False:
                pc = f.jump[pc - 1]
                continue
            if op == "if":
                need(env[int(w[0])] is True, at + " condition")
                continue
            if op == "trap":
                need((self.pending or 0) > self.cap, at + " noncapacity trap")
                raise Short(at, w[0])
            if op == "return":
                self.exit = at
                return env[int(w[0])]
            d = int(w[0])
            ty = f.locals[d][1]
            if op == "assign":
                dest = int(w[1])
                if len(w) == 2:
                    env[dest] = env.pop(d)
                else:
                    need(env[dest] is self.origin and w[2:4] == ["deref", "field"]
                         and len(w) == 5 and prefix, at + " unresolved store")
                    self.write(at, int(w[4]), env.pop(d))
                continue
            if op == "unit":
                value = None
            elif op == "int":
                value = bool(int(w[1])) if ty == 1 else int(w[1]) & MAX
            elif op == "struct":
                need(prefix or ty not in self.p.linear, at + " fabricated root owner")
                value = tuple(env.pop(int(k)) for k in w[1:])
            elif op == "borrow":
                value = env[int(w[2])]
                need(value is self.origin, at + " reborrow origin")
            elif op == "read":
                src = int(w[2])
                value = env[src]
                if value is self.origin:
                    need(w[3:5] == ["deref", "field"] and len(w) == 6, at + " pool read")
                    value = (CAP, self.live, self.peak)[int(w[5])]
                else:
                    for i in range(3, len(w), 2):
                        need(w[i] == "field" and isinstance(value, tuple), at + " projection")
                        value = value[int(w[i + 1])]
                    if w[1] == "move" and len(w) == 3:
                        del env[src]
            elif op == "unary":
                v = env.pop(int(w[2]))
                need(w[1] == "!" and type(v) is bool, at + " unary")
                value = not v
            elif op == "binary":
                value = self.binary(w[1], env.pop(int(w[2])), env.pop(int(w[3])),
                                    at, f.code[pc] == ["if", w[0]])
            elif op == "call":
                target = int(w[1])
                actual = [env.pop(int(k)) for k in w[2:]]
                if not prefix and (ty in self.p.linear or any(
                        x is self.origin or isinstance(x, Ticket) for x in actual)):
                    value = self.action(at, target, actual)
                else:
                    need(ty not in self.p.linear, at + " nested owner")
                    value = self.call(target, actual, at + "/")
            else:
                raise Unsupported(at + " " + op)
            env[d] = value
        raise Unsupported("fallthrough")

    def run(self):
        self.call(self.p.root, [self.origin, STOP], "")
        require(not (self.live or self.stack or self.pending), self.exit + " outstanding debt")
        require(self.peak == max(g[2] for g in self.guards), self.exit + " peak")

    def evidence(self):
        # A capacity is observable only at a matched guard. Each new
        # high splits off one interval with a single common first failure.
        failures, low = [], 0
        for i, (at, _, amount) in enumerate(self.guards):
            if amount <= low:
                continue
            short = Path(self.p, self.stop, amount - 1)
            try:
                short.run()
            except Short as err:
                require(short.guards == self.guards[:i + 1] and short.pending == amount,
                        at + " wrong first failure")
                failures.append([low, amount - 1, at, *err.args, short.live, short.peak,
                                 [o.site for o in short.stack]])
            else:
                raise Invalid(at + " missing trap")
            low = amount
        return dict(stop=self.stop, exit=self.exit, peak=self.peak, guards=self.guards,
                    owners=[[o.site, o.held] for o in self.owners], settlements=self.settled,
                    writes=self.writes, failures=failures)


@dataclass
class Decision:
    verdict: str
    reason: str
    minimum: int | None = None
    paths: list = field(default_factory=list)


def check(ir, name, param, slots, cert):
    p = Program(ir, name, param)
    need(slots is None or type(slots) is int and 0 <= slots <= MAX, "slot bound")
    require(type(cert) is dict and set(cert) == {
        "ir", "request", "provider", "sites", "paths", "minimum"}, "certificate keys")
    require(cert["ir"] == hashlib.sha256(ir.encode()).hexdigest(), "stale IR")
    require(equal(cert["request"], [name, param, "cancel_after_each", slots]), "request")
    require(equal(cert["provider"], p.provider), "provider origin")
    rows = cert["sites"]
    require(type(rows) is list, "sites")
    for n, row in enumerate(p.rows):
        require(n < len(rows) and equal(row, rows[n]),
                f"site f{row[0]}.{row[1]} {row[2]} missing or changed")
    require(len(rows) == len(p.rows), "extra site")
    proposed = cert["paths"]
    require(type(proposed) is list and len(proposed) == p.count + 1 and
            all(type(q) is dict and equal(q.get("stop"), k) for k, q in enumerate(proposed)),
            "exit inventory")

    for k, q in enumerate(proposed):
        require(set(q) == {"stop", "exit", "peak", "guards", "owners", "settlements",
                           "writes", "failures"}, f"stop {k} keys")
        require(all(type(q[key]) is list and len(q[key]) == (k or p.count)
                    for key in ("owners", "settlements")), f"stop {k} transfers")

    # Only equality with 1..count can observe STOP. Thus zero represents
    # every remaining selector, even along a short-capacity prefix.
    exits, scratch = [], {}
    for k in range(p.count + 1):
        path = Path(p, k)
        path.run()
        if k == 0:
            full = path
            need(len(full.owners) == p.count and full.tested == set(range(1, p.count + 1)),
                 "checkpoint coverage")
        else:
            require(path.owners == full.owners[:k], f"stop {k} changed prefix")
            for owner, (method, high) in path.methods.items():
                require(method == full.methods[owner][0], owner + " changed settlement")
                need(scratch.setdefault(owner, high) == high, owner + " varying scratch")
        exits.append(path.evidence())
    for k, path in enumerate(exits):
        for key, value in path.items():
            require(equal(value, proposed[k][key]), f"stop {k} {key}")
    minimum = max(path["peak"] for path in exits)
    require(equal(minimum, cert["minimum"]), "minimum")
    if slots is not None and slots < minimum:
        for path in exits[1:] + exits[:1]:
            for low, high, guard, trap, label, *_ in path["failures"]:
                if low <= slots <= high:
                    reason = f"stop {path['stop']} {guard} -> {trap} {label}"
                    return Decision("refused", reason, minimum, exits)
        raise Unsupported("budget witness missing")
    return Decision("accepted", "", minimum, exits)


def verify(ir, name, param, slots, cert):
    try:
        return check(ir, name, param, slots, cert)
    except Invalid as err:
        return Decision("refused", str(err))
    except (Unsupported, LookupError, TypeError, ValueError, ArithmeticError, Short,
            RecursionError, MemoryError, StopIteration) as err:
        return Decision("unknown", f"{type(err).__name__} {err}")
