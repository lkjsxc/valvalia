"""Exercise all products of two independent three-cycles as actual valvalia functions."""

from itertools import permutations
import sys


def alternatives():
    # The cycle containing position 0 fixes two of the other five positions
    # in order. The remaining three positions have two cyclic orientations.
    for first, second in permutations(range(1, 6), 2):
        a, b, c = sorted(set(range(1, 6)) - {first, second})
        for x, y in ((b, c), (c, b)):
            links = {0: first, first: second, second: 0, a: x, x: y, y: a}
            order = tuple(links[i] for i in range(6))
            yield "perm_" + "".join(map(str, order)), order


def emit():
    print("""
fn repeated() -> Rows {
    ((Buffer::new(1), Buffer::new(2)),
     (Buffer::new(1), Buffer::new(2)),
     (Buffer::new(1), Buffer::new(2)))
}
""")
    rows = []
    for name, order in alternatives():
        terms = [f"t.{i // 3}.{i % 3}" for i in order]
        left, right = ", ".join(terms[:3]), ", ".join(terms[3:])
        print(f"""#[authority()]
fn {name}(t: Banks) -> Banks {{
    (({left}), ({right}))
}}
fn test_{name}() -> i64 {{
    let mut answer: i64 = 0;""")
        for layout, weight in (("columns", 1), ("mirrored", 100)):
            for make, scale in (("pages", 1), ("repeated", 10000)):
                trial = f"code({name}({layout}({make}())))"
                reference = f"code({layout}(advance({make}())))"
                print(f"    if {trial} == {reference} {{ answer += {weight * scale}; }}")
        print("    answer\n}")
        rows.append(f"    count += test_{name}();")
    print("fn main() -> i64 {\n    let mut count: i64 = 0;")
    print("\n".join(rows))
    print("    count\n}")


def audit(path):
    from transport import audit as check_layouts, flow, parse, require

    ir = parse(path)
    check_layouts(ir)
    expected = dict(alternatives())
    require(len(expected) == 40, "wrong number of distinct functions")
    require(set(expected) == {n for n in ir[1] if n.startswith("perm_")}, "missing function")
    for name, order in expected.items():
        require(flow(ir, name)[2] == order, "wrong owner moves in " + name)
    for layout in ("columns", "mirrored"):
        chosen = flow(ir, "advance_" + layout)
        winners = [name for name in expected if flow(ir, name) == chosen]
        require(len(winners) == 1, "no unique match for " + layout)
        print(layout, "matches", winners[0], "out of", len(expected))


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["emit"]:
            emit()
        case ["audit", path]:
            try:
                audit(path)
            except (ValueError, IndexError, KeyError, StopIteration) as error:
                sys.exit(f"no evidence: {error}")
        case _:
            sys.exit("usage: variants.py emit | variants.py audit CHECKED.vvair")
