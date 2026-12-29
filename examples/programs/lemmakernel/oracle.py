"""Independent record verifier using immutable trees and ordered contexts."""
import re


class Parser:
    def __init__(self, text):
        self.tokens = re.findall(r"->|[A-Za-z][A-Za-z_0-9]*|[^\s]", text)
        self.pos = 0
        self.env = []

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else ""

    def pop(self):
        value = self.tokens[self.pos]
        self.pos += 1
        return value

    def take(self, token):
        if self.peek() != token:
            return False
        self.pop()
        return True

    def done(self, value):
        assert not self.peek()
        return value

    def args(self):
        args = []
        if not self.take(")"):
            while True:
                args.append(self.term())
                if self.take(")"):
                    break
                assert self.take(",")
        return tuple(args)

    def term(self):
        name = self.pop()
        assert name[0].islower() and name not in ("forall", "exists", "false")
        if self.take("("):
            return ("f:" + name, *self.args())
        if name in self.env:
            return ("#" + str(self.env[::-1].index(name)),)
        return ("v:" + name,)

    def expr(self, minimum=0):
        if self.take("("):
            lhs = self.expr()
            assert self.take(")")
        elif self.take("!"):
            lhs = ("!", self.expr(4))
        elif self.peek() in ("forall", "exists"):
            q, x = self.pop(), self.pop()
            assert x[0].islower() and self.take(".")
            self.env.append(x)
            lhs = (q, self.expr())
            self.env.pop()
        elif self.take("false"):
            lhs = ("false",)
        elif self.peek()[0].isupper():
            name = self.pop()
            lhs = (name, *self.args()) if self.take("(") else (name,)
        else:
            a = self.term()
            assert self.take("=")
            lhs = ("=", a, self.term())
        prec = {"->": 1, "|": 2, "&": 3}
        while prec.get(self.peek(), -1) >= minimum:
            op = self.pop()
            lhs = (op, lhs, self.expr(prec[op] + (op != "->")))
        return lhs


def formula(text):
    p = Parser(text)
    return p.done(p.expr())


def term(text):
    p = Parser(text)
    return p.done(p.term())


def replace(tree, old, new, depth=0):
    bound = ("#" + str(depth),)
    if tree == (old if old is not None else bound):
        return new if new is not None else bound
    depth += tree[0] in ("forall", "exists")
    return (tree[0], *(replace(t, old, new, depth) for t in tree[1:]))


def occurs(x, tree):
    return tree == x or any(occurs(x, t) for t in tree[1:])


def sequent(text):
    left, right = text.split("|- ")
    p = Parser(left)
    assumptions = []
    while p.peek():
        assumptions.append(p.expr())
        if not p.take(","):
            break
    return p.done(tuple(assumptions)), formula(right)


def derive(op, parents, arg):
    groups = [list(ctx) for ctx, _ in parents]
    conclusions = [body for _, body in parents]
    arity = {
        "assume": 0, "refl": 0, "andi": 2, "left": 1, "right": 1,
        "orl": 1, "orr": 1, "ore": 3, "impi": 1, "impe": 2,
        "noti": 1, "note": 2, "absurd": 1, "alli": 1, "alle": 1,
        "exi": 1, "exe": 2, "eqe": 2,
    }
    assert len(parents) == arity[op]
    if op in {"andi", "left", "right", "ore", "impe", "note"}:
        assert not arg

    def remove(i, a):
        groups[i] = [f for f in groups[i] if f != a]

    def fresh(x):
        assert x[0].startswith("v:")
        assert not any(occurs(x, a) for g in groups for a in g)

    if op == "assume":
        a = formula(arg)
        return (a,), a
    if op == "refl":
        a = term(arg)
        return (), ("=", a, a)
    a = conclusions[0]
    if op == "andi":
        body = ("&", a, conclusions[1])
    elif op in ("left", "right"):
        assert a[0] == "&"
        body = a[1 if op == "left" else 2]
    elif op == "orl":
        body = ("|", a, formula(arg))
    elif op == "orr":
        body = ("|", formula(arg), a)
    elif op == "ore":
        assert a[0] == "|" and conclusions[1] == conclusions[2]
        remove(1, a[1])
        remove(2, a[2])
        body = conclusions[1]
    elif op in ("impi", "noti"):
        x = formula(arg)
        remove(0, x)
        assert op == "impi" or a == ("false",)
        body = ("->", x, a) if op == "impi" else ("!", x)
    elif op == "impe":
        assert a[:2] == ("->", conclusions[1])
        body = a[2]
    elif op == "note":
        assert a == ("!", conclusions[1])
        body = ("false",)
    elif op == "absurd":
        assert a == ("false",)
        body = formula(arg)
    elif op == "alli":
        x = term(arg)
        fresh(x)
        body = ("forall", replace(a, x, None))
    elif op == "alle":
        assert a[0] == "forall"
        body = replace(a[1], None, term(arg))
    elif op == "exi":
        witness, goal = arg.split(";")
        body = formula(goal)
        assert body[0] == "exists" and replace(body[1], None, term(witness)) == a
    elif op == "exe":
        x = term(arg)
        body = conclusions[1]
        assert a[0] == "exists" and not occurs(x, a) and not occurs(x, body)
        remove(1, replace(a[1], None, x))
        fresh(x)
    else:
        assert op == "eqe" and a[0] == "="
        if arg:
            hole, pattern = arg.split(";")
            x = term(hole)
            assert x[0].startswith("v:")
            f = formula(pattern)
            assert replace(f, x, a[1]) == conclusions[1]
            body = replace(f, x, a[2])
        else:
            body = replace(conclusions[1], a[1], a[2])
    return tuple(dict.fromkeys(f for g in groups for f in g)), body


def verify(record):
    assert __debug__
    start, *rows, end = record.splitlines()
    assert start == "replay" and rows and end == f"finish {len(rows)}"
    facts = []
    for row in rows:
        instruction, claim = row.split("\t")
        head, arg = instruction.split(":")
        label, op, *ids = head.split()
        assert label == str(len(facts))
        assert all(i.isdecimal() and int(i) < len(facts) for i in ids)
        fact = derive(op, [facts[int(i)] for i in ids], arg.strip())
        assert sequent(claim) == fact, row
        facts.append(fact)
    return f"verified {len(rows)} {claim}\n"
