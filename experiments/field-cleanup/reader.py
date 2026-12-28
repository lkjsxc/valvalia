"""Advice for selected functions of an already checked, printed valvalia IR unit.

No dependency on the source transformer. Labels select unique declarations.
Within a unit, comparisons and projection walks use numeric identities.
"""
from dataclasses import dataclass, field
import shlex


class Stop(Exception):
    pass


def require(ok, reason):
    if not ok:
        raise Stop("refused " + reason)


def supported(ok, reason):
    if not ok:
        raise Stop("unknown " + reason)


def unique(items, label):
    items = list(items)
    supported(len(items) == 1, f"no unique {label}")
    return items[0]


@dataclass
class Function:
    number: int
    name: str
    arity: int
    result: int
    types: list = field(default_factory=list)
    code: list = field(default_factory=list)
    sites: list = field(default_factory=list)
    other: list = field(default_factory=list)

    def site(self, i):
        return f"f{self.number}{self.sites[i]}"

    def check(self, args, result):
        supported(not self.other, f"extra clauses in f{self.number}")
        require(self.arity == len(args) and self.types[:self.arity] == args and
                self.result == result, f"signature of f{self.number}")


class Unit:
    def __init__(self, text):
        lines = text.splitlines()
        supported(lines[0] == "valvalia-ir 1", "IR version")
        self.types, self.functions, self.drops, self.variants = [], [], {}, {}
        fn = None
        for line in lines[1:]:
            if not line:
                continue
            tag, *args = shlex.split(line)
            if tag == "fn":
                fn = Function(len(self.functions), args[0], int(args[1]), int(args[2]))
                self.functions.append(fn)
            elif tag == "endfn":
                fn = None
            elif fn is not None:
                if tag == "local":
                    fn.types.append(int(args[1]))
                elif tag.startswith("@"):
                    fn.sites.append(tag)
                    fn.code.append(tuple(args))
                elif tag != "return-leaf":
                    fn.other.append(tag)
            elif tag == "type":
                self.types.append(args)
            elif tag == "variant":
                self.variants.setdefault(len(self.types) - 1, []).append(args)
            elif tag == "destructor":
                self.drops[int(args[0])] = int(args[1])
            else:
                supported(tag in ("source", "endtype", "seal-members", "slot",
                                  "witness"), "top-level " + tag)

    def type_id(self, name):
        return unique((i for i, t in enumerate(self.types) if t[0] == name), name)

    def function(self, name):
        return unique((f for f in self.functions if f.name == name), name)

    def fields(self, tid):
        row = self.types[tid]
        supported(row[1:3] == ["struct", "move"], f"owner t{tid}")
        return [(key, int(ty)) for key, ty in zip(row[3::2], row[4::2], strict=True)]

    def destructor(self, tid):
        require(tid in self.drops, f"missing destructor on t{tid}")
        fn = self.functions[self.drops[tid]]
        supported(self.types[fn.types[0]][1:] == ["ref", "mut", str(tid)],
                  f"receiver of f{fn.number}")
        fn.check([fn.types[0]], self.type_id("()"))
        return fn

    def footprint(self, tid, allowed):
        """Only direct projections from self. Check every use of local zero."""
        fn = self.destructor(tid)
        fields = self.fields(tid)
        seen = []
        for i, row in enumerate(fn.code):
            op, *args = row
            where = fn.site(i)
            if op in ("read", "borrow"):
                supported(args[2:5] == ["0", "deref", "field"],
                          f"indirect or whole receiver at {where}")
                key = fields[int(args[5])][0]
                require(key in allowed, f"cleanup uses {key} at {where}")
                seen.append(f"{key}={where}")
            elif op == "drop":
                supported(len(args) == 1, f"projected drop at {where}")
            elif op in ("int", "unit"):
                supported(args[0] != "0", f"receiver write at {where}")
            elif op in ("call", "variant", "intrinsic", "binary"):
                # args[1] is the target, tag or operator, not a local.
                supported(args[0] != "0" and "0" not in args[2:], f"whole self at {where}")
            else:
                supported(op == "return" and args[0] != "0", f"{op} at {where}")
        return fn, seen

    def factory(self, name, tid, fields, expected):
        """Interpret construction only. Leaves are argument positions."""
        fn = self.function(name)
        fn.check([ty for _, ty in fields], tid)
        values = {str(i): i for i in range(fn.arity)}
        for i, (op, *args) in enumerate(fn.code):
            where = fn.site(i)
            if op == "read" and len(args) == 3:
                values[args[0]] = values[args[2]]
            elif op == "borrow" and args[1] == "mut" and args[3:] == ["deref"]:
                values[args[0]] = values[args[2]]
            elif op == "struct":
                values[args[0]] = tuple(values[x] for x in args[1:])
            elif op == "drop" and len(args) == 1 and int(args[0]) < fn.arity:
                continue
            elif op == "return" and i == len(fn.code) - 1:
                actual = values[args[0]]
                require(actual == expected, f"constructor {where} gives {actual}, expected {expected}")
                return where
            else:
                raise Stop(f"unknown constructor instruction at {where}")
        raise Stop("unknown constructor exit")

    def client(self, name, tid, take):
        """Recognize an if-take early return, then the untouched fallthrough."""
        fn = self.function(name)
        supported(self.types[fn.result][1:] == ["enum", "move"], "client result")
        fn.check([tid, self.type_id("bool")], fn.result)
        rows = fn.code
        supported(len(rows) in (16, 17), f"control flow in f{fn.number}")
        test, branch, move = rows[:3]
        supported(test[0] == "read" and test[2:] == ("copy", "1") and
                  branch == ("if", test[1]), f"branch at {fn.site(1)}")
        supported(move[0] == "read" and len(move) == 6 and
                  move[2:5] == ("move", "0", "field"), f"projection at {fn.site(2)}")
        key, moved_type = self.fields(tid)[int(move[5])]
        require(key == take, f"takes {key} instead of {take} at {fn.site(2)}")
        result = move[1]
        start = 3
        if rows[start][0] == "variant":
            supported(self.variants[fn.result] == [["None"], ["Some", "0", str(moved_type)]]
                      and rows[start][2:] == ("1", result), "early tag")
            result = rows[start][1]
            start += 1
        else:
            supported(moved_type == fn.result and self.variants[fn.result][0] == ["None"],
                      "direct optional move")
        drops = [("drop", "1"), ("drop", "0")]
        supported(rows[start:start+3] == drops + [("return", result)], "early cleanup")
        rest = rows[start+3:]
        supported([r[0] for r in rest] == [
            "unit", "else", "unit", "assign", "end", "drop", "variant", "drop", "drop", "return"
        ], "fallthrough")
        supported(rest[3][1] == rest[2][1] and rest[5] == ("drop", rest[3][2]) and
                  rest[6][2:] == ("0",) and rest[7:9] == drops and
                  rest[9] == ("return", rest[6][1]), "fallthrough cleanup")
        return f"{fn.site(2)} field {move[5]}={key} drops {fn.site(start+1)},{fn.site(-2)}"

    def compare(self, flat, candidate, prefix, take, original, factory, client):
        tid, outer = self.type_id(flat), self.type_id(candidate)
        fields = self.fields(tid)
        shape = self.fields(outer)
        require(outer not in self.drops, f"outer t{outer} has custom cleanup")
        supported(shape and shape[0][0] == "cleanup", "no leading receiver")
        inner = shape[0][1]
        leading = self.fields(inner)
        actual = leading + shape[1:]
        require(actual == fields, "declaration order/types " + str(actual) + " != " + str(fields))
        require(tuple(k for k, _ in leading) == prefix, "different cleanup receiver")
        require(take in [k for k, _ in shape[1:]], f"{take} unavailable")
        before, _ = self.footprint(tid, prefix)
        after, accesses = self.footprint(inner, prefix)
        require(before.types[1:] == after.types[1:] and before.code == after.code,
                f"cleanup f{after.number} differs from f{before.number}")
        order = tuple(range(len(fields)))
        n = len(leading)
        first = self.factory(original, tid, fields, order)
        second = self.factory(factory, outer, fields, (order[:n], *order[n:]))
        move = self.client(client, outer, take)
        return (f"accepted t{tid}/f{before.number} => t{outer}[t{inner}/f{after.number}] "
                f"{','.join(accesses)} constructors {first},{second} {move}")
