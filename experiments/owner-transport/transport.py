"""Derive a product rearrangement and audit its actual, separately checked valvalia IR."""

import itertools
import re
import shlex
import sys
from pathlib import Path


class Unknown(ValueError):
    """This operation is outside the little algebra of owner moves."""


def require(ok, reason):
    if not ok:
        raise Unknown(reason)


def parse(path):
    """Read only the printer output used in this experiment, after valvalia check."""
    lines = iter(Path(path).read_text().splitlines())
    require(next(lines) == "valvalia-ir 1", "wrong IR version")
    shapes, bodies = [], {}
    for line in lines:
        match shlex.split(line):
            case ["source", _] | ["seal-members", *_]:
                pass
            case ["type", "Buffer", "struct", "consume", "id", "2"]:
                shapes.append(((),))  # Never inspect the id.
            case ["type", _, "struct", "move", *fields]:
                children = [shapes[int(f)] for f in fields[1::2]]
                require(children and all(children) and
                        fields[::2] == list(map(str, range(len(children)))), "non-product")
                shapes.append(tuple((i, *p) for i, child in enumerate(children) for p in child))
            case ["type", _, "int" | "f32" | "f64" | "bool" | "unit" | "char", *_]:
                shapes.append(None)
            case ["fn", name, count, result]:
                require(name not in bodies, "duplicate function")
                body = []
                for line in lines:
                    if line == "endfn":
                        break
                    body.append(shlex.split(line))
                else:
                    raise Unknown("missing endfn")
                bodies[name] = int(count), int(result), body
            case _:
                raise Unknown(line)  # Includes custom destructors.
    return shapes, bodies


def flow(ir, name):
    """A local maps each still present leaf path to an original argument position."""
    shapes, bodies = ir
    count, result, body = bodies[name]
    require(count == 1 and shapes[result], "not a unary owner function")
    types, live = [], {}

    def put(dst, values):
        shape = shapes[types[dst]]
        require(dst not in live and shape and set(values) == set(shape), "bad destination")
        live[dst] = values

    def take(src, prefix=()):
        if not prefix:
            return live.pop(src)
        matches = [p for p in live[src] if p[:len(prefix)] == prefix]
        return {p[len(prefix):]: live[src].pop(p) for p in matches}

    for index, instruction in enumerate(body):
        match instruction:
            case ["authority", _] if index == 0:
                continue
            case ["local", _, ty, "let"]:
                types.append(int(ty))
                if len(types) == 1:
                    inputs = shapes[types[0]]
                    require(inputs, "non-product argument")
                    put(0, dict(zip(inputs, range(len(inputs)))))
                continue
            case [loc, *op] if re.fullmatch(r"@(\d+/)?\d+:\d+", loc):
                pass
            case _:
                raise Unknown(instruction)
        match op:
            case ["read", dst, "move", src, *path]:
                require(path[::2] == ["field"] * (len(path) // 2), "non-field projection")
                put(int(dst), take(int(src), tuple(map(int, path[1::2]))))
            case ["assign", src, dst]:
                put(int(dst), take(int(src)))
            case ["struct", dst, *fields]:
                put(int(dst), {(i, *p): v for i, field in enumerate(fields)
                               for p, v in take(int(field)).items()})
            case ["drop", src]:
                require(not take(int(src)), "live owner at drop")
            case ["return", src]:
                require(index + 1 == len(body) and types[int(src)] == result, "early return")
                output = take(int(src))
                order = tuple(output[p] for p in shapes[result])
                require(not live and sorted(order) == list(range(len(inputs))), "lost owner")
                return inputs, shapes[result], order
            case _:
                raise Unknown(op[0])
    raise Unknown("missing return")


def pattern(paths, indices):
    tree = {}
    for path, index in zip(paths, indices, strict=True):
        node = tree
        for step in path[:-1]:
            node = node.setdefault(step, {})
        node[path[-1]] = f"v{index}"

    def show(node):
        if isinstance(node, str):
            return node
        return "(" + ", ".join(map(show, node.values())) + ")"

    return show(tree)


def derive(ir, operation, via):
    rows, end, action = flow(ir, operation)
    start, banks, layout = flow(ir, via)
    require(start == rows == end, "incompatible operation and conversion")
    inverse = {owner: slot for slot, owner in enumerate(layout)}
    undo = [inverse[i] for i in range(len(layout))]
    return rows, banks, undo, [undo[action[i]] for i in layout]


def emit(ir):
    for name in ("columns", "mirrored"):
        rows, banks, undo, moved = derive(ir, "advance", name)
        for fn, ty, shape, order in [
            ("undo", "Rows", rows, undo), ("advance", "Banks", banks, moved)
        ]:
            print(f"\n#[authority()]\nfn {fn}_{name}(b: Banks) -> {ty} {{")
            print(f"    let {pattern(banks, range(len(banks)))} = b;")
            print(f"    {pattern(shape, order)}\n}}")


def after(order, before):
    return tuple(before[i] for i in order)


def audit(ir):
    rows, end, advance = flow(ir, "advance")
    grid = tuple(itertools.product(range(3), range(2)))
    require(rows == end == grid and advance == (2, 3, 4, 5, 0, 1), "changed reference")
    identity = tuple(range(len(advance)))
    conventions = {"columns": (1, 3, 5, 0, 2, 4), "mirrored": (5, 3, 1, 0, 2, 4)}
    for name, reference in conventions.items():
        start, banks, layout = flow(ir, name)
        require(banks == tuple(itertools.product(range(2), range(3))), "changed banks")
        require(start == rows and layout == reference, "changed convention")
        src, dst, undo = flow(ir, "undo_" + name)
        require((src, dst) == (banks, rows), "wrong inverse type")
        require(after(undo, layout) == after(layout, undo) == identity, "bad inverse")
        expected = after(layout, advance)
        for candidate in conventions:
            src, dst, op = flow(ir, "advance_" + candidate)
            require(src == dst == banks, "wrong operation type")
            observed = after(op, layout)
            require(after(op, after(op, op)) == identity, "wrong period")
            require((observed == expected) == (candidate == name),
                    f"{name} with advance_{candidate} expected {expected}, got {observed}")
            print(name, candidate, "match" if observed == expected else "mismatch",
                  "expected", expected, "observed", observed)

        # Enumerate mathematical orders, not programs. Count weaker-law false positives.
        total = cube = no_fixed = exact = 0
        for op in itertools.permutations(identity):
            total += 1
            if after(op, after(op, op)) == identity:
                cube += 1
                no_fixed += all(i != v for i, v in enumerate(op))
            exact += after(op, layout) == expected
        require((total, cube, no_fixed, exact) == (720, 81, 40, 1), "unexpected search result")
        print(name, total, "permutations,", cube, "cube to identity,", no_fixed,
              "of those move every leaf,", exact, "satisfies the layout equation")
    try:
        flow(ir, "through_call")
    except Unknown as refusal:
        require(str(refusal) == "call", "unexpected reason")
        print("through_call unknown (call)")
    else:
        raise Unknown("silently accepted a call")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("emit", "audit"):
        sys.exit("usage: transport.py (emit|audit) CHECKED.vvair")
    try:
        (emit if sys.argv[1] == "emit" else audit)(parse(sys.argv[2]))
    except (ValueError, IndexError, KeyError, StopIteration) as error:
        sys.exit(f"no evidence: {error}")
