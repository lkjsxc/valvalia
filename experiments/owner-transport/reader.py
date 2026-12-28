"""Advisory backward slice of admitted, printer-format valvalia IR.

Each result path demands one input path. Walk its definitions backwards.
The generator and its forward move simulation are deliberately absent.
"""
from dataclasses import dataclass
import re


class Unsupported(Exception):
    pass


def need(ok, reason):
    if not ok:
        raise Unsupported(reason)


def index(word):
    need(word.isascii() and word.isdecimal(), f"expected an index, found {word}")
    return int(word)


@dataclass(frozen=True)
class Claim:
    operation: str
    via: str
    candidate: str


@dataclass(frozen=True)
class Answer:
    verdict: str
    detail: str
    mapping: tuple = ()  # Publish paths only after both review and equation succeed.


@dataclass
class Transfer:
    source: int
    result: int
    origins: dict


def path(p):
    return "".join(f".{field}" for field in p)


def mismatch(via, approved, mapping):
    """Require the exact output list and a permutation of the actual input leaves."""
    lines = approved.splitlines()
    if not lines or lines[0] != via:
        return f"missing approved map for {via}"
    if len(lines) != len(mapping) + 1:
        return f"{via} needs {len(mapping)} approved paths"
    remaining = {"input" + path(p) for _, p in mapping}
    first = None
    for (q, p), row in zip(mapping, lines[1:], strict=True):
        out, _, owner = row.partition(" <- ")
        if out != "out" + path(q) or owner not in remaining:
            return f"{via} invalid approved path at out{path(q)}"
        remaining.remove(owner)
        if first is None and owner != "input" + path(p):
            first = f"{via} {out} approved {owner} got input{path(p)}"
    return first


class Unit:
    """All numeric indices, including direct call targets, are local to this unit."""

    def __init__(self, data):
        lines = iter(data.decode("utf-8").split("\n"))
        need(next(lines) == "valvalia-ir 1", "IR version")
        self.names = {}
        self.functions = []
        self.shapes = {}
        self.children = {}
        self.traces = {}
        types = []
        for line in lines:
            if line.startswith("type "):
                number = len(types)
                types.append(line)
                if line == 'type "Buffer" struct consume "id" 2':
                    need(types[2] == 'type "i32" int 32 signed', "buffer definition")
                    self.shapes[number] = ((),)
                elif " struct move " in line:
                    fields = line.split(" struct move ", 1)[1].split()
                    ids = tuple(map(index, fields[1::2]))
                    if (ids and fields[::2] == [f'"{i}"' for i in range(len(ids))]
                            and all(i in self.shapes for i in ids)):
                        self.children[number] = ids
                        self.shapes[number] = tuple((i,) + suffix for i, child in enumerate(ids)
                                                     for suffix in self.shapes[child])
                # Scalars, loans and other types have no owner shape.
            elif line.startswith("fn "):
                header = re.fullmatch(r'fn "([^"]+)" (\d+) (\d+)', line)
                need(header, "non-canonical function header")
                name, arity, result = header.groups()
                need(name not in self.names, "ambiguous function label")
                self.names[name] = len(self.functions)
                body = []
                for row in lines:
                    if row == "endfn":
                        break
                    body.append(row.split())
                else:
                    raise Unsupported("unterminated function")
                self.functions.append((index(arity), index(result), body))
            elif line and not line.startswith(("source ", "seal-members ")):
                raise Unsupported(f"unit metadata: {line}")

    def trace(self, number, callers=()):
        need(number not in callers, f"recursive call to fn #{number}")
        if number in self.traces:
            return self.traces[number]
        arity, result, body = self.functions[number]
        need(arity == 1 and result in self.shapes, f"fn #{number} needs a unary owner result")
        locals_ = []
        steps = []
        for row in body:
            match row:
                case ["authority", _] if not locals_:
                    continue
                case ["local", _, ty, "let"] if not steps:
                    locals_.append(index(ty))
                case [site, "borrow", *_]:
                    raise Unsupported(f"unresolved loan in fn #{number} at {site}")
                case [site, *op] if re.fullmatch(r"@(?:\d+/)?\d+:\d+", site):
                    steps.append((site, op))
                case _:
                    raise Unsupported(f"unsupported row in fn #{number}: {row}")
        need(locals_ and all(t in self.shapes for t in locals_), f"non-owner in fn #{number}")
        site, last = steps.pop()
        need(len(last) == 2 and last[0] == "return", f"no final return at {site}")
        root = index(last[1])
        need(locals_[root] == result, "wrong result type")
        # need_at[local, path] names the output leaf waiting on that definition.
        need_at = {(root, p): p for p in self.shapes[result]}
        defined = set()

        def route(dst, src, pairs):
            for out_path, in_path in pairs:
                key = src, in_path
                leaf = need_at.pop((dst, out_path))
                need(key not in need_at, f"duplicated origin at {site}")
                need_at[key] = leaf

        for site, op in reversed(steps):
            match op:
                case ["drop", local]:
                    slot = index(local)
                    need(all((slot, p) not in need_at for p in self.shapes[locals_[slot]]),
                         f"use after drop at {site}")
                    continue
                case ["assign", source, dest]:
                    op = ["read", dest, "move", source]
                case ["read" | "struct" | "call", dest, *_]:
                    pass
                case _:
                    raise Unsupported(f"unsupported operation at {site}: {op}")
            dst = index(dest)
            need(dst and dst not in defined, f"multiple definitions at {site}")
            defined.add(dst)
            ty = locals_[dst]
            match op:
                case ["read", _, "move", source, *fields]:
                    src = index(source)
                    prefix = tuple(map(index, fields[1::2]))
                    need(fields[::2] == ["field"] * len(prefix), f"projection at {site}")
                    selected = locals_[src]
                    for field in prefix:
                        selected = self.children[selected][field]
                    need(ty == selected, f"move type at {site}")
                    route(dst, src, ((p, prefix + p) for p in self.shapes[ty]))
                case ["struct", _, *args]:
                    children = self.children[ty]
                    for i, (arg, child) in enumerate(zip(args, children, strict=True)):
                        src = index(arg)
                        need(locals_[src] == child, f"field type at {site}")
                        route(dst, src, (((i,) + p, p) for p in self.shapes[child]))
                case ["call", _, target, arg]:
                    src = index(arg)
                    callee = self.trace(index(target), callers + (number,))
                    need((callee.source, callee.result) == (locals_[src], ty),
                         f"call type at {site}")
                    route(dst, src, callee.origins.items())
                case _:
                    raise Unsupported(f"unsupported move at {site}: {op}")
        source = locals_[0]
        need(set(need_at) == {(0, p) for p in self.shapes[source]}, "incomplete input coverage")
        origins = {out: p for (_, p), out in need_at.items()}
        need(set(origins) == set(self.shapes[result]), "incomplete output coverage")
        answer = Transfer(source, result, origins)
        self.traces[number] = answer
        return answer

    def compare(self, claim, approved):
        a = self.trace(self.names[claim.operation])
        c = self.trace(self.names[claim.via])
        b = self.trace(self.names[claim.candidate])
        need(a.source == a.result == c.source and b.source == b.result == c.result,
             "the numeric types do not form a square")
        inverse = {p: q for q, p in c.origins.items()}
        need(all(c.origins[inverse[p]] == p for p in self.shapes[c.source])
             and all(inverse[c.origins[q]] == q for q in self.shapes[c.result]),
             "conversion has no two-sided inverse")
        mapping = ()
        if approved is not None:
            mapping = tuple((q, c.origins[q]) for q in self.shapes[c.result])
            error = mismatch(claim.via, approved, mapping)
            if error:
                return Answer("refused", error)
        errors = []
        for q in self.shapes[b.result]:
            expected = a.origins[c.origins[q]]
            got = c.origins[b.origins[q]]
            if expected != got:
                errors.append(f"out{path(q)} expected input{path(inverse[expected])} "
                              f"got input{path(b.origins[q])}")
        if errors:
            return Answer("refused", ", ".join(errors))
        return Answer("accepted", f"{len(b.origins)} owners", mapping)


class Reader:
    """One current admission. Reuse a trace only for byte-identical complete IR."""

    def __init__(self):
        self.data = self.unit = None

    def equation(self, admitted, claim):
        """Diagnostic control only. This never publishes an approved mapping."""
        return self.evaluate(admitted, lambda unit: unit.compare(claim, None))

    def audit(self, admitted, claim, approved):
        if not approved:
            return Answer("refused", f"missing approved map for {claim.via}")
        return self.evaluate(admitted, lambda unit: unit.compare(claim, approved))

    def evaluate(self, admitted, query):
        """Cache the admission and its traces. Always run the current query."""
        try:
            if self.data != admitted:
                # Construct before replacing both fields, even on decode failure.
                self.unit, self.data = Unit(admitted), bytes(admitted)
            return query(self.unit)
        except Unsupported as exc:
            return Answer("unknown", str(exc))
        except (MemoryError, RecursionError) as exc:
            return Answer("unknown", f"reader resource limit: {type(exc).__name__}")
        except (IndexError, KeyError, ValueError) as exc:
            return Answer("unknown", f"outside the supported IR: {exc}")
