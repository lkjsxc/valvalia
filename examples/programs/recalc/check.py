"""Exact, independent tree and graph oracle for Recalc. Run at the repository root."""
import argparse
import csv
from hashlib import sha256
import io
import os
from pathlib import Path
import random
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
TARGET = Path("target/recalc")
COMPILER = Path(os.environ["VALVALIA_COMPILER"]).resolve()
SEED = 422030
MIN = -(2**63)
MAX = 2**63 - 1
BLANK = ("B", "")


def invoke(*args, data="", reject=False):
    command = [str(COMPILER), *map(str, args)]
    result = subprocess.run(command, input=data.encode(), capture_output=True, timeout=50)
    if reject:
        assert result.returncode and b"E_BRAND " in result.stderr, result.stderr
        print(result.stderr.decode().splitlines()[0])
        return
    if result.returncode:
        raise RuntimeError((command, result.returncode, result.stderr.decode()))
    return result.stdout.decode()


def emit(root, key):
    # Reuse only this compiler's checked IR for these exact sources.
    digest = sha256(COMPILER.read_bytes())
    for path in sorted(root.glob("*.vva")):
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    ir = TARGET / f"{key}-{digest.hexdigest()}.vvair"
    if not ir.exists():
        invoke("ir", root / "main.vva", "-o", ir)
    return ir


def execute(ir, engine, data):
    return invoke("run", ir, "--engine", engine, "--grant", "input",
                  "--grant", "out", data=data)


def scratch(key):
    root = TARGET / key
    root.mkdir(exist_ok=True)
    for path in HERE.glob("*.vva"):
        shutil.copyfile(path, root / path.name)
    return root


def brand(engine):
    root = scratch("brand")
    main = root / "main.vva"
    preamble = main.read_text().split("pub fn main(")[0]
    probe = """
pub fn main(mut out: Stdout) {
    let mut one = book::new();
    let mut two = book::new();
    let own = one.store.insert(expression::literal(expression::Value::Number(7)));
    let other = two.store.insert(expression::literal(expression::Value::Number(8)));
    let node = expression::lookup(&one.store, own);
    out.write(format!("code={}\\n", node.code.len()).as_bytes());
}
"""
    main.write_text(preamble + probe)
    assert invoke("run", emit(root, "twin"), "--engine", engine,
                  "--grant", "out") == "code=1\n"
    main.write_text(preamble + probe.replace("one.store, own", "one.store, other"))
    invoke("check", main, reject=True)


def line(*fields):
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerow(fields)
    return out.getvalue()


def address(x, y):
    return chr(65 + x) + str(y + 1)


def pos(key):
    return int(key[1:]) - 1, ord(key[0]) - 65


def members(a, b):
    y0, x0 = pos(a)
    y1, x1 = pos(b)
    return [address(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)]


def ref(key):
    return ("ref", key)


def render(tree):
    if isinstance(tree, int):
        return str(tree)
    op, *args = tree
    if op == "ref":
        return args[0]
    if op in ("SUM", "MIN", "MAX"):
        return f"{op}({args[0]}:{args[1]})"
    if op in ("-", "CLAMP") and len(args) == 1:
        return f"{op}({render(args[0])})"
    return f"({render(args[0])} {op} {render(args[1])})"


def raw(tree):
    if isinstance(tree, tuple):
        return "=" + render(tree)
    return str(tree)


def refs(tree):
    if not isinstance(tree, tuple):
        return set()
    op, *args = tree
    if op == "ref":
        return {args[0]}
    if op in ("SUM", "MIN", "MAX"):
        return set(members(*args))
    return set().union(*(refs(arg) for arg in args))


def reach(graph, roots):
    pending = list(roots)
    seen = set()
    while pending:
        cell = pending.pop()
        if cell not in seen:
            seen.add(cell)
            pending.extend(graph.get(cell, ()))
    return seen


def number(n):
    return ("N", n) if MIN <= n <= MAX else ("E", "#OVERFLOW")


def evaluate(tree, read):
    if isinstance(tree, int):
        return number(tree)
    if isinstance(tree, str):
        return ("T", tree.removeprefix("'")) if tree else BLANK
    op, *args = tree
    if op == "ref":
        tag, n = read(args[0])
        return {"B": ("N", 0), "T": ("E", "#TYPE"),
                "N": ("N", n), "E": ("E", "#DEP")}[tag]
    if op in ("SUM", "MIN", "MAX"):
        acc = None
        for key in members(*args):
            tag, n = evaluate(ref(key), read)
            if tag != "N":
                return tag, n
            if acc is None:
                acc = n
            else:
                acc = {"SUM": acc + n, "MIN": min(acc, n), "MAX": max(acc, n)}[op]
            if not MIN <= acc <= MAX:
                return number(acc)
        return number(acc)
    values = []
    for arg in args:
        tag, n = evaluate(arg, read)
        if tag != "N":
            return tag, n
        values.append(n)
    a = values[0]
    if len(values) == 1:
        return number(-a if op == "-" else min(100, max(0, a)))
    b = values[1]
    if op == "/":
        if b == 0:
            return "E", "#DIV0"
        return number((abs(a) // abs(b)) * (-1 if (a < 0) != (b < 0) else 1))
    return number({"+": a+b, "-": a-b, "*": a*b}[op])


def fresh(book):
    graph = {key: refs(tree) for key, tree in book.items()}
    cycles = {key for key in graph if key in reach(graph, graph[key])}
    cache = {key: ("E", "#CYCLE") for key in cycles}

    def read(key):
        if key not in cache:
            cache[key] = evaluate(book.get(key, ""), read)
        return cache[key]

    for key in book:
        read(key)
    return graph, cache


def snapshot(book, width, height):
    _, values = fresh(book)
    end = address(width - 1, height - 1)
    command = f"DUMP,A1:{end}\nCSV,A1:{end}\n"
    dump = ""
    table = ""
    for y in range(height):
        row = []
        for x in range(width):
            key = address(x, y)
            tag, value = values.get(key, BLANK)
            dump += line(key, tag, value)
            row.append(value)
        table += line(*row)
    return command, dump + table


def sheet(book, width, height):
    data = line("IMPORT", height)
    for y in range(height):
        data += line(*(raw(book.get(address(x, y), "")) for x in range(width)))
    commands, expected = snapshot(book, width, height)
    return data + commands, "OK,0\n" + expected


def tree(rng, keys, depth):
    if depth == 0 or rng.random() < 0.3:
        if keys and rng.choice([True, False]):
            return ref(rng.choice(keys))
        return rng.choice([-25, -1, 0, 3, 9, 45, MAX, MIN])
    op = rng.choice(["+", "-", "*", "/", "CLAMP", "neg"])
    left = tree(rng, keys, depth - 1)
    if op in ("CLAMP", "neg"):
        return ("-" if op == "neg" else op, left)
    return op, left, tree(rng, keys, depth - 1)


def first():
    inventory = {"A1": "Item", "B1": "Qty", "C1": "Price", "D1": "Cost",
                 "A2": "bolt, galvanized", "B2": 2, "C2": 7, "D2": ("*", ref("B2"), ref("C2")),
                 "A3": 'nut "M6"', "B3": 3, "C3": 4, "D3": ("*", ref("B3"), ref("C3")),
                 "A4": "Total", "D4": ("SUM", "D2", "D3")}
    demo = sheet(inventory, 4, 4)
    assert demo[0] == (HERE / "demo.txt").read_text()
    assert "".join(demo[0].splitlines(True)[1:5]) == (HERE / "fixtures/inventory.csv").read_text()
    yield demo
    yield sheet({"A1": ref("D2"), "B1": MIN, "C1": MAX, "D1": ("+", MAX, 1),
                 "A2": ("/", MIN, -1), "B2": ("-", ref("B1")), "C2": ("/", -7, 3),
                 "D2": ("*", ref("C2"), 3), "A3": ("/", 1, 0), "B3": "猫",
                 "C3": ("+", ref("B3"), 1), "D3": ("-", ref("D4"), 5),
                 "A4": ("MIN", "C2", "D2"), "B4": ("MAX", "C2", "D2"),
                 "C4": ("SUM", "B1", "C1"), "A5": MAX+1, "B5": MIN-1,
                 "C5": "'001", "D5": "'=literal"}, 4, 5)
    yield ("IMPORT,1\n=1+2*3-8/4/2,= - -2,=CLAMP(501)\nCSV,A1:C1\n",
           "OK,0\n6,2,100\n")
    for bad, why in [("=1+", "PARSE,A1,3"), ("=FOO()", "PARSE,A1,1"),
                     ("=A0", "PARSE,A1,1"), ("=1@", "TOKEN,A1,2"),
                     ("=SUM(B1:A1)", "PARSE,A1,8"), ('"ab', "CSV,1,3"),
                     ('"a"x', "CSV,1,3"), (","*26, "WIDTH"),
                     ("="+"("*25+"1"+")"*25, "PARSE,A1,26")]:
        yield f"IMPORT,1\n{bad}\n", f"ERR,{why}\n"
    rng = random.Random(SEED)
    generated = {}
    for y in range(5):
        for x in range(6):
            generated[address(x, y)] = tree(rng, sorted(generated), 3)
    yield sheet(generated, 6, 5)


EDITS = 24


def reverse_edges(graph):
    reverse = {}
    for user, inputs in graph.items():
        for key in inputs:
            reverse.setdefault(key, set()).add(user)
    return reverse


def audit(book, width, height, roots):
    commands, expected = snapshot(book, width, height)
    graph, _ = fresh(book)
    reverse = reverse_edges(graph)
    visited = reach(reverse, roots)
    commands += "VISITS\nCYCLES\n"
    expected += line("VISITS", *sorted(visited, key=pos))
    groups = set()
    for cell in graph:
        inputs = reach(graph, graph[cell])
        if cell in inputs:
            groups.add(tuple(sorted(inputs & reach(reverse, [cell]), key=pos)))
    expected += line("CYCLES", len(groups))
    for group in sorted(groups, key=lambda g: pos(g[0])):
        expected += line("GROUP", *group)
    for cell in members("A1", address(width - 1, height - 1)):
        commands += line("DEPS", cell)
        expected += line("DEPS", *sorted(graph.get(cell, ()), key=pos))
    return commands, expected


def revisions(book, width, height, edits):
    data, expected = sheet(book, width, height)
    query, answer = audit(book, width, height, set(book))
    data += query
    expected += answer
    for version, (key, value) in enumerate(edits):
        data += line("SET", version, key, raw(value))
        expected += line("OK", version + 1)
        if value == "":
            book.pop(key, None)
        else:
            book[key] = value
        query, answer = audit(book, width, height, [key])
        data += query
        expected += answer
    return data, expected


def second():
    diamond = {"A1": 3, "B1": ("+", ref("A1"), ref("A1")),
               "C1": ("*", ref("A1"), 2), "D1": ("SUM", "B1", "C1"),
               "E1": ("/", 1, 0), "A2": ref("D1"), "B2": ref("C2"), "C2": ref("B2")}
    edits = [("A1", 7), ("A1", ref("D1")), ("B1", ref("B1")),
             ("A1", 7), ("B1", 4), ("B2", 4), ("A1", ""), ("A1", 1)]
    yield revisions(diamond, 5, 2, edits)
    yield ("SET,7,A1,3\nSET,8,A1,=1+\nSET,8,A1,=1@\nCSV,A1\n",
           "ERR,VERSION,8\nERR,PARSE,A1,3\nERR,TOKEN,A1,2\n1\n")
    rng = random.Random(SEED)
    keys = members("A1", "D2")
    generated = {key: tree(rng, keys, 2) for key in keys}
    changes = [(rng.choice(keys), tree(rng, keys, 3)) for _ in range(EDITS)]
    assert len(changes) == 24
    yield revisions(generated, 4, 2, changes)


def last_cell(ir, engine):
    data = (HERE / "fixtures/last.txt").read_text()
    expected = "OK,0\n5,10,3\nOK,1\n9,18,7\n"
    observed = execute(ir, engine, data)
    print(f"{engine} final member {observed!r}")
    assert observed == expected, (expected, observed)


def mutation(good, engine):
    last_cell(good, engine)
    root = scratch("missing-final")
    deps = root / "dependencies.vva"
    book = root / "book.vva"
    # Only corrupt construction of reverse edges. Preserve the forward graph
    # for scheduling and the full rectangle in the postfix evaluator.
    body = deps.read_text()
    start = body.index("pub fn precedents(")
    stop = body.index("use std::collections")
    variant = body[start:stop].replace("precedents(", "incomplete(")
    assert variant.count("let end = rect.len();") == 1
    variant = variant.replace("let end = rect.len();", "let end = rect.len() - 1;")
    deps.write_text(body + "\n" + variant)
    original = book.read_text()
    assert original.count("id, &deps);") == 1
    book.write_text(original.replace("id, &deps);", "id, &dependencies::incomplete(&expr));"))
    try:
        last_cell(emit(root, "wrong"), engine)
    except AssertionError as mismatch:
        expected, observed = mismatch.args[0]
        assert observed == "OK,0\n5,10,3\nOK,1\n5,10,7\n", (expected, observed)
        print("rejected missing range edge, direct control 7")
    else:
        raise AssertionError("oracle accepted omitted range edge")


def compare(ir, engine, cases):
    data = "".join(pair[0] for pair in cases)
    expected = "".join(pair[1] for pair in cases)
    got = execute(ir, engine, data)
    if got != expected:
        for i, (a, b) in enumerate(zip(expected.splitlines(), got.splitlines()), 1):
            if a != b:
                raise AssertionError(f"record {i}: expected {a!r}, observed {b!r}")
        raise AssertionError(f"expected {len(expected)} bytes, observed {len(got)}")
    return len(expected.splitlines())


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("engine", choices=("interpreter", "native"))
    cli.add_argument("--through", type=int, choices=range(1, 3), required=True)
    args = cli.parse_args()
    TARGET.mkdir(exist_ok=True, parents=True)
    ir = emit(HERE, "recalc")
    cases = list(first())
    if args.through >= 2:
        cases.extend(second())
        mutation(ir, args.engine)
    count = compare(ir, args.engine, cases)
    brand(args.engine)
    print(f"PASS {args.engine} through {args.through}, {len(cases)} cases, {count} records, brand pair")


if __name__ == "__main__":
    main()
