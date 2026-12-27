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
import tempfile
import zlib

HERE = Path(__file__).resolve().parent
TARGET = Path("target/recalc")
COMPILER = Path(os.environ["VALVALIA_COMPILER"]).resolve()
SEED = 422030
MIN = -(2**63)
MAX = 2**63 - 1
BLANK = ("B", "")


def invoke(*args, data="", reject=False):
    command = [str(COMPILER), *map(str, args)]
    result = subprocess.run(command, input=data.encode(), capture_output=True, timeout=300)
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
    digest.update(os.fsencode((root / "main.vva").resolve()) + b"\0ir\0")
    for path in sorted(root.glob("*.vva")):
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    ir = TARGET / f"{key}-{digest.hexdigest()}.vvair"
    if not ir.exists():
        invoke("ir", root / "main.vva", "-o", ir)
    return ir


def execute(ir, engine, data, root=None, width=1):
    if root is None:
        with tempfile.TemporaryDirectory(dir=TARGET) as private:
            return execute(ir, engine, data, private, width)
    return invoke("run", ir, "--engine", engine, "--grant", "input",
                  "--grant", "out", "--grant", f"root={root}", "--grant", f"threads={width}", data=data)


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
    prefix = "PLAN!" if y >= 64 else ""
    return prefix + chr(65 + x) + str(y % 64 + 1)


def pos(key):
    offset = 64 if key.startswith("PLAN!") else 0
    key = key.split("!")[-1]
    return offset + int(key[1:]) - 1, ord(key[0]) - 65


def members(a, b):
    y0, x0 = pos(a)
    y1, x1 = pos(b)
    return [address(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)]


def ref(key):
    return ("ref", key)


def render(tree, on_plan=False):
    if isinstance(tree, int):
        return str(tree)
    op, *args = tree
    if op == "ref":
        return "STOCK!" + args[0] if on_plan and "!" not in args[0] else args[0]
    if op in ("SUM", "MIN", "MAX"):
        return f"{op}({args[0]}:{args[1]})"
    if op in ("-", "CLAMP") and len(args) == 1:
        return f"{op}({render(args[0], on_plan)})"
    return f"({render(args[0], on_plan)} {op} {render(args[1], on_plan)})"


def raw(tree, key=""):
    if isinstance(tree, tuple):
        return "=" + render(tree, key.startswith("PLAN!"))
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


def snapshot(book, width, height, offset=0):
    _, values = fresh(book)
    end = address(width - 1, offset + height - 1)
    first = address(0, offset)
    command = f"DUMP,{first}:{end}\nCSV,{first}:{end}\n"
    dump = ""
    table = ""
    for y in range(height):
        row = []
        for x in range(width):
            key = address(x, y + offset)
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
                     ('"a"x', "CSV,1,3"), (","*52, "WIDTH"),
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


def audit(book, width, height, roots, plan=False):
    commands, expected = snapshot(book, width, height)
    if plan:
        query, output = snapshot(book, width, height, 64)
        commands += query
        expected += output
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
    cells = members("A1", address(width - 1, height - 1))
    if plan:
        cells += members("PLAN!A1", address(width - 1, height + 63))
    for cell in cells:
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


def third():
    # Specify the expected input cells by row/column, independently of the
    # reference syntax and copy algorithm in the program.
    book = {"B1": 2, "C1": 4, "A2": 3, "A3": 5,
            "B2": ("*", ref("A2"), ref("B1"))}
    data = "IMPORT,3\n,2,4\n3,=$A2*B$1\n5\n"
    expected = "OK,0\n"
    steps = [
        ("COPY,0,B2,C2", {"C2": ("*", ref("A2"), ref("C1"))}),
        ("COPY,1,B2:C2,B3", {"B3": ("*", ref("A3"), ref("B1")),
                              "C3": ("*", ref("A3"), ref("C1"))}),
        ("SET,2,PLAN!A1,=SUM(STOCK!B2:C3)", {"PLAN!A1": ("SUM", "B2", "C3")}),
        ("SET,3,PLAN!B1,=STOCK!$B$2", {"PLAN!B1": ref("B2")}),
        ("COPY,4,PLAN!B1,PLAN!C1", {"PLAN!C1": ref("B2")}),
        ("SET,5,PLAN!A2,=A1+B1", {"PLAN!A2": ("+", ref("PLAN!A1"), ref("PLAN!B1"))}),
        ("SET,6,A2,7", {"A2": 7}),
        ("COPY,7,B2,A1", {"A1": ("*", ref("A1"), ref("A1"))}),
        ("COPY,8,A2:C3,PLAN!A2", {
            "PLAN!" + k: (book[k] if k.startswith("A") else
                          ("*", ref("PLAN!A" + k[1]), ref("PLAN!" + k[0] + "1")))
            for k in members("A2", "C3")}),
    ]
    steps[-1][1]["PLAN!A2"] = 7
    for version, (command, updates) in enumerate(steps, 1):
        book.update(updates)
        query, answer = audit(book, 3, 3, updates, True)
        data += command + "\n" + query
        expected += line("OK", version) + answer
        if version == 6:
            data += "PATH,PLAN!A2,A2\nUSERS,A2\nPATH,A2,PLAN!A1\n"
            expected += ("PATH,PLAN!A2,PLAN!A1,B2,A2\n"
                         "USERS,B2,C2,PLAN!A1,PLAN!B1,PLAN!C1,PLAN!A2\nPATH\n")
    yield data, expected
    yield ("IMPORT,1\n1,2,3,4\nCOPY,0,A1:C1,B1\nCSV,A1:D1\n"
           "COPY,1,B1:D1,A1\nCSV,A1:D1\nCOPY,2,A1:D1,AZ1000000\n",
           "OK,0\nOK,1\n1,1,2,3\nOK,2\n1,2,3,3\nERR,BOUNDS\n")
    yield ("IMPORT,1\n3,=A1,=SUM(A1:B1)\nCOPY,0,B1:C1,A1\nDUMP,A1:C1\n"
           "COPY,1,A1:B1,A2\nDUMP,A2:B2\n",
           "OK,0\nOK,1\nA1,E,#REF\nB1,E,#REF\nC1,E,#DEP\nOK,2\nA2,E,#REF\nB2,E,#REF\n")
    yield ("IMPORT,1\n5,5,=A1,=C1\nSET,0,C1,=B1\nCSV,A1:D1\nVISITS\n"
           "USERS,A1\nUSERS,B1\nPATH,D1,B1\nSET,1,A1,9\nVISITS\nSET,2,B1,4\nVISITS\n",
           "OK,0\nOK,1\n5,5,5,5\nVISITS,C1,D1\nUSERS\nUSERS,C1,D1\nPATH,D1,C1,B1\n"
           "OK,2\nVISITS,A1\nOK,3\nVISITS,B1,C1,D1\n")


def frame(rows):
    body = "".join(rows)
    return line("WORKBOOK", 1, len(rows), zlib.adler32(body.encode())) + body


def saved(book):
    return frame([line(key, raw(book[key], key)) for key in sorted(book, key=pos)])


def fourth():
    revise = (HERE / "fixtures/revise.txt").read_text()
    final = frame(["A1,3\n", "B1,7\n", "C1,=A1*B1\n",
                   "A2,4\n", "B2,10\n", "C2,=A2*B2\n",
                   "PLAN!A1,=SUM(STOCK!C1:C2)\n", "PLAN!B1,=A1*2\n"])
    yield (revise, "OK,0\nOK,1\nOK,2\nVISITS,B2,C2,PLAN!A1,PLAN!B1\n"
           "PATH,PLAN!B1,PLAN!A1,C2,B2\nPLAN!A1,N,61\nPLAN!B1,N,122\n"
           "OK,3\n57,114\nOK,4\nOK,4\n" + final)
    for row, why in [("A1,9", "DUP,A1"), ("STOCK!$A$1,7", "DUP,A1"),
                     ("B1,=1@", "TOKEN,B1,2"), ("B1,=SUM(", "PARSE,B1,5"),
                     ("B1,3,4", "FIELDS"), ("A1000001,7", "ADDRESS"),
                     ('B1,"1', "CSV,5")]:
        yield ("IMPORT,1\n2,=A1\nSET,0,A1,3\nUNDO,1\nBATCH,2,2\nA1,=B1\n"
               + row + "\nVERIFY\nCSV,A1:B1\nDEPS,A1\nUSERS,A1\nVISITS\nREDO,2\nCSV,A1:B1\n",
               "OK,0\nOK,1\nOK,2\nERR,BATCH,2," + why +
               "\nOK,2\n2,2\nDEPS\nUSERS,B1\nVISITS,A1,B1\nOK,3\n3,3\n")
    for broken, why in [
        (final.replace("B2,10", "B2,11"), "CHECKSUM"),
        (final.replace("WORKBOOK,1", "WORKBOOK,2"), "FORMAT"),
        (frame(["A1,1\n", "A1,2\n"]), "LOAD,2,ORDER"),
        (frame(["A1,1\n", "B1,=1+\n"]), "LOAD,2,PARSE,B1,3"),
        (frame(["STOCK!A1,1\n"]), "LOAD,1,SPELLING"),
        (frame(["A1,\n"]), "LOAD,1,EMPTY"),
        (frame(["A1,1\n", 'B1,"abc\n']), "LOAD,2,CSV,7"),
    ]:
        yield ("IMPORT,1\n1,=A1\n" + broken + "CSV,A1:B1\nVERIFY\n",
               "OK,0\nERR," + why + "\n1,1\nOK,0\n")
    yield ("IMPORT,0\nBATCH,0,0\nCOPY,0,A1:Z5,A1\nUNDO,0\nREDO,0\n"
           "BATCH,1,1\nA1,3\nCSV,A1\nSAVE\n",
           'OK,0\nERR,BATCH_SIZE\nERR,BATCH_SIZE\nERR,NO_UNDO\nERR,NO_REDO\n'
           'ERR,VERSION,0\n""\nWORKBOOK,1,0,1\n')
    yield ("IMPORT,1\n1,=A1\nCOPY,0,A1:B1,A2\nUNDO,1\nCSV,A2:B2\n"
           "REDO,2\nCSV,A2:B2\nSET,3,B2,\nUNDO,4\nCSV,A1:B2\nVERIFY\n",
           "OK,0\nOK,1\nOK,2\n,\nOK,3\n1,1\nOK,4\nOK,5\n1,1\n1,1\nOK,5\n")
    yield ("IMPORT,1\n2,=A1\nBATCH,0,2\nA1,7\n", "OK,0\nERR,FRAME\n")


def limits():
    changes = "".join(line("SET", v, "Z64", v) for v in range(128))
    replies = "".join(line("OK", v+1) for v in range(128))
    yield ("IMPORT,0\n" + changes + "SET,128,Z64,3\nCSV,Z64\n",
           "OK,0\n" + replies + "ERR,LIMIT\n127\n")
    grid = line(*([1] * 20)) * 16
    yield ("IMPORT,16\n" + grid + "SET,0,PLAN!A1,1\nBATCH,0,2\n"
           "PLAN!A1,=STOCK!P16\nA1,\nDUMP,PLAN!A1\nSET,1,P16,8\nVISITS\nCSV,PLAN!A1\n",
           "OK,0\nERR,FULL\nOK,1\nPLAN!A1,N,1\nOK,2\nVISITS,P16,PLAN!A1\n8\n")


def split_saves(output):
    """Take the engine's own frame bytes back out, without reserializing."""
    result = []
    rows = output.splitlines(keepends=True)
    for i, row in enumerate(rows):
        if row.startswith("WORKBOOK,"):
            count = int(row.split(",")[2])
            result.append("".join(rows[i:i+count+1]))
    return result


def history_runs(ir, engine):
    # Every state, including cycles and undo, is freshly evaluated in Python.
    # Feed the exact saved frames from the engine to two new processes.
    initial = {"A1": 2, "B1": 4, "C1": ("*", ref("A1"), ref("B1")),
               "A2": '箱, "M6"', "B2": "'001", "C2": ref("C1")}
    total = {"PLAN!A1": ref("C1"), "PLAN!B1": ("+", ref("PLAN!A1"), 3)}
    cycle = {"PLAN!A1": ref("C1"), "C1": ref("PLAN!A1")}
    branch = {"C1": ref("B1"), "B1": 8, "A2": ""}
    data, expected = sheet(initial, 3, 2)
    book = initial.copy()
    states = [("", {}, "")]
    for version, (op, changes) in enumerate([
        ("BATCH", total), ("BATCH", cycle), ("UNDO", {"C1": initial["C1"], "PLAN!A1": total["PLAN!A1"]}),
        ("REDO", cycle), ("UNDO", {"C1": initial["C1"], "PLAN!A1": total["PLAN!A1"]}),
        ("BATCH", branch),
    ]):
        if op == "BATCH":
            request = line(op, version, len(changes))
            for key, value in changes.items():
                request += line(key, raw(value, key))
        else:
            request = line(op, version)
        states.append((request, changes, line("OK", version+1)))
    clean = []
    for version, (request, changes, response) in enumerate(states):
        for key, tree_value in changes.items():
            if tree_value == "":
                book.pop(key)
            else:
                book[key] = tree_value
        query, answer = audit(book, 3, 2, changes or book, True)
        data += request + query + "VERIFY\nSAVE\n"
        expected += response + answer + line("OK", version) + saved(book)
        clean.append(book.copy())
    data += "REDO,6\n"
    expected += "ERR,NO_REDO\n"
    output = execute(ir, engine, data)
    assert_equal(expected, output)
    count = len(expected.splitlines())
    for _ in range(2):
        frames = split_saves(output)
        assert len(frames) == len(clean) == 7
        data = expected = ""
        for snapshot_bytes, book in zip(frames, clean):
            query, answer = audit(book, 3, 2, book, True)
            data += snapshot_bytes + query + "UNDO,0\nVERIFY\nSAVE\n"
            expected += "OK,0\n" + answer + "ERR,NO_UNDO\nOK,0\n" + saved(book)
        output = execute(ir, engine, data)
        assert_equal(expected, output)
        count += len(expected.splitlines())
    print(f"{engine} seven revisions, two fresh process reloads, {count} records")
    return count


def compare(ir, engine, cases):
    data = "".join(pair[0] for pair in cases)
    expected = "".join(pair[1] for pair in cases)
    got = execute(ir, engine, data)
    return assert_equal(expected, got)


def assert_equal(expected, got):
    if got != expected:
        for i, (a, b) in enumerate(zip(expected.splitlines(), got.splitlines()), 1):
            if a != b:
                raise AssertionError(f"record {i}: expected {a!r}, observed {b!r}")
        raise AssertionError(f"expected {len(expected)} bytes, observed {len(got)}")
    return len(expected.splitlines())


def fifth():
    old = line(*([1] * 16)) * 16
    yield ("IMPORT,16\n" + old + "SET,0,Z64,2\nSTATS\nCSV,Z64\n",
           "OK,0\nOK,1\nSTATS,2,257,257,0,0\n2\n")
    labels = "SHEETS,STOCK,PLAN,DEPOT\n"
    fields = {f"A{i}": i % 7 for i in range(1, 318)}
    fields.update({"PLAN!AA65": "=A1+DEPOT!AZ1000000", "DEPOT!A1": "'猫",
                   "DEPOT!AZ1000000": 7})
    rows = [line(k, v) for k, v in fields.items()]
    body = labels + "".join(rows)
    saved_frame = line("WORKBOOK", 3, 321, zlib.adler32(body.encode())) + body
    stats = line("STATS", 3, len(fields), sum(len(str(v).encode()) for v in fields.values()), 2, 2)
    expected = "".join(line(k, "N", v) for k, v in list(fields.items())[:317])
    yield ("SPARSE,321\n" + body + "STATS\nDUMP,A1:A317\nSET,0,A318,3\n"
           "BATCH,0,2\nA1,99\nPLAN!A1,1\nSTATS\nDUMP,PLAN!AA65\nSAVE\n" +
           saved_frame + "DUMP,DEPOT!A1\nUSERS,DEPOT!AZ1000000\nVERIFY\n",
           "OK,0\n" + stats + expected + "ERR,FULL\nERR,FULL\n" + stats +
           "PLAN!AA65,N,7\n" + saved_frame + "OK,0\nDEPOT!A1,T,猫\nUSERS,PLAN!AA65\nOK,0\n")
    yield ("SPARSE,1\nSHEETS,A,B,C,D,E,F,G,H\nSET,0,H!AZ1000000,7\n"
           "SET,1,H!BA1,3\nSPARSE,1\nSHEETS,A,B,C,D,E,F,G,H,I\nSPARSE,1\nSHEETS,A,A\n"
           "CSV,H!AZ1000000\nIMPORT,1\n" + ","*51 + "5\nCSV,AZ1\n",
           "OK,0\nOK,1\nERR,ADDRESS\nERR,SHEETS\nERR,SHEETS\n7\nOK,0\n5\n")
    yield ("IMPORT,512\n" + "\n"*511 + "7\nCSV,A512\nIMPORT,513\n",
           "OK,0\n7\nERR,FRAME\n")


def movement(ir, engine):
    fixture = (HERE / "fixtures/absolute.txt").read_text()
    answer = "OK,0\nOK,1\nOK,2\n7\nUSERS,PLAN!B1\n"
    nearby = fixture.replace("ROW,A2", "ROW,A3").replace("USERS,A3", "USERS,A2")

    def check(source):
        assert_equal(answer, execute(source, engine, nearby))
        result = execute(source, engine, fixture)
        assert result == answer, result

    check(ir)
    root = scratch("absolute")
    source = root / "reshape.vva"
    text = source.read_text()
    old = "if self.vertical && shift != 0 {"
    assert text.count(old) == 1
    source.write_text(text.replace(old, "if self.vertical && shift != 0 && !addr.fixed_row {"))
    wrong = emit(root, "absolute")
    try:
        check(wrong)
    except AssertionError as mismatch:
        assert mismatch.args == ("OK,0\nOK,1\nOK,2\n0\nUSERS\n",), mismatch
        print(f"{engine} rejected stationary absolute row 0 for 7, adjacent control 7")
    else:
        raise AssertionError("stationary absolute row escaped")


def sixth():
    # Independent identities. Each tuple gives the live position of each original
    # row and column. Formula spelling is asserted separately from its value.
    data = ("IMPORT,3\n\n7,3\n5,4\nBATCH,0,2\nPLAN!A1,=SUM(STOCK!A2:A3)\n"
            "PLAN!B1,=STOCK!$A2+STOCK!B$3\n")
    expected = "OK,0\nOK,1\n"
    steps = [
        ("", "AB", "23"),
        ("INSERT,1,ROW,A3", "AB", "24"),
        ("INSERT,2,COL,A1", "BC", "24"),
        ("DELETE,3,ROW,A3", "BC", "23"),
        ("DELETE,4,COL,A1", "AB", "23"),
        ("UNDO,5", "BC", "23"),
        ("REDO,6", "AB", "23"),
    ]
    previous = {}
    for version, (op, (a, b), (y, z)) in enumerate(steps, 1):
        book = {a+y: 7, b+y: 3, a+z: 5, b+z: 4,
                "PLAN!A1": ("SUM", a+y, a+z), "PLAN!B1": ("+", ref(a+y), ref(b+z))}
        roots = {k for k in book.keys() | previous.keys() if book.get(k) != previous.get(k)}
        if not op:
            roots = {"PLAN!A1", "PLAN!B1"}
        else:
            data += op + "\n"
            expected += line("OK", version)
        query, answer = audit(book, 3, 4, roots, True)
        spellings = dict(book, **{"PLAN!A1": f"=SUM(STOCK!{a}{y}:{a}{z})",
                                 "PLAN!B1": f"=STOCK!${a}{y}+STOCK!{b}${z}"})
        data += query + "SAVE\nVERIFY\n" + line("USERS", a+y)
        expected += answer + saved(spellings) + line("OK", version) + "USERS,PLAN!A1,PLAN!B1\n"
        previous = book
    yield data, expected
    yield ("IMPORT,2\n=A2,=SUM(A1:A2)\n7\nDELETE,0,ROW,A2\nSET,1,A2,9\n"
           "DUMP,A1:B1\nDEPS,A1\nUSERS,A2\nUNDO,2\nUNDO,3\nCSV,A1:B1\nREDO,4\nCSV,A1:B1\n",
           "OK,0\nOK,1\nOK,2\nA1,E,#REF\nB1,E,#REF\nDEPS\nUSERS\nOK,3\nOK,4\n7,14\nOK,5\n#REF,#REF\n")
    yield ("IMPORT,1\n7,=$A$1\nSET,0,AZ1,1\nSET,1,A1,9\nUNDO,2\nINSERT,3,COL,A1\n"
           "VISITS\nCSV,A1:B1\nDEPS,B1\nREDO,3\nCSV,A1:B1\n",
           "OK,0\nOK,1\nOK,2\nOK,3\nERR,BOUNDS\nVISITS,A1,B1\n7,7\nDEPS,A1\nOK,4\n9,9\n")


def seventh():
    # Branch choices are made independently from the literal inputs before
    # computing reachability. Equal switches must still replace both edges.
    data = ('IMPORT,1\n1,5,5,"=IF(A1>0,B1,C1)","=IF(A1=0,1/0,D1)",'
            '"=IFERROR(E1,C1)","=IF(A1<0,G1,F1)"\n')
    expected = "OK,0\n"
    inputs = {"A1": 1, "B1": 5, "C1": 5}
    previous = {}
    for i, change in enumerate([None, ("A1", 0), ("B1", 11), ("C1", 8),
                                ("A1", -1), ("A1", 1), ("B1", -5)]):
        if change:
            key, value = change
            inputs[key] = value
            data += line("SET", i-1, key, value)
            expected += line("OK", i)
        positive = inputs["A1"] > 0
        zero = inputs["A1"] == 0
        # Hold the test edges even when a selected result is a literal error.
        book = dict(inputs)
        def tested(arg):
            return ("+", ("*", ref("A1"), 0), arg)
        book["D1"] = tested(ref("B1" if positive else "C1"))
        book["E1"] = tested(("/", 1, 0) if zero else ref("D1"))
        book["G1"] = tested(ref("G1" if inputs["A1"] < 0 else "F1"))
        graph, values = fresh(book)
        graph["F1"] = {"E1", "C1"} if zero else {"E1"}
        values["F1"] = values["C1" if zero else "E1"]
        if inputs["A1"] >= 0:
            values["G1"] = values["F1"]
        roots = reach(reverse_edges(previous), [key]) if change else set(graph)
        previous = graph
        data += "VISITS\nCYCLES\nDUMP,A1:G1\nVERIFY\n"
        expected += line("VISITS", *sorted(roots, key=pos))
        expected += "CYCLES,1\nGROUP,G1\n" if inputs["A1"] < 0 else "CYCLES,0\n"
        keys = members("A1", "G1")
        expected += "".join(line(k, *values[k]) for k in keys) + line("OK", i)
        for k in keys:
            data += line("DEPS", k) + line("USERS", k)
            expected += line("DEPS", *sorted(graph[k], key=pos))
            expected += line("USERS", *sorted(reach(reverse_edges(graph), [k]) - {k}, key=pos))
    yield data, expected
    yield ('IMPORT,1\n0,"=IF(A1,1/0,IF(1,3,1/0))","=IFERROR(3,C1)",'
           '"=IF(1/0,B1,C1)","=IFERROR(9223372036854775807+1,9)"\n'
           'CSV,A1:E1\nDEPS,C1\nDEPS,D1\nCYCLES\n',
           "OK,0\n0,3,3,#DIV0,9\nDEPS\nDEPS\nCYCLES,0\n")


def named_brand(engine):
    root = scratch("named-brand")
    main = root / "main.vva"
    preamble = main.read_text().split("pub fn main(")[0]
    probe = """
pub fn main(mut out: Stdout) {
    let mut one = book::new();
    let mut two = book::new();
    let own = one.names.store.insert(names::Definition {
        scope: 0, word: String::from("QTY"), target: String::from("A1"),
    });
    let other = two.names.store.insert(names::Definition {
        scope: 0, word: String::from("QTY"), target: String::from("A2"),
    });
    let name = names::lookup(&one.names.store, own);
    out.write(name.target.as_bytes());
    let rect = ranges::parse(&one.labels, "A1:B1").unwrap();
    one.insert(0, String::from("7"), expression::literal(expression::Value::Number(7)));
    one.insert(address::AREA, String::from("9"), expression::literal(expression::Value::Number(9)));
    {
        let (stock, plan) = one.pages.split_at_mut(1);
        let borrowed = views::rows(&stock[0], &one.labels[0], rect);
        plan[0][0].raw.push_str("5");
        assert!(plan[0][0].raw == "95");
        out.write(borrowed[0].label.as_bytes());
        out.write(borrowed[0].fields[0].as_bytes());
    }
    one.pages[0].clear();
}
"""
    main.write_text(preamble + probe)
    assert invoke("run", emit(root, "named-twin"), "--engine", engine,
                  "--grant", "out") == "A1STOCK7"
    main.write_text(preamble + probe.replace("one.names.store, own", "one.names.store, other"))
    invoke("check", main, reject=True)


def eighth():
    yield ("IMPORT,2\n2,3\n3,2\nNAME,0,*,QTY,STOCK!A1:A2\nNAME,1,*,TOTAL,@QTY\n"
           "SET,2,C1,=SUM(@TOTAL)\nCOPY,3,C1,PLAN!C1\nNAME,4,PLAN,QTY,STOCK!B1:B2\n"
           "ROWS,PLAN,TOTAL\nCSV,C1\nCSV,PLAN!C1\nUSERS,A1\nUSERS,B1\nPATH,PLAN!C1,B2\n"
           "NAME,5,*,QTY,STOCK!B1:B2\nVISITS\nDEPS,C1\nUSERS,A1\nUSERS,B1\n"
           "SET,6,B1,7\nVISITS\nCSV,C1\nCSV,PLAN!C1\nNAME,7,*,QTY,@TOTAL\n"
           "UNNAME,7,PLAN,QTY\nRENAME,8,STOCK,WAREHOUSE\nNAMES\nROWS,PLAN,TOTAL\n"
           "UNNAME,9,*,QTY\nCSV,C1\nUSERS,B2\nUNDO,10\nCSV,C1\nREDO,11\nCSV,C1\nVERIFY\n",
           "OK,0\nOK,1\nOK,2\nOK,3\nOK,4\nOK,5\nSTOCK,3\nSTOCK,2\n5\n5\n"
           "USERS,C1\nUSERS,PLAN!C1\nPATH,PLAN!C1,B2\nOK,6\nVISITS,A1,B1,C1,A2,B2,PLAN!C1\n"
           "DEPS,B1,B2\nUSERS\nUSERS,C1,PLAN!C1\nOK,7\nVISITS,B1,C1,PLAN!C1\n9\n9\n"
           "ERR,NAME_CYCLE\nOK,8\nOK,9\nBIND,*,TOTAL,@QTY\nBIND,*,QTY,WAREHOUSE!B1:B2\n"
           "WAREHOUSE,7\nWAREHOUSE,2\nOK,10\n#REF\nUSERS\nOK,11\n9\nOK,12\n#REF\nOK,12\n")
    yield ("IMPORT,1\n7\nSET,0,PLAN!A1,=STOCK!A1\nRENAME,1,STOCK,BASE\n"
           "RENAME,2,PLAN,ORDERS\nSET,3,BASE!A1,8\nCSV,ORDERS!A1\nUSERS,A1\n"
           "RENAME,4,BASE,ORDERS\nVERIFY\n",
           "OK,0\nOK,1\nOK,2\nOK,3\nOK,4\n8\nUSERS,ORDERS!A1\nERR,SHEET\nOK,4\n")


def recovery(ir, engine):
    def encode(version, body):
        return line("SESSION", 1, version, len(body), zlib.adler32(body)).encode() + body

    with tempfile.TemporaryDirectory(dir=TARGET) as folder:
        root = Path(folder)
        file = root / "session"

        def run(commands, answer, source=ir):
            assert_equal(answer, execute(source, engine, commands, root))

        edits = ("NAME,0,*,QTY,A1:A2\nSET,1,PLAN!B1,=SUM(@QTY)\nINSERT,2,ROW,A2\n"
                 "BATCH,3,2\nA2,4\nB2,delivery\nUNDO,4\n")
        run("IMPORT,2\n2\n3\n" + edits + "CHECKPOINT,5\n",
            "".join(line("OK", i) for i in range(6)) + "OK,5\n")
        body = (saved({"A1": 2, "A2": 3}) + edits).encode()
        good = encode(5, body)
        assert file.read_bytes() == good and file.stat().st_mode & 0o077 == 0
        run("RESUME,4\nVERIFY\n", "ERR,STALE\nOK,0\n")
        for broken in [good[:-1], encode(5, body.replace(b"UNDO,4", b"UNDO,3")),
                       encode(5, body.replace(b"UNDO,4", b"UNDO,4,bad"))]:
            file.write_bytes(broken)
            run("IMPORT,1\n8\nRESUME,5\nCSV,A1\nVERIFY\n", "OK,0\nERR,SESSION\n8\nOK,0\n")
        file.write_bytes(good)
        resume = ("RESUME,5\nCSV,PLAN!B1\nNAMES\nREDO,5\nCSV,PLAN!B1\n"
                  "PATH,PLAN!B1,A2\nUNDO,6\nREDO,7\nSET,8,A2,9\nCSV,PLAN!B1\nCHECKPOINT,9\n")
        expected = ("OK,5\n5\nBIND,*,QTY,A1:A3\nOK,6\n9\nPATH,PLAN!B1,A2\n"
                    "OK,7\nOK,8\nOK,9\n14\nOK,9\n")
        run(resume, expected)
        last = file.read_bytes()
        run("RESUME,9\nUNDO,9\nCSV,PLAN!B1\nVERIFY\n", "OK,9\nOK,10\n9\nOK,10\n")
        # Inject an early return immediately adjacent to the atomic operation.
        for after in (False, True):
            directory = scratch("interrupt")
            source = directory / "snapshot.vva"
            original = source.read_text()
            rename = '    root.rename("session.next", "session").map_err(io)?;'
            assert original.count(rename) == 1
            stop = '    if revision == 9 { return Err(String::from("STOP")); }'
            point = [rename, stop] if after else [stop, rename]
            source.write_text(original.replace(rename, "\n".join(point)))
            file.write_bytes(good)
            run(resume, expected[:-5] + "ERR,STOP\n", emit(directory, "interrupt"))
            assert file.read_bytes() == (last if after else good)
            assert (root / "session.next").exists() != after
            v = 9 if after else 5
            run(line("RESUME", v) + "CSV,PLAN!B1\n", line("OK", v) + line(14 if after else 5))
        print(f"{engine} replay and interruption controls, two rename boundaries")


def ninth():
    yield ("IMPORT,1\n7\nCHECKPOINT,1\nCHECKPOINT,0\nSET,0,A1,9\nRESUME,0\nCSV,A1\n",
           "OK,0\nERR,VERSION,0\nOK,0\nOK,1\nOK,0\n7\n")


PEER = "f0d4145a9baacc1a90f8d456ef95d53c929040bb"


def peer_ir():
    path = "examples/programs/rowquery"
    with tempfile.TemporaryDirectory(dir=TARGET) as folder:
        directory = Path(folder)
        archive = subprocess.check_output(["git", "archive", PEER, path, "LICENSE", "NOTICE"], timeout=30)
        subprocess.run(["tar", "-x", "-C", directory], input=archive, timeout=30, check=True)
        assert all((directory / name).is_file() for name in ("LICENSE", "NOTICE"))
        return emit(directory / path, "rowquery")


def peer_export(ir, engine):
    import sqlite3
    initial = [("bolt", 2, None), ("bolt", 3, ""), ("nut", 4, r"\N"),
               ("nut", 1, "box, large")]
    delivered = initial[:1] + [("bolt", 7, "delivery")] + initial[1:]
    with tempfile.TemporaryDirectory(dir=TARGET) as folder:
        sql_ir = peer_ir()
        root = Path(folder) / "tables"
        root.mkdir(mode=0o700)
        data = (HERE / "fixtures/delivery.txt").read_text()
        output = execute(ir, engine, data + "SET,6,B1,=1/0\nAUDIT,bad,A1:B2,sku:text,qty:i64\n", root)
        assert not (root / "bad").exists() and not (root / ".audit").exists()
        sql = ("SELECT sku, SUM(qty) AS total, COUNT(*) AS entries, COUNT(note) AS notes "
               "FROM Inventory GROUP BY sku ORDER BY sku")
        requests = ""
        expected = []
        totals = []
        for dataset, rows in (("before", initial), ("after", delivered)):
            with sqlite3.connect(":memory:") as db:
                db.execute("CREATE TABLE Inventory(sku TEXT, qty INTEGER, note TEXT)")
                db.executemany("INSERT INTO Inventory VALUES (?,?,?)", rows)
                groups = db.execute(sql).fetchall()
            db.close()
            totals.append("".join(line(row[1]) for row in groups) +
                          "".join(line("SUBTOTAL", k, s, n, n, m) for k, s, n, m in groups))
            expected.extend(["R", "t"+k, f"i{s}", f"i{n}", f"i{m}"] for k, s, n, m in groups)
            requests += f"{dataset}\tsplit-scan\t{sql}\n"
            schema = (root / dataset / "schema").read_bytes()
            assert schema == b"Inventory sku:text qty:i64 note:text\n"
            csv_bytes = (root / dataset / "Inventory.csv").read_bytes()
            assert csv_bytes == "".join(line(k, n).strip() + "," + (
                "\\N\n" if v is None else '"\\N"\n' if v == r"\N" else line(v))
                for k, n, v in rows).encode()
        assert_equal("OK,0\nOK,1\nOK,2\nOK,3\nOK,4\n" + totals[0] +
                     "OK,4\nOK,5\nOK,6\nVISITS,A2,B2,C2,PLAN!A1\n" +
                     line("CHANGE", "PLAN!A1", "N", 5, "N", 12, 0, 0, 1) +
                     line("CHANGES", 6, 1, 1) + totals[1] +
                     "OK,6\nOK,6\nOK,7\nERR,CELL,B1\n", output)
        for width in (1, 2):
            result = invoke("run", sql_ir, "--engine", engine, "--grant", "input",
                            "--grant", "out", "--grant", f"threads={width}",
                            "--grant", f"tables={root}", data=requests)
            records = [r.split("\t") for r in result.splitlines()]
            assert [r[0] for r in records] == list("CRRECRRE"), result
            assert [r for r in records if r[0] == "R"] == expected, result
        print(f"{engine} Row Query {PEER}, 2 exports, 4 groups x 2 widths, SQLite and sheet totals")


def tenth():
    yield ("IMPORT,1\ntext,7\nAUDIT,bad,A1,A:i64\nAUDIT,wide,A1:I1,x:text\n"
           "AUDIT,tall,A1:A129,x:text\nAUDIT,dup,A1:B1,x:text,X:i64\n",
           "OK,0\nERR,CELL,A1\nERR,SHAPE\nERR,SHAPE\nERR,SCHEMA\n")


def eleventh():
    items = [[3, 7], [1, 2], [3, 9]]
    keys = ["FIRST", "LAST", "UNIQUE"]
    formulas = [f"=LOOKUP(C1,A1:B3,{key})" for key in keys]
    data = line("IMPORT", 3) + line(*items[0], 3, *formulas) + line(*items[1]) + line(*items[2])
    expected = "OK,0\n"
    needle = 3
    for i, edit in enumerate([None, ("B3", 8), ("C1", 1), ("C1", 9), ("A3", 9)]):
        if edit:
            cell, n = edit
            data += line("SET", i-1, cell, n)
            expected += line("OK", i)
            if cell == "C1":
                needle = n
            else:
                y, x = pos(cell)
                items[y][x] = n
            data += line("VISITS")
            expected += line("VISITS", *sorted([cell, "D1", "E1", "F1"], key=pos))
        found = [n for k, n in items if k == needle]
        output = ["#MISSING"] * 3 if not found else [
            found[0], found[-1], found[0] if len(found) == 1 else "#DUP"]
        data += "CSV,D1:F1\nDEPS,F1\nUSERS,B3\nPATH,D1,B3\nVERIFY\n"
        expected += line(*output) + ("DEPS,A1,B1,C1,A2,B2,A3,B3\nUSERS,D1,E1,F1\n"
                                     "PATH,D1,B3\n") + line("OK", i)
    yield data, expected
    yield ('IMPORT,1\n1,4,"=LOOKUP(1,A1:B128,FIRST)"\nCSV,C1\n'
           'SET,0,C1,"=LOOKUP(1,A1:B129,FIRST)"\nCSV,C1\n',
           "OK,0\n4\nERR,PARSE,C1,13\n4\n")


def twelfth():
    data = ("IMPORT,2\n2,=A1*3\n4,=CLAMP(A2*100)\nBATCH,0,4\nPLAN!A1,7\n"
            "PLAN!B1,=A1*2\nPLAN!A2,=B2\nPLAN!B2,=A2\n")
    expected = "OK,0\nOK,1\n"
    for i, n in enumerate([2, 3, -4]):
        if i:
            data += line("SET", i, "A1", n)
            expected += line("OK", i+1)
        data += "REPORT,A1:B2,PLAN!A1:B2\nVERIFY\n"
        expected += line("REGION", "A1:B2", 4, 2 if i else 0, 0, 4, 104 + 4*n)
        expected += line("REGION", "PLAN!A1:B2", 4, 0 if i else 4, 2, 2, 21)
        expected += line("OK", i+1)
    yield data, expected
    yield ("IMPORT,1\n2,=A1,7\nREPORT,A1:B1,B1:C1\nREPORT,B1,C1\n"
           "REPORT,A1:B1,C1\n",
           "OK,0\nERR,OVERLAP\nERR,EXTERNAL,A1\nREGION,A1:B1,2,2,0,2,4\nREGION,C1,1,1,0,1,7\n")


def paired_width(ir, engine):
    for data, expected in twelfth():
        assert_equal(expected, execute(ir, engine, data, width=2))
    print(f"{engine} paired region reports width 2")


def thirteenth():
    data = "IMPORT,1\n2,2,=A1,=C1\nCHANGES,A1:D1\n"
    expected = "OK,0\nCHANGES,0,0,0\n"
    book = {"A1": 2, "B1": 2, "C1": ref("A1"), "D1": ref("C1")}
    for i, (key, value) in enumerate([("C1", ref("B1")), ("B1", 7), ("B1", "'"),
                                      ("B1", ""), ("B1", "'M6, bolt"), ("B1", 2)], 1):
        old = book.copy()
        old_graph, before = fresh(old)
        if value == "":
            del book[key]
        else:
            book[key] = value
        graph, after = fresh(book)
        data += line("SET", i-1, key, raw(value)) + "CHANGES,A1:D1\n"
        answer = ""
        rows = changed = 0
        for cell in members("A1", "D1"):
            field = old.get(cell) != book.get(cell)
            edges = old_graph.get(cell, set()) != graph.get(cell, set())
            a, b = before.get(cell, BLANK), after.get(cell, BLANK)
            if field or edges or a != b:
                answer += line("CHANGE", cell, *a, *b, int(field), int(edges), int(a != b))
                rows += 1
                changed += a != b
        answer += line("CHANGES", i, rows, changed)
        data += line("SET", i-1, key, 8) + "CHANGES,A1:D1\n"
        expected += line("OK", i) + answer + line("ERR", "VERSION", i) + answer
    yield data, expected
    yield ("IMPORT,1\n2,=A1\nSET,0,A1,3\nUNDO,1\nCHANGES,B1\nREDO,2\nCHANGES,B1\n",
           "OK,0\nOK,1\nOK,2\nCHANGE,B1,N,3,N,2,0,0,1\nCHANGES,2,1,1\n"
           "OK,3\nCHANGE,B1,N,2,N,3,0,0,1\nCHANGES,3,1,1\n")


def fourteenth():
    import sqlite3
    rows = [("bolt", 3, ""), ("bolt", 0, None), ("bolt", -2, "return"),
            ("nut", 1, r"\N"), ("nut", None, ""), ("pack,12", None, '"'),
            ("001", 7, "box"), ("", None, None), ("", 0, "")]
    random.Random(SEED).shuffle(rows)
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE TABLE stock(sku TEXT, qty INTEGER, note TEXT)")
        db.executemany("INSERT INTO stock VALUES (?,?,?)", rows)
        groups = db.execute(
            "SELECT sku, SUM(qty), COUNT(*), COUNT(qty), COUNT(note) "
            "FROM stock GROUP BY sku ORDER BY sku").fetchall()
    finally:
        db.close()
    data = line("IMPORT", len(rows))
    for key, qty, note in rows:
        data += line("'" + key, qty, None if note is None else "'" + note)
    source = f"A1:C{len(rows)}"
    data += line("SUBTOTAL", source)
    expected = line("OK", 0) + "".join(line("SUBTOTAL", *g) for g in groups)
    data += line("BATCH", 0, 2*len(groups))
    for i, (key, total, *_) in enumerate(reversed(groups), 1):
        data += line(f"PLAN!A{i}", "'" + key) + line(f"PLAN!B{i}", total)
    query = line("RECONCILE", source, f"PLAN!A1:B{len(groups)}")
    data += query + "BATCH,1,2\nPLAN!A1,zzz\nPLAN!B3,5\n" + query
    expected += ("OK,1\nRECONCILE,5,0\nOK,2\nMISMATCH,bolt,1,5\n"
                 'MISSING,"pack,12",,\nEXTRA,zzz,,\nRECONCILE,3,3\n')
    data += "SET,2,PLAN!A1,nut\n" + query + "UNDO,3\nUNDO,4\n" + query
    expected += "OK,3\nERR,DUP,PLAN!A2\nOK,4\nOK,5\nRECONCILE,5,0\n"
    yield data, expected
    yield (f"IMPORT,3\nnut,1,\nbolt,{MAX},\nbolt,1,\nSUBTOTAL,A1:C3\n"
           "SET,0,B3,=1/0\nSUBTOTAL,A1:C3\nSET,1,B3,bad\nSUBTOTAL,A1:C3\n"
           "SET,2,B3,0\nSET,3,C3,7\nSUBTOTAL,A1:C3\nSUBTOTAL,A1:B3\nVERIFY\n",
           "OK,0\nERR,OVERFLOW,B3\nOK,1\nERR,CELL,B3\nOK,2\nERR,CELL,B3\n"
           "OK,3\nOK,4\nERR,CELL,C3\nERR,SHAPE\nOK,4\n")
    yield ("IMPORT,128\n" + "bolt,1\n"*128 +
           "SUBTOTAL,A1:C128\nSUBTOTAL,A1:C129\nRECONCILE,A1:C128,D1:E129\n",
           "OK,0\nSUBTOTAL,bolt,128,128,128,0\nERR,SHAPE\nERR,SHAPE\n")
    yield named_delivery()


def named_delivery():
    # Stable identities for the four endpoints and the new delivery. Reconstruct
    # sparse addresses, both edge directions and portable bytes from scratch.
    stock = {"p": ("bolt", 2), "q": ("bolt", 3), "r": ("nut", 4), "s": ("nut", 1),
             "d": ("bolt", 7)}
    summary = {"PLAN!A1": "bolt", "PLAN!B1": "=SUM(@BOLTS)",
               "PLAN!A2": "nut", "PLAN!B2": "=SUM(@NUTS)"}
    frames = [
        ("", "pqrs", 0, None),
        ("INSERT,0,ROW,AA66\n", "p_qrs", 1, None),
        ("BATCH,1,2\nAA66,bolt\nAB66,7\n", "pdqrs", 2, ["AA66", "AB66", "PLAN!B1"]),
        ("BATCH,2,2\nAB66,3\nSTOCK!AB66,4\n", "pdqrs", 2, ["AA66", "AB66", "PLAN!B1"]),
        ("DELETE,2,ROW,A66\n", "pqrs", 3, None),
        ("UNDO,3\n", "pdqrs", 4, None),
        ("REDO,4\n", "pqrs", 5, None),
    ]
    data = expected = ""
    for command, order, version, visits in frames:
        fields = {}
        for y, item in enumerate(order, 65):
            if item in stock:
                fields[f"AA{y}"], fields[f"AB{y}"] = stock[item]
        fields.update(summary)
        names = ""
        graph = {}
        totals = []
        for i, (sku, left, right) in enumerate([("BOLTS", "p", "q"), ("NUTS", "r", "s")], 1):
            keys = [f"AB{65+j}" for j in range(order.index(left), order.index(right)+1)]
            names += line("BIND", "*", sku, f"{keys[0]}:{keys[-1]}")
            graph[f"PLAN!B{i}"] = keys
            total = 0
            for k in keys:
                total += fields.get(k, 0)
                assert MIN <= total <= MAX
            totals.append(line(f"PLAN!B{i}", "N", total))
        body = "SHEETS,STOCK,PLAN,DEPOT\n" + names + "".join(line(*pair) for pair in fields.items())
        size = len(fields) + 3
        data += command or line("SPARSE", size) + body
        expected += "ERR,BATCH,2,DUP,AB66\n" if command.startswith("BATCH,2") else line("OK", version)
        data += "NAMES\nDUMP,PLAN!B1:B2\nVISITS\nSAVE\nVERIFY\n"
        expected += names + "".join(totals) + line("VISITS", *(visits or fields))
        expected += line("WORKBOOK", 3, size, zlib.adler32(body.encode())) + body + line("OK", version)
        for cell, keys in graph.items():
            data += line("DEPS", cell)
            expected += line("DEPS", *keys)
            for key in keys:
                data += line("USERS", key)
                expected += line("USERS", cell)
        data += line("RECONCILE", f"AA65:AC{64+len(order)}", "PLAN!A1:B2")
        expected += "ERR,CELL,AA66\n" if "_" in order else "RECONCILE,2,0\n"
    return data, expected


def fifteenth():
    # Keep the three policies on another sheet while inserting a duplicate.
    data = "IMPORT,3\n3,8\n1,2\n3,9\nBATCH,0,3\n"
    for col, policy in zip("ABC", ("FIRST", "LAST", "UNIQUE")):
        data += line("PLAN!" + col + "1", f"=LOOKUP(3,STOCK!A1:B3,{policy})")
    expected = "OK,0\nOK,1\n"
    base = [(3, 8), (1, 2), (3, 9)]
    gap = base[:1] + [(None, None)] + base[1:]
    extra = base[:1] + [(3, 7)] + base[1:]
    for i, (command, rows) in enumerate([
            ("", base), ("INSERT,1,ROW,A2\n", gap),
            ("BATCH,2,2\nA2,3\nB2,7\n", extra), ("UNDO,3\n", gap),
            ("REDO,4\n", extra), ("DELETE,5,ROW,A2\n", base)], 1):
        data += command + line("MATCHES", 3, f"A1:B{len(rows)}")
        if command:
            expected += line("OK", i)
        values = []
        for y, (key, value) in enumerate(rows, 1):
            if key == 3:
                expected += line("MATCH", f"A{y}", f"B{y}", "N", value)
                values.append(value)
        data += "CSV,PLAN!A1:C1\nUSERS,B2\nVERIFY\n"
        expected += line("MATCHES", len(values)) + line(values[0], values[-1], "#DUP")
        expected += "USERS,PLAN!A1,PLAN!B1,PLAN!C1\n" + line("OK", i)
    yield data, expected
    yield ('IMPORT,1\n1\nBATCH,0,5\nPLAN!A1,-1\nPLAN!A2,-1\nPLAN!B2,"box, blue"\n'
           'PLAN!A3,-1\nPLAN!B3,=1/0\nMATCHES,-1,PLAN!A1:B3\nMATCHES,1,PLAN!A1:B3\n'
           'SET,1,PLAN!A3,text\nMATCHES,-1,PLAN!A1:B3\nSET,2,PLAN!A3,=1/0\n'
           'MATCHES,-1,PLAN!A1:B3\nMATCHES,bad,A1:B1\nMATCHES,1,A1:B129\nVERIFY\n',
           'OK,0\nOK,1\nMATCH,PLAN!A1,PLAN!B1,B,\nMATCH,PLAN!A2,PLAN!B2,T,"box, blue"\n'
           'MATCH,PLAN!A3,PLAN!B3,E,#DIV0\nMATCHES,3\nMATCHES,0\nOK,2\nERR,#TYPE\n'
           'OK,3\nERR,#DEP\nERR,KEY\nERR,SHAPE\nOK,3\n')
    data = 'IMPORT,1\n"=LOOKUP(1,#REF!:B2,FIRST)"\nCSV,A1\n'
    expected = "OK,0\n#REF\n"
    for endpoints in ("#REF!:BAD", "BAD:#REF!"):
        expr = f"=LOOKUP(1,{endpoints},FIRST)"
        data += line("SET", 0, "A1", expr) + "CSV,A1\nVERIFY\n"
        expected += line("ERR", "PARSE", "A1", expr.index("BAD")) + "#REF\nOK,0\n"
    yield data, expected


def stage16():
    declarations = {"A": 5, "B": 5}
    expected = "OK,0\n"
    for v, last in enumerate([2, 9, 2], 1):
        expected += line("OK", v)
        source = [("A", last), ("B", 5), ("A", 3)]
        for d, (key, target) in enumerate(declarations.items(), 1):
            rows = [(i, qty) for i, (k, qty) in enumerate(source, 1) if k == key]
            total = 0
            for _, quantity in rows:
                total += quantity
                assert MIN <= total <= MAX
            expected += line("EQUAL" if total == target else "MISMATCH", key, total, target)
            for i, n in rows:
                expected += line("DELIVERY", f"A{i}", f"B{i}", "N", n)
                if i == 1:
                    expected += "SEARCH,7\n"
                    matches = [(j, x) for j, (k, x) in enumerate([(7, 2), (1, 4), (7, last)], 1) if k == 7]
                    for j, x in matches:
                        expected += line("MATCH", f"D{j}", f"E{j}", "N", x)
                    expected += line("MATCHES", len(matches))
            expected += line("DECLARED", f"PLAN!A{d}", f"PLAN!B{d}", "N", target)
        expected += line("TRAIL", v, len(declarations))
    yield (HERE / "fixtures/trail.txt").read_text(), expected
    yield ("IMPORT,1\nA,,\nSET,0,PLAN!A1,B\nTRAIL,A1:C1,PLAN!A1:B1\n"
           "SET,1,B1,text\nTRAIL,A1:C1,PLAN!A1:B1\n",
           "OK,0\nOK,1\nMISSING,A,,\nDELIVERY,A1,B1,B,\nEXTRA,B,,\n"
           "DECLARED,PLAN!A1,PLAN!B1,B,\nTRAIL,1,2\nOK,2\nERR,CELL,B1\n")


def adjacency(ir, engine):
    def check(source):
        for order in ("A,2\nA,3\nB,5\n", "A,2\nB,5\nA,3\n"):
            data = ("IMPORT,3\n" + order + "BATCH,0,4\nPLAN!A1,A\nPLAN!B1,5\n"
                    "PLAN!A2,B\nPLAN!B2,5\nRECONCILE,A1:C3,PLAN!A1:B2\n")
            got = execute(source, engine, data)
            assert got == "OK,0\nOK,1\nRECONCILE,2,0\n", (order, got)

    check(ir)
    root = scratch("adjacent")
    file = root / "reconcile.vva"
    text = file.read_text()
    search = "groups.iter().position(|g| g.sku == sku)"
    assert text.count(search) == 1
    adjacent = ("if !groups.is_empty() && groups[groups.len() - 1].sku == sku "
                "{ Some(groups.len() - 1) } else { None }")
    file.write_text(text.replace(search, adjacent))
    wrong = emit(root, "adjacent")
    try:
        check(wrong)
    except AssertionError as error:
        assert error.args[0] == ("A,2\nB,5\nA,3\n",
                                 "OK,0\nOK,1\nMISMATCH,A,2,5\nMISSING,A,3,\nRECONCILE,1,2\n"), error
        print(f"{engine} adjacent mutant split A into 2 and 3, nearby sorted control matched")
    else:
        raise AssertionError("adjacent grouping escaped")


def stage17():
    data = ("IMPORT,3\n2\n\n3\nNAME,0,*,QTY,A1:A3\nNAME,1,*,ALIAS,@QTY\n"
            "NAMEDSUM,PLAN,ALIAS\nPREVIEW,2,,3\nINSERT,2,ROW,A2\nSET,3,A2,-5\n"
            "NAMEDSUM,PLAN,ALIAS\nPREVIEW,2,-5,,3\nDELETE,4,ROW,A1\nNAMEDSUM,PLAN,QTY\n"
            "UNDO,5\nNAMEDSUM,PLAN,QTY\nSET,6,A2,text\nNAMEDSUM,PLAN,QTY\nVERIFY\n")
    yield data, ("OK,0\nOK,1\nOK,2\nSUM,2,5\nSUM,2,5\nOK,3\nOK,4\nSUM,3,0\nSUM,3,0\n"
                 "OK,5\nERR,NAME\nOK,6\nSUM,3,0\nOK,7\nERR,CELL,A2\nOK,7\n")
    yield (f"PREVIEW,,\nPREVIEW,2,bad\nPREVIEW,{MAX},1,-1\nPREVIEW," + ",".join(["1"]*512)
           + "\nPREVIEW," + ",".join(["1"]*513) + "\n",
           "SUM,0,\nERR,CELL,A2\nERR,OVERFLOW,A2\nSUM,512,512\nERR,SHAPE\n")


def subtotal_brand(ir, engine):
    root = scratch("subtotal-brand")
    main = root / "main.vva"
    preamble = main.read_text().split("pub fn main(")[0]
    probe = r"""
pub fn main(mut out: Stdout) {
    let mut one = book::new();
    let mut two = book::new();
    let own = one.names.store.insert(names::Definition {
        scope: 0, word: String::from("QTY"), target: String::from("A1"),
    });
    one.names.keys.push(own);
    let foreign = two.names.store.insert(names::Definition {
        scope: 0, word: String::from("QTY"), target: String::from("A1"),
    });
    one.labels.push(String::from("AUX"));
    one.pages.push(Vec::new());
    for i in 0..3 {
        one.insert(i * address::AREA, (i + 7).to_string(),
            expression::literal(expression::Value::Number((i + 7) as i64)));
    }
    one.calculate();
    let sum = subtotal::named(&one, &one.labels, &one.names, 0, own).unwrap();
    out.write(sum.value.to_string().as_bytes());
    let rect = ranges::parse(&one.labels, "A1").unwrap();
    let plan = ranges::parse(&one.labels, "PLAN!A1").unwrap();
    {
        let (pair, aux) = one.pages.split_at_mut(2);
        let a = views::rows(&pair[0], &one.labels[0], rect);
        let b = views::rows(&pair[1], &one.labels[1], plan);
        aux[0][0].raw.push_str("9");
        let again = views::rows(&pair[0], &one.labels[0], rect);
        out.write(aux[0][0].raw.as_bytes());
        out.write(again[0].fields[0].as_bytes());
        out.write(a[0].fields[0].as_bytes());
        out.write(b[0].fields[0].as_bytes());
    }
    one.pages.clear();
}
"""
    main.write_text(preamble + probe)
    assert invoke("run", emit(root, "subtotal-twin"), "--engine", engine,
                  "--grant", "out") == "799778"
    main.write_text(preamble + probe.replace("one.names, 0, own", "one.names, 0, foreign"))
    invoke("check", main, reject=True)


def stage18():
    # Rebuild all members and edges from fresh identities after each edit.
    data = ("IMPORT,3\nA,=D1,,=F1,2,2\nB,8\nA,=D1+1\n"
            "BATCH,0,2\nPLAN!A1,A\nPLAN!B1,5\n")
    expected = "OK,0\nOK,1\n"
    for version, (action, origin, end) in enumerate([
            ("", "F1", 3), ("SET,1,D1,=E1\n", "E1", 3),
            ("DELETE,2,ROW,A2\n", "E1", 2), ("UNDO,3\n", "E1", 3),
            ("UNDO,4\n", "F1", 3)], 1):
        if action:
            expected += line("OK", version)
        data += action + line("SOURCES", f"A1:C{end}", "PLAN!A1:B1", "A")
        book = {"B1": ref("D1"), "D1": ref(origin), "E1": 2, "F1": 2,
                f"B{end}": ("+", ref("D1"), 1), "PLAN!B1": 5}
        graph, cache = fresh(book)
        queue = ["B1", f"B{end}", "PLAN!B1"]
        for addr in queue:
            expected += line("ROOT", addr.replace("B", "A"), addr)
        edges = 0
        for cell in queue:
            inputs = sorted(graph.get(cell, set()), key=pos)
            field = raw(book[cell], cell).replace("(D1 + 1)", "D1+1")
            expected += line("SOURCE", cell, *cache[cell], field, *inputs)
            edges += len(inputs)
            queue.extend(x for x in inputs if x not in queue)
        expected += line("SOURCES", version, len(queue), edges)
        data += "VERIFY\n"
        expected += line("OK", version)
    yield data, expected
    yield ("IMPORT,1\nA,=D1\nSET,0,PLAN!A1,A\nSOURCES,A1:C1,PLAN!A1:B1,X\n"
           "SOURCES,A1:C1,PLAN!A1:B1,A\n",
           "OK,0\nOK,1\nERR,SKU\nROOT,A1,B1\nROOT,PLAN!A1,PLAN!B1\n"
           "SOURCE,B1,N,0,=D1,D1\nSOURCE,PLAN!B1,B,,\nSOURCE,D1,B,,\nSOURCES,1,3,1\n")


def stage19():
    base = ("IMPORT,3\nA,8\nB,5\nC,2\nBATCH,0,4\nPLAN!A1,A\nPLAN!B1,5\nPLAN!A2,B\nPLAN!B2,7\n")
    rules = "RULE,A,3,MISMATCH\nRULE,B,1,MISMATCH,EXTRA\nRULE,C,0,MISSING\n"
    run = "EXCEPTIONS,A1:C3,PLAN!A1:B2\n"
    out = "ALLOW,A,MISMATCH\nBLOCK,B,MISMATCH\nALLOW,C,MISSING\n"
    answer = "OK,0\nOK,1\nRULES,1\nRULES,2\nRULES,3\n"
    data = base + rules + "RULES\n" + run*2 + "RULE,B,2,MISMATCH\n" + run
    both = out.replace("BLOCK", "ALLOW")
    answer += rules + out + "EXCEPTIONS,1,3\n" + out + "EXCEPTIONS,1,0\nRULES,3\n"
    answer += both + "EXCEPTIONS,0,1\n"
    data += "SET,1,B1,9\nRULE,C,-1,MISSING\nRULE,C,0,BAD\n" + run
    answer += "OK,2\nERR,TOLERANCE\nERR,CATEGORY\n" + both.replace("ALLOW,A", "BLOCK,A") + "EXCEPTIONS,1,1\n"
    yield data, answer
    yield (f"IMPORT,1\nA,{MIN}\nBATCH,0,2\nPLAN!A1,A\nPLAN!B1,1\nRULE,A,{MAX},MISMATCH\n"
           "EXCEPTIONS,A1:C1,PLAN!A1:B1\nSET,1,PLAN!B1,0\nEXCEPTIONS,A1:C1,PLAN!A1:B1\n"
           "SET,2,PLAN!B1,\nEXCEPTIONS,A1:C1,PLAN!A1:B1\n",
           "OK,0\nOK,1\nRULES,1\nERR,OVERFLOW\nOK,2\nERR,OVERFLOW\nOK,3\nBLOCK,A,MISMATCH\nEXCEPTIONS,1,1\n")


def restore_rules(ir, engine):
    rule = line("RULE", "A,2", 3, "MISMATCH", "MISSING")
    saved = execute(ir, engine, rule + "RULES\n")
    assert saved == "RULES,1\n" + rule
    data = saved.split("\n", 1)[1] + 'IMPORT,1\n"A,2",8\nSET,0,PLAN!A1,B\nEXCEPTIONS,A1:C1,PLAN!A1:B1\n'
    assert_equal('RULES,1\nOK,0\nOK,1\nALLOW,"A,2",MISSING\nBLOCK,B,EXTRA\nEXCEPTIONS,1,1\n',
                 execute(ir, engine, data))
    print(f"{engine} stored exception rule round trip")


def stage20():
    for rows in [
            [("z", MAX), ("a", None), ("b", 4), ("a", None), ("z", -MAX), ("z", -1)],
            [("z", MIN), ("a", MAX), ("a", 1), ("z", -1), ("a", -1)],
            [("a", -1), ("a", MAX), ("a", 1), ("c", MIN), ("c", MAX)],
            [("a", MAX), ("b", 1), ("a", 1), ("a", "text")],
            [("a", MAX), ("b", "text"), ("a", 1)],
            [("b", None)]]:
        data = line("IMPORT", len(rows)) + "".join(line(key, qty) for key, qty in rows)
        totals = {}
        for i, (key, qty) in enumerate(rows, 1):
            total, n, used = totals.get(key, (0, 0, 0))
            if isinstance(qty, str):
                expected = line("ERR", "CELL", f"B{i}")
                break
            total += qty or 0
            if not MIN <= total <= MAX:
                expected = line("ERR", "OVERFLOW", f"B{i}")
                break
            totals[key] = total, n+1, used+int(qty is not None)
        else:
            expected = "".join(line("SUBTOTAL", k, s if used else None, n, used, 0)
                               for k, (s, n, used) in sorted(totals.items()))
        area = f"A1:C{len(rows)}"
        yield data + line("SUBTOTAL", area) + line("PAIRED", area), "OK,0\n" + expected*2


def paired_summary(ir, engine):
    cases = list(stage20())
    assert_equal("".join(answer for _, answer in cases),
                 execute(ir, engine, "".join(data for data, _ in cases), width=2))
    print(f"{engine} SKU partitions at width 2 agree with serial")


def stage21():
    yield "IMPORT,1\n7\nLEDGER,absent.csv\nCSV,A1\nVERIFY\n", "OK,0\nERR,IO\n7\nOK,0\n"


def ledgers(ir, engine):
    def escape(text):
        return text.replace("\\", "\\\\").replace("\r", "\\r").replace("\n", "\\n")

    with tempfile.TemporaryDirectory(dir=TARGET) as folder:
        root = Path(folder)
        rows = [("猫,2", 3, 'a"b\r\nc'), ("A", -2, r"\n"), ("A", None, "")]
        rows += [(f"sku{i}", i, "") for i in range(126)]
        payload = b""
        offsets = ""
        for i, row in enumerate(rows, 1):
            before = len(payload)
            payload += (line(*row)[:-1] + ("\r\n" if i % 2 else "\n")).encode()
            offsets += line("OFFSET", i, before, len(payload))
        (root / "data.csv").write_bytes(payload)
        (root / "bad.csv").write_bytes(payload + b'last,3,"x')
        script = ("IMPORT,1\n7\nSET,0,PLAN!A1,=STOCK!A1\nLEDGER,bad.csv\nCSV,PLAN!A1\n"
                  "VERIFY\nLEDGER,data.csv\nDUMP,A1:C129\nCSV,PLAN!A1\nUNDO,0\nVERIFY\n")
        answer = "OK,0\nOK,1\n" + line("ERR", "LEDGER", len(payload)+9, "QUOTE") + "7\nOK,1\n"
        answer += offsets + "OK,0\n"
        for i, (k, n, note) in enumerate(csv.reader(io.StringIO(payload.decode(), newline="")), 1):
            answer += line(f"A{i}", "T", escape(k)) + line(f"B{i}", "N" if n else "B", n)
            answer += line(f"C{i}", "T" if note else "B", escape(note))
        answer += '""\nERR,NO_UNDO\nOK,0\n'
        assert_equal(answer, execute(ir, engine, script, root))
        good = b"x,,\n"*160
        (root / "max.csv").write_bytes(good)
        data = "LEDGER,max.csv\n"
        expected = "".join(line("OFFSET", i+1, 4*i, 4*i+4) for i in range(160)) + "OK,0\n"
        for i, (bad, code) in enumerate([(good+b"x,,", "LEDGER,640,HEIGHT"),
                                         (b'""z,,', "LEDGER,2,SEPARATOR"),
                                         (b"a,1,\nb,no,", "LEDGER,5,NUMBER"),
                                         (b"a,1,x,2", "LEDGER,6,WIDTH"),
                                         (b"x"*65537, "LEDGER_SIZE"), (b"\xff", "UTF8")]):
            (root / str(i)).write_bytes(bad)
            data += line("LEDGER", i) + "CSV,A160\n"
            expected += "ERR," + code + "\nx\n"
        assert_equal(expected, execute(ir, engine, data, root))
        print(f"{engine} 129 multiline ledger rows, 160/161 boundary, seven atomic refusals")


def stage22():
    review = "REVIEW,A1:C3,PLAN!A1:B2,E1:F2\n"
    start = ("IMPORT,3\nA,2\nB,3\nA,5\nBATCH,0,4\nPLAN!A1,B\nPLAN!B1,2\nPLAN!A2,A\nPLAN!B2,4\n")
    diff = "MISMATCH,A,7,4\nMISMATCH,B,3,2\n"
    query = "CSV,PLAN!A1:B2\nCSV,E1:F2\nVERIFY\n"
    old = "B,2\nA,4\n,\n,\n"
    new = "B,3\nA,7\nB,2\nA,4\n"
    data = start + review + "INSERT,1,ROW,A2\nACCEPT,2,A,B\n" + query + "UNDO,2\n" + review
    expected = "OK,0\nOK,1\n" + diff + "REVIEW,1\nOK,2\nERR,STALE\n" + old + "OK,2\nOK,3\n" + diff + "REVIEW,3\n"
    data += "ACCEPT,3,A,Z\n" + query + "ACCEPT,3,A,B\n" + query + "UNDO,4\n" + query + "REDO,5\n" + query
    expected += "ERR,SKU\n" + old + "OK,3\nOK,4\n" + new + "OK,4\nOK,5\n" + old + "OK,5\nOK,6\n" + new + "OK,6\n"
    yield data, expected
    yield (start + review + start + "ACCEPT,1,A\n" + query,
           "OK,0\nOK,1\n" + diff + "REVIEW,1\nOK,0\nOK,1\nERR,REVIEW\n" + old + "OK,1\n")
    yield (start + "SET,1,B3,=E1+5\n" + review + "ACCEPT,2,A,B\n" + query,
           "OK,0\nOK,1\nOK,2\n" + diff + "REVIEW,2\nERR,REFERENCED\n" + old + "OK,2\n")


def stage23():
    yield ("IMPORT,1\n4\nCHECKPOINT,0\nIMPORT,1\n5\nCHECKPOINT,0\nRESUME,0\nCSV,A1\n",
           "OK,0\nOK,0\nOK,0\nERR,STALE\nOK,0\n4\n")


def interactive(ir, engine, root):
    return subprocess.Popen([COMPILER, "run", ir, "--engine", engine, "--grant", "input",
                             "--grant", "out", "--grant", f"root={root}", "--grant", "threads=1"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0, start_new_session=True)


def stop_client(proc):
    import signal
    if proc.poll() is None:
        os.killpg(proc.pid, signal.SIGKILL)
    proc.wait(timeout=30)
    proc.stdin.close()
    proc.stdout.close()


def exchange(client, request, expected):
    import select
    import time
    client.stdin.write(request.encode())
    received = b""
    end = time.monotonic() + 120
    while len(received) < len(expected.encode()):
        assert select.select([client.stdout], [], [], max(0, end-time.monotonic()))[0], request
        part = os.read(client.stdout.fileno(), 8192)
        assert part, request
        received += part
        assert expected.encode().startswith(received), (expected, received)
    assert_equal(expected, received.decode())


def competing(ir, engine):
    import fcntl
    for overlap in (False, True):
        with tempfile.TemporaryDirectory(dir=TARGET) as folder:
            root = Path(folder)
            assert_equal("OK,0\nOK,0\n", execute(ir, engine, "IMPORT,1\n2,3,=A1+B1\nCHECKPOINT,0\n", root))
            client = interactive(ir, engine, root)
            try:
                mine = "STOCK!$A$1,=B1+7" if overlap else "B1,7"
                exchange(client, "RESUME,0\nSET,0," + mine + "\n", "OK,0\nOK,1\n")
                with (root / "session.lock").open() as guard:
                    fcntl.flock(guard, fcntl.LOCK_EX)
                    exchange(client, "CHECKPOINT,1\n", "ERR,BUSY\n")
                assert_equal("OK,0\nOK,1\nOK,1\n", execute(ir, engine,
                             "RESUME,0\nSET,0,A1,=B1*2\nCHECKPOINT,1\n", root))
                committed = (root / "session").read_bytes()
                assert_equal("OK,1\n6,3,9\nOK,1\n", execute(ir, engine, "RESUME,1\nCSV,A1:C1\nVERIFY\n", root))
                exchange(client, "CHECKPOINT,1\n", "ERR,STALE\n")
                if overlap:
                    exchange(client, "RETRY,1\nCSV,A1:C1\n",
                             "CONFLICT,A1,N,10,=B1+7,N,6,=B1*2\nERR,CONFLICT\n10,3,13\n")
                    assert (root / "session").read_bytes() == committed
                else:
                    exchange(client, "RETRY,1\nCSV,A1:C1\n", "OK,2\n14,7,21\n")
                client.stdin.close()
                assert client.wait(timeout=30) == 0 and client.stdout.read() == b""
            finally:
                stop_client(client)
            if overlap:
                assert_equal("OK,1\n6,3,9\n", execute(ir, engine, "RESUME,1\nCSV,A1:C1\n", root))
            else:
                assert_equal("OK,2\n14,7,21\nOK,3\n6,3,9\nOK,3\n", execute(
                    ir, engine, "RESUME,2\nCSV,A1:C1\nUNDO,2\nCSV,A1:C1\nVERIFY\n", root))
    print(f"{engine} two writers, locked and stale refusals, disjoint retry and aliased conflict")


def stage24():
    yield ("RECOVER\nIMPORT,1\n3\nSET,0,A1,5\nCHECKPOINT,1\nSET,1,A1,9\nRECOVER\nCSV,A1\nVERIFY\n",
           "ERR,IO\nOK,0\nOK,1\nOK,1\nOK,2\nOK,1\n5\nOK,1\n")


def lost_writes(point, old, new):
    """Model file data and directory durability independently.

    Start with a stable old session and no pending name. A file sync
    makes bytes durable, but only directory sync commits the new name.
    A private entry may survive on its own before the rename commits.
    """
    data = b"" if point < 1 else new
    durable = data if point >= 2 else b""
    for keep_bytes in (False, True):
        private = data if keep_bytes else durable
        for keep_names in (False, True):
            if point >= 4 or (point >= 3 and keep_names):
                yield private, None
            else:
                yield old, private if keep_names else None


def power(ir, engine):
    import fcntl
    import time

    # One scratch entry with a test barrier after each real syscall.
    folder = scratch("power")
    module = folder / "snapshot.vva"
    source = module.read_text()
    for point, event in enumerate([
            'let mut file = root.create_private("session.next").map_err(io)?;',
            "file.write_all(data.as_bytes()).map_err(io)?;",
            "file.sync().map_err(io)?;",
            'root.rename("session.next", "session").map_err(io)?;',
            'root.sync().map_err(|_| String::from("SYNC"))?;']):
        assert source.count(event) == 1
        pause = '''
    if root.open_regular("pointPOINT").is_ok() {
        let mut stop = root.open_append("barrier").map_err(io)?;
        let _ack = root.create_private("ready").map_err(io)?;
        stop.lock_wait().map_err(io)?;
    }'''.replace("POINT", str(point))
        source = source.replace(event, event + pause)
    module.write_text(source)
    probe = emit(folder, "power")
    start = ("IMPORT,2\n2\n3\nNAME,0,*,QTY,A1:A2\nSET,1,PLAN!A1,=SUM(@QTY)\n"
             "SET,2,A1,8\nUNDO,3\nCHECKPOINT,4\n")
    finish = "RESUME,4\nREDO,4\nSET,5,A1,9\nUNDO,6\nCHECKPOINT,7\n"

    def inspect(root, v):
        value, redone = (2, 8) if v == 4 else (8, 9)
        script = "RECOVER\nNAMES\n"
        expected = line("OK", v) + "BIND,*,QTY,A1:A2\n"
        for i, x in enumerate((value, redone, value)):
            if i:
                script += line("REDO" if i == 1 else "UNDO", v+i-1)
                expected += line("OK", v+i)
            script += "CSV,A1:A2\nCSV,PLAN!A1\nDEPS,PLAN!A1\nUSERS,A1\nUSERS,A2\nVERIFY\n"
            expected += line(x) + "3\n" + line(x+3) + "DEPS,A1,A2\nUSERS,PLAN!A1\nUSERS,PLAN!A1\n" + line("OK", v+i)
        assert_equal(expected, execute(ir, engine, script, root))

    with tempfile.TemporaryDirectory(dir=TARGET) as home:
        root = Path(home)
        session = root / "session"
        assert_equal("OK,0\nOK,1\nOK,2\nOK,3\nOK,4\nOK,4\n", execute(ir, engine, start, root))
        old = session.read_bytes()
        assert_equal("OK,4\nOK,5\nOK,6\nOK,7\nOK,7\n", execute(ir, engine, finish, root))
        new = session.read_bytes()
        assert old != new
        for point in range(5):
            session.write_bytes(old)
            toggle = root / f"point{point}"
            toggle.touch()
            with (root / "barrier").open("a") as barrier:
                fcntl.flock(barrier, fcntl.LOCK_EX)
                client = interactive(probe, engine, root)
                try:
                    client.stdin.write(finish.encode())
                    deadline = time.monotonic() + 120
                    while not (root / "ready").exists():
                        assert client.poll() is None and time.monotonic() < deadline, point
                        time.sleep(.05)
                finally:
                    stop_client(client)
            toggle.unlink()
            (root / "ready").unlink()
            pending = root / "session.next"
            assert pending.exists() == (point < 3)
            if point < 3:
                assert pending.read_bytes() == (b"" if point == 0 else new)
            assert session.read_bytes() == (old if point < 3 else new)
            inspect(root, 4 if point < 3 else 7)
            outcomes = set(lost_writes(point, old, new))
            assert {s for s, _ in outcomes} == ({old} if point < 3 else ({old, new} if point == 3 else {new}))
            for published, orphan in sorted(outcomes, key=lambda pair: (pair[0], pair[1] is None, pair[1])):
                with tempfile.TemporaryDirectory(dir=TARGET) as copy:
                    image = Path(copy)
                    (image / "session").write_bytes(published)
                    if orphan is not None:
                        (image / "session.next").write_bytes(orphan)
                    inspect(image, 4 if published == old else 7)
        session.write_bytes(new[:-1])
        assert_equal("OK,0\nERR,SESSION\n8\n", execute(ir, engine, "IMPORT,1\n8\nRECOVER\nCSV,A1\n", root))
        print(f"{engine} five interrupted saves and ten modeled disk images, damaged session rejected")


def stage25():
    yield ("IMPORT,1\nA,7\nSET,0,PLAN!A1,A\nCLOSE,session,A1:C1,PLAN!A1:B1\n"
           "SET,1,B1,text\nCLOSE,broken,A1:C1,PLAN!A1:B1\nVERIFY\n",
           "OK,0\nOK,1\nERR,DATASET\nOK,2\nERR,CELL,B1\nOK,2\n")


def closed(ir, engine):
    import sqlite3
    sql_ir = peer_ir()
    rows = [("bolt", 2, "first"), ("nut", 4, None), ("bolt", 3, "second"),
            ("cap", None, "unweighed"), ("bolt", -2, "return"),
            ("bolt", 1, "correction"), ("nut", 1, "late")]
    commands = (HERE / "fixtures/periods.txt").read_text()
    queries = [
        ("split-hash", "SELECT d.sku,d.qty,SUM(i.qty) AS total,COUNT(i.sku) AS seen "
         "FROM Declared d LEFT JOIN Inventory i ON d.sku=i.sku GROUP BY d.sku,d.qty ORDER BY d.sku"),
        ("nested", "SELECT i.sku,SUM(i.qty) AS total FROM Inventory i LEFT JOIN Declared d "
         "ON i.sku=d.sku WHERE d.sku IS NULL GROUP BY i.sku ORDER BY i.sku"),
        ("scan", "SELECT sku,actual,declared,reason FROM Differences ORDER BY sku")]
    with tempfile.TemporaryDirectory(dir=TARGET) as folder:
        root = Path(folder)
        got = execute(ir, engine, commands + "CLOSE,jan,A1:C7,PLAN!A1:B3\n", root)
        assert got == "OK,0\nOK,1\nOK,1\nOK,2\nOK,2\nOK,3\nOK,3\nERR,PUBLISH,17\n", got
        expected = []
        requests = ""
        for name, end in [("jan", 4), ("feb", 6), ("mar", 7)]:
            declarations = {"bolt": 4 if end == 7 else 5, "nut": 5, "pin": 1}
            actual = {}
            for sku, qty, _ in rows[:end]:
                actual.setdefault(sku, None)
                if qty is not None:
                    amount = (actual[sku] or 0) + qty
                    assert MIN <= amount <= MAX
                    actual[sku] = amount
            changes = []
            for key in sorted(actual.keys() | declarations.keys()):
                reason = ("EXTRA" if key not in actual else "MISSING" if key not in declarations
                          else "MISMATCH" if actual[key] != declarations[key] else None)
                if reason:
                    changes.append((key, actual.get(key), declarations.get(key), reason))
            db = sqlite3.connect(":memory:")
            try:
                for table, columns, values in [
                        ("Inventory", "sku,qty,note", rows[:end]),
                        ("Declared", "sku,qty", list(declarations.items())),
                        ("Differences", "sku,actual,declared,reason", changes)]:
                    db.execute(f"CREATE TABLE {table}({columns})")
                    params = ",".join("?" for _ in columns.split(","))
                    db.executemany(f"INSERT INTO {table} VALUES ({params})", values)
                    raw = "".join(line(*(r"\N" if v is None else v for v in row)) for row in values)
                    assert (root/name/(table+".csv")).read_bytes() == raw.encode()
                for mode, sql in queries:
                    requests += f"{name}\t{mode}\t{sql}\n"
                    result = list(db.execute(sql))
                    expected.append([["n" if v is None else ("i" if isinstance(v, int) else "t")+str(v)
                                      for v in row] for row in result])
            finally:
                db.close()
        for width in (1, 2):
            result = invoke("run", sql_ir, "--engine", engine, "--grant", "input",
                            "--grant", "out", "--grant", f"threads={width}",
                            "--grant", f"tables={root}", data=requests)
            frames = []
            active = None
            for record in result.splitlines():
                kind, *fields = record.split("\t")
                if kind == "C":
                    assert active is None
                    active = []
                elif kind == "R":
                    active.append(fields)
                else:
                    assert kind == "E" and active is not None, result
                    frames.append(active)
                    active = None
            assert active is None and frames == expected, (frames, expected)
        print(f"{engine} {PEER} 3 periods, 9 SQLite frames at both widths, immutable January")


def stage26():
    rows = [("A", 5, "", "one", ""), ("B", 3, "", "two", ""),
            ("A", -2, "", "r1", "one"), ("A", 7, "", "three", ""),
            ("A", -3, "", "r2", "one")]
    query = "REVERSALS,A1:E5\n"
    data = "IMPORT,5\n" + "".join(line(*row) for row in rows) + query
    ok = ("SUBTOTAL,A,7,4,4,0\nSUBTOTAL,B,3,1,1,0\n"
          "BALANCE,one,B1,0\nBALANCE,two,B2,3\nBALANCE,three,B4,7\n")
    expected = "OK,0\n" + ok
    for i, (addr, value, error) in enumerate([("B5", -4, "EXCESS,B5"), ("E5", "r1", "PRIOR,E5"),
                                             ("E3", "three", "PRIOR,E3"), ("A3", "B", "SKU,E3"),
                                             ("D5", "r1", "DUP,D5"), ("B5", 0, "SIGN,B5")]):
        data += line("SET", i*2, addr, value) + query + line("UNDO", i*2+1) + query
        expected += line("OK", i*2+1) + "ERR," + error + "\n" + line("OK", i*2+2) + ok
    yield data, expected
    yield (f"IMPORT,2\nA,{MAX},,x\nA,{MIN},,y,x\nREVERSALS,A1:E2\n", "OK,0\nERR,EXCESS,B2\n")


def reverse_control(ir, engine):
    rng = random.Random(SEED)
    balances = {}
    rows = []
    for i in range(36):
        live = [key for key, left in balances.items() if left]
        if not live or rng.randrange(3) == 0:
            n, target = rng.randrange(1, 100), ""
            balances[f"d{i}"] = n
        else:
            target = rng.choice(live)
            n = -rng.randrange(1, balances[target]+1)
            balances[target] += n
        rows.append(("A", n, "", f"d{i}", target))
    data = line("IMPORT", len(rows)) + "".join(line(*row) for row in rows) + line("REVERSALS", f"A1:E{len(rows)}")
    expected = "OK,0\n" + line("SUBTOTAL", "A", sum(balances.values()), len(rows), len(rows), 0)
    expected += "".join(line("BALANCE", k, f"B{int(k[1:])+1}", n) for k, n in balances.items())
    assert_equal(expected, execute(ir, engine, data))
    print(f"{engine} 36 deliveries and partial reversals")


def stage27():
    data = (HERE/"fixtures/months.txt").read_text()
    jan = {"A": ("EQUAL", 2, 2), "B": ("MISSING", None, None), "C": ("EXTRA", None, None)}
    feb = {"A": ("EQUAL", 4, 4), "C": ("MISSING", None, None), "D": ("EXTRA", None, None)}
    expected = "OK,0\n" + "".join(line("OK", i)*2 for i in range(1, 4))
    absent = ("ABSENT", None, None)
    for v, (a, b) in enumerate(((jan, feb), (feb, jan)), 1):
        expected += line("STEP", 202600+v, v, 202601+v, v+1)
        for sku in sorted(a.keys() | b.keys()):
            expected += line("ITEM", sku, *a.get(sku, absent), *b.get(sku, absent))
    yield data, expected + "FEED,202603,8\n"
    yield ("FEED,202501\nIMPORT,1\nA,5\nSET,0,PLAN!A1,A\nMONTH,202500,A1:C1,PLAN!A1:B1\n"
           "MONTH,202513,A1:C1,PLAN!A1:B1\nMONTH,202501,A1:C1,PLAN!A1:B1\n"
           "MONTH,202501,A1:C1,PLAN!A1:B1\nMONTH,202412,A1:C1,PLAN!A1:B1\nFEED,202501\n",
           "ERR,CURSOR\nOK,0\nOK,1\nERR,MONTH\nERR,MONTH\nOK,1\nERR,ORDER\nERR,ORDER\nFEED,202501,0\n")


def feed_control(ir, engine):
    data = "IMPORT,1\nA,0\nSET,0,PLAN!A1,A\n"
    answer = "OK,0\nOK,1\n"
    versions = {}
    rows = []
    for i, value in enumerate([1, 2, 4, 5, 6, 7, 8, -6, 9, MIN, MAX, 7, 3]):
        label = 202501+i if i < 12 else 202601
        if i == 12:
            data += "MONTH,202601,A1:C1,PLAN!A2:B2\nFEED,202501\n"
            answer += "ERR,CELL,PLAN!A2\n" + "".join(rows) + line("FEED", 202512, 11)
        data += line("SET", i+1, "B1", value) + line("MONTH", label, "A1:C1", "PLAN!A1:B1")
        answer += line("OK", i+2)*2
        if versions:
            previous = max(versions)
            rows.append(line("STEP", previous, i+1, label, i+2)
                        + line("ITEM", "A", "MISMATCH", versions[previous], "", "MISMATCH", value, ""))
        versions[label] = value
    data += "FEED,202501\nFEED,202502\nIMPORT,1\nA,3\nSET,0,PLAN!A1,A\nMONTH,202602,A1:C1,PLAN!A1:B1\nFEED,202601\n"
    answer += ("ERR,CURSOR\n" + "".join(rows[1:]) + "FEED,202601,11\nOK,0\nOK,1\nOK,1\n"
               "STEP,202601,14,202602,1\nFEED,202602,0\n")
    assert_equal(answer, execute(ir, engine, data))
    print(f"{engine} monthly cursor window, rejection, eviction, reload")


def stage28():
    # A recovered invalid lookup contributes a value. The same value on
    # the untaken path must not cause a search to appear in the trace.
    formula = "=IFERROR(IF(F1,LOOKUP(7,D1:E1,LAST),4),4)"
    trail = "TRAIL,A1:C1,G1:H1\n"
    first = "EQUAL,A,4,4\nDELIVERY,A1,B1,N,4\n"
    last = "DECLARED,G1,H1,N,4\n"
    yield ("IMPORT,1\n" + line("A", formula, "", "text", 4, 1, "A", 4)
           + trail + "SET,0,F1,0\n" + trail,
           "OK,0\n" + first + "SEARCH,7\nFAILED,#TYPE\n" + last + "TRAIL,0,1\nOK,1\n"
           + first + last + "TRAIL,1,1\n")
    yield ("IMPORT,1\nA,4\nCOMPAREFILE,none,A1:B1\nCSV,A1:B1\nVERIFY\n",
           "OK,0\nERR,IO\nA,4\nOK,0\n")


def check_file(ir, engine):
    with tempfile.TemporaryDirectory(dir=TARGET) as home:
        root = Path(home)
        rows = [("A" if i % 2 == 0 else "B", i-80, "") for i in range(160)]
        totals = {}
        for sku, qty, note in rows:
            totals[sku] = totals.get(sku, 0) + qty
            assert MIN <= totals[sku] <= MAX
        source = "".join(line(*row) for row in rows)
        (root/"full").write_bytes(source.encode())
        (root/"empty").touch()
        (root/"bad").write_bytes((source + "A,1,").encode())
        (root/"overflow").write_bytes((line("A", MAX, "") + "B,,\n"*127 + "A,1,").encode())
        data = (line("IMPORT", 2) + line("A", totals["A"]) + "B,123\nSET,0,B2,=B1+1\n"
                "COMPAREFILE,full,A1:B2\nCOMPAREFILE,empty,A1:B2\n"
                "COMPAREFILE,bad,A1:B2\nCOMPAREFILE,overflow,A1:B2\n"
                "CSV,A1:B2\nDEPS,B2\nVERIFY\nUNDO,1\nCSV,A1:B2\nVERIFY\n")
        partial = totals["A"]+1
        expected = ("OK,0\nOK,1\n" + line("MISMATCH", "B", totals["B"], partial)
                    + "RECONCILE,1,1\n" + line("EXTRA", "A", None, totals["A"])
                    + line("EXTRA", "B", None, partial) + "RECONCILE,0,2\n"
                    + line("ERR", "LEDGER", len(source.encode()), "HEIGHT")
                    + "ERR,OVERFLOW,B129\n" + line("A", totals["A"]) + line("B", partial)
                    + "DEPS,B1\nOK,1\nOK,2\n" + line("A", totals["A"]) + "B,123\nOK,2\n")
        assert_equal(expected, execute(ir, engine, data, root))
        print(f"{engine} external 320-cell ledger, empty file, row 161, overflow at row 129, live undo")


def restart_feed(ir, engine):
    with tempfile.TemporaryDirectory(dir=TARGET) as folder:
        root = Path(folder)
        data = (HERE / "fixtures/periods.txt").read_text().replace("CLOSE,", "ARCHIVE,")
        count = assert_equal("OK,0\nOK,1\nOK,1\nOK,2\nOK,2\nOK,3\nOK,3\n", execute(ir, engine, data, root))
        with (root/"jan/Inventory.csv").open() as source:
            assert list(csv.reader(source))[-1] == ["cap", r"\N", "unweighed"]
        request = "RESTORE,202601,jan,1,202602,feb,2,202603,mar,3\n"
        feed = ("STEP,202601,1,202602,2\nITEM,bolt,EQUAL,5,5,MISMATCH,4,5\n"
                "STEP,202602,2,202603,3\nITEM,bolt,MISMATCH,4,5,EQUAL,4,4\n"
                "ITEM,nut,MISMATCH,4,5,EQUAL,5,5\nFEED,202603,3\n")
        data = request + request.replace("feb,2", "feb,3") + "FEED,202601\n"
        count += assert_equal("OK,0\nERR,ARCHIVE\n" + feed, execute(ir, engine, data, root))
        for path in ["feb/Differences.csv", "mar/schema"]:
            original = (root/path).read_bytes()
            if path.endswith("csv"):
                (root/path).write_bytes((root/"jan/Differences.csv").read_bytes())
            else:
                (root/path).unlink()
            count += assert_equal("ERR,ARCHIVE\n", execute(ir, engine, request, root))
            (root/path).write_bytes(original)
        return count


def files_at(folder):
    return {file.name: file.read_bytes() for file in folder.iterdir()}


def opening(ir, engine):
    mutant = scratch("by-label")
    path = mutant / "carry.vva"
    test = "live.version == closed.version && a == b"
    assert path.read_text().count(test) == 1
    path.write_text(path.read_text().replace(test, "true"))
    wrong = emit(mutant, "by-label")
    initial, late = (HERE/"fixtures/carry.txt").read_text().split("SET,1,B3,-3\n")
    count = 0
    for candidate in (ir, wrong):
        with tempfile.TemporaryDirectory(dir=TARGET) as folder:
            root = Path(folder)
            count += assert_equal("OK,0\nOK,1\nOK,1\nOK,0\nA,3\nB,\n",
                                  execute(candidate, engine, initial+"CARRY,jan,1\nCSV,A1:B2\n", root))
            old = files_at(root/"jan")
            data = initial.split("ARCHIVE,")[0] + "SET,1,B3,-3\n"
            expected = "OK,0\nOK,1\nOK,2\nERR,STALE\nA,5\nB,\nA,-3\n"
            observed = execute(candidate, engine, data + late.split("ARCHIVE,")[0], root)
            if candidate == wrong:
                assert observed == "OK,0\nOK,1\nOK,2\nOK,0\nA,3\nB,\n,\n", observed
                assert observed != expected
                print("period-only mutant accepted stale carry, unchanged source passed")
            else:
                count += assert_equal(expected, observed)
                count += assert_equal("OK,0\nOK,1\nOK,2\nOK,2\nOK,0\nA,2\nB,\n",
                                      execute(ir, engine, data+"ARCHIVE,"+late.split("ARCHIVE,")[1], root))
                with (root/"late/Inventory.csv").open() as source:
                    amounts = [int(n) for sku, n, _ in csv.reader(source) if sku == "A"]
                    assert sum(amounts) == 2
            assert files_at(root/"jan") == old
    return count


def range_delta(ir, engine):
    data = (f"IMPORT,2\nA,{MIN}\nB,0\nNAME,0,*,QTY,B1:B2\nROWS,PLAN,QTY\n"
            f"VARIANCE,B1:B2,{MIN}\nVARIANCE,B1:B2,0\nVARIANCE,B2,-3\nPREVIEW,0,,5\n")
    return compare(ir, engine, [(data, f"OK,0\nOK,1\nSTOCK,{MIN}\nSTOCK,0\n"
                                       "VARIANCE,0\nERR,OVERFLOW\nVARIANCE,3\nSUM,2,5\n")])

GROUP_PEER = "394a50339cc6136dc472e6f3316dfa807c227b21"


def shared_groups(ir, engine):
    import sqlite3
    path = "examples/programs/rowquery"
    archive = subprocess.check_output(["git", "archive", GROUP_PEER, path, "LICENSE", "NOTICE"], timeout=30)
    with tempfile.TemporaryDirectory(dir=TARGET) as folder:
        subprocess.run(["tar", "-x", "-C", folder], input=archive, check=True, timeout=30)
        peer = Path(folder)/path
        shutil.copyfile(HERE/"groups.vva", peer/"groups.vva")
        assert (peer/"groups.vva").read_bytes() == (HERE/"groups.vva").read_bytes()
        shutil.copyfile(HERE/"peer/movements.vva", peer/"movements.vva")
        entry = peer/"movements.vva"
        count = 0
        for rows in [[], [("X", 8), ("B", -1), ("X", -4), ("B", 3), ("X", -2)]]:
            db = sqlite3.connect(":memory:")
            db.execute("create table moves(sku, qty)")
            db.executemany("insert into moves values (?,?)", rows)
            expected = ""
            keys = list(db.execute("select sku,sum(qty) from moves group by sku order by min(rowid)"))
            for key, total in keys:
                values = [n for k, n in rows if k == key]
                assert sum(values) == total
                expected += line(key, *values)
            db.close()
            expected += line("GROUPS", len(keys))
            data = "".join(line(*row) for row in rows)
            req = line("IMPORT", len(rows)) + data + ("MOVEMENTS,A1:C2,A3:C5\n" if rows else "MOVEMENTS\n")
            count += compare(ir, engine, [(req, "OK,0\n" + expected)])
            count += assert_equal(expected, invoke("run", entry, "--engine", engine,
                                                   "--grant", "input", "--grant", "out", data=data))
        return count


def period_rules(ir, engine):
    request = ("IMPORT,1\nA,-2,,A,1\nTOLERANCE,jan,2\nTOLERANCE,feb,3\n"
               "ASSESS,jan,A1:C1,D1:E1\nASSESS,feb,A1:C1,D1:E1\n"
               "TOLERANCE,jan,-1\nASSESS,jan,A1:C1,D1:E1\n")
    return compare(ir, engine, [(request, "OK,0\nPERIODS,1\nPERIODS,2\nBLOCKED,1\nBLOCKED,0\n"
                                          "ERR,TOLERANCE\nBLOCKED,1\n")])


def resume_cells(ir, engine):
    request = "CONTRIBUTIONS,A1:C3,PLAN!A1:B1,A\n"
    page = "B1,4\nB3,-1\nDECLARATION\nPLAN!B1,3\n"
    data = ("IMPORT,3\nA,4\nB,3\nA,-1\nBATCH,0,2\nPLAN!A1,A\nPLAN!B1,=STOCK!B1-1\n"
            + request + "BATCH,1,2\nB1,9\nB1,10\n" + request + "VERIFY\n")
    return compare(ir, engine, [(data, "OK,0\nOK,1\n" + page + "ERR,BATCH,2,DUP,B1\n" + page + "OK,1\n")])


def close_errors(ir, engine):
    with tempfile.TemporaryDirectory(dir=TARGET) as folder:
        root = Path(folder)
        (root/"bad").write_text("A,3,\nB,no,\n")
        (root/"ok").write_text("A,3,\nB,-1,\n")
        data = ("IMPORT,1\nA,7\nBATCH,0,2\nPLAN!B4,3\nPLAN!B5,=1/0\n"
                "BALANCES,bad,PLAN!B4:B5\nBALANCES,ok,PLAN!B4:B5\nCSV,B1\nVERIFY\n"
                "SET,1,PLAN!B5,-1\nBALANCES,ok,PLAN!B4:B5\n")
        return assert_equal("OK,0\nOK,1\nERR,STOCK,2,LEDGER,5,NUMBER\nERR,FORMULA,PLAN!B5,#DIV0\n"
                            "7\nOK,1\nOK,2\nBALANCES,2,2,2\n", execute(ir, engine, data, root))


def observe_workers(ir, root, request, answer):
    import select
    import time
    proc = subprocess.Popen([COMPILER, "run", ir, "--engine", "native", "--grant", "input",
                             "--grant", "out", "--grant", f"root={root}", "--grant", "threads=2"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0, start_new_session=True)
    try:
        exchange(proc, "IMPORT,2\n1,3,7\n2,4\n", "OK,0\n")
        parent = Path(f"/proc/{proc.pid}/task")
        children = (parent/str(proc.pid)/"children").read_text().split()
        paths = [Path(f"/proc/{pid}/task") for pid in children] or [parent]
        assert all(len(os.listdir(p)) == 1 for p in paths)
        seen = None
        for _ in range(8):
            count = 100
            data = request.encode()*count
            assert proc.stdin.write(data) == len(data)
            deadline = time.monotonic() + 30
            buf = b""
            while len(buf) < len(answer.encode())*count:
                assert time.monotonic() < deadline
                for p in paths:
                    tasks = os.listdir(p)
                    if len(tasks) > 1:
                        seen = (str(p), tasks)
                if select.select([proc.stdout], [], [], 0)[0]:
                    chunk = os.read(proc.stdout.fileno(), 65536)
                    assert chunk
                    buf += chunk
            assert_equal(answer*count, buf.decode())
            if seen:
                print("native RUNNING worker observed", seen, flush=True)
                return
        raise AssertionError("no second native task observed")
    finally:
        stop_client(proc)


def workers(ir, engine):
    request = "RUNNING,C1,A1:A2,B1:B2\n"
    def sequential(opening, columns):
        output = ""
        for key, values in zip("AB", columns):
            output += line("BASE", "C1", opening)
            for i in range(len(values)):
                n = opening + sum(values[:i+1])
                cell = key + str(i+1)
                if not MIN <= n <= MAX:
                    return line("ERR", "OVERFLOW", cell)
                output += line("ADD", cell, n)
        return output
    data = expected = ""
    for opening, a, b in [(7, [1, 2], [3, 4]), (MAX, [0, 1], [1, 2]), (MIN, [4, -4], [0, -1])]:
        data += "IMPORT,2\n" + line(a[0], b[0], opening) + line(a[1], b[1]) + request
        expected += "OK,0\n" + sequential(opening, [a, b])
    count = 0
    with tempfile.TemporaryDirectory(dir=TARGET) as folder:
        for width in (1, 2):
            count += assert_equal(expected, execute(ir, engine, data, folder, width))
        if engine == "native":
            observe_workers(ir, folder, request, sequential(7, [[1, 2], [3, 4]]))
    root = scratch("overlap")
    path = root/"workers.vva"
    old = path.read_text()
    path.write_text(old.replace("running(sheet, split, right)", "running(sheet, split, left)"))
    refuse(root, path, "running(sheet, split, left)", "E_BORROW", "borrow")
    return count


def refuse(root, path, anchor, code, reason):
    source = path.read_text()
    assert source.count(anchor) == 1
    lineno = source[:source.index(anchor)].count("\n") + 1
    p = subprocess.run([COMPILER, "check", root/"main.vva"], capture_output=True, timeout=240)
    error = p.stderr.decode()
    assert p.returncode and any(f"{path}:{lineno}:" in s and code in s and reason in s
                                for s in error.splitlines()), error
    print(error.splitlines()[0], flush=True)


def seal(ir, engine):
    data = ("IMPORT,1\nA,=D1*2,,3,A,6\nARCHIVE,apr,A1:C1,E1:F1\n"
            "SET,0,D1,5\nCARRY,apr,0\nCSV,B1\nARCHIVE,amended,A1:C1,E1:F1\n"
            "CARRY,amended,1\nCSV,B1\n")
    count = compare(ir, engine, [(data, "OK,0\nOK,0\nOK,1\nERR,STALE\n10\nOK,1\nOK,0\n10\n")])
    root = scratch("foreign-balance")
    path = root/"export.vva"
    original = path.read_text()
    for code, anchor in [
        ('let mut balance = balance; balance.period = period.to_string();', "balance.period ="),
        ('let balance = crate::carry::Balance { period: period.to_string(), version: 1, rows: Vec::new() };',
         "let balance = crate::carry::Balance")]:
        path.write_text(original.replace("    balance.materialize(period, version)", "    "+code+"\n    balance.materialize(period, version)"))
        refuse(root, path, anchor, "E_SEAL", "Balance")
    return count


def contracts(ir, engine):
    count = compare(ir, engine, [("IMPORT,1\nA,7,,A,7\nRECONCILE,A1:C1,D1:E1\n"
                                  "RECONCILE,A1:C1,D1:D1\n", "OK,0\nRECONCILE,1,0\nERR,SHAPE\n")])
    with tempfile.TemporaryDirectory(dir=TARGET) as folder:
        root = Path(folder)
        main = root/"main.vva"
        module = root/"counts.vva"
        original = (HERE/"counts.vva").read_text()
        module.write_text(original)
        twin = ("mod counts;\npub fn main() {\n    let n = counts::unmatched(3, 3);\n"
                "    assert!(n == 0);\n    assert!(counts::unmatched(3, 1) == 2);\n"
                "    assert!(counts::unmatched(0, 0) == 0);\n}\n")
        main.write_text(twin)
        assert invoke("run", main, "--engine", engine) == ""
        main.write_text(twin.replace("unmatched(3, 3)", "unmatched(3, 4)"))
        refuse(root, main, "unmatched(3, 4)", "E_CONTRACT", "precondition")
        main.write_text(twin)
        module.write_text(original.replace("    rows - reconciled\n",
                                          "    if reconciled == 1 { rows - 2 } else { rows - reconciled }\n"))
        trap = subprocess.run([COMPILER, "run", main, "--engine", engine],
                              capture_output=True, timeout=240)
        assert trap.returncode == 1 and not trap.stdout
        assert f"{module}:2: R0010 postcondition failed" in trap.stderr.decode().splitlines(), trap.stderr
        print(trap.stderr.decode().strip())
    return count


def allocations(ir, engine):
    data = "IMPORT,1\n9,8,7\n"
    expected = "OK,0\n"
    prior = [9, 8, 7]
    for k, total in enumerate([5, -5, -1, 0, MAX, MIN]):
        v = k*3
        q, r = divmod(abs(total), 3)
        shares = [(q + (i < r)) * (-1 if total < 0 else 1) for i in range(3)]
        assert sum(shares) == total
        data += line("ALLOCATE", v, total, "A1:C1") + "CSV,A1:C1\n"
        data += line("UNDO", v+1) + "CSV,A1:C1\n" + line("REDO", v+2) + "CSV,A1:C1\n"
        expected += line("OK", v+1) + line(*shares) + line("OK", v+2) + line(*prior)
        expected += line("OK", v+3) + line(*shares)
        prior = shares
    data += "CHECKPOINT,18\nRESUME,18\nCSV,A1:C1\n"
    expected += "OK,18\nOK,18\n" + line(*prior)
    return compare(ir, engine, [(data, expected)])


def interrupt_selection(ir, engine):
    start = ("IMPORT,2\nA,7\nB,8\nSET,0,PLAN!A1,A\nARCHIVE,jan,A1:C2,PLAN!A1:B1\n"
             "PREPARE,jan,1\nSELECT,jan,1\n")
    fix = ("BATCH,1,2\nB1,9\nB2,6\nARCHIVE,late,A1:C2,PLAN!A1:B1\nPREPARE,late,2\n")
    initial = "OK,0\n" + "OK,1\n"*4
    count = 0
    for selected in (False, True):
        with tempfile.TemporaryDirectory(dir=TARGET) as folder:
            root = Path(folder)
            client = interactive(ir, engine, root)
            try:
                exchange(client, start + fix, initial + "OK,2\n"*3)
                old = (root/".opening").read_bytes()
                new = (root/".pending").read_bytes()
                if selected:
                    exchange(client, "SELECT,late,2\n", "OK,2\n")
            finally:
                stop_client(client)
            assert client.returncode < 0
            expected = new if selected else old
            assert (root/".opening").read_bytes() == expected
            for image, tag, values in [(old, "OPENING,jan,1", [7, 8]), (new, "OPENING,late,2", [9, 6])]:
                header, workbook, *records = image.decode().splitlines()
                assert header == tag
                body = "".join(row+"\n" for row in records)
                assert workbook == f"WORKBOOK,1,4,{zlib.adler32(body.encode())}"
                assert list(csv.reader(records)) == [["A1", "'A"], ["B1", str(values[0])],
                                                    ["A2", "'B"], ["B2", str(values[1])]]
            answer = "OPENING,late,2\nOK,0\nA,9\nB,6\n" if selected else "OPENING,jan,1\nOK,0\nA,7\nB,8\n"
            script = "OPENING\nCSV,A1:B2\n"
            count += assert_equal(answer*2, execute(ir, engine, script*2, root))
            # A separately injected mixed revision must preserve the live workbook.
            (root/".opening").write_bytes(new.split(b"\n", 1)[0]+b"\n"+old.split(b"\n", 1)[1])
            count += assert_equal("OK,0\nERR,IMAGE\n99\n", execute(ir, engine, "IMPORT,1\n99\nOPENING\nCSV,A1\n", root))
    print("two interrupted selections and mixed-revision injection")
    return count


def origins(ir, engine):
    import sqlite3

    with tempfile.TemporaryDirectory(dir=TARGET) as folder:
        root = Path(folder)
        rows = [('z,1', -7), (r"\N", None), ("A", 0), ('z,1', 3)]
        data = "IMPORT,4\n" + "".join(line(*row) for row in rows)
        data += ("SET,0,PLAN!A1,extra\nARCHIVE,jan,A1:C4,PLAN!A1:B1\n"
                 "SELECT,jan,1\nPREPARE,jan,1\nSELECT,jan,1\n")
        count = assert_equal("OK,0\nOK,1\nOK,1\nERR,STALE\nOK,1\nOK,1\n",
                             execute(ir, engine, data, root))
        with (root/"jan/Inventory.csv").open() as source:
            actual = [(sku, None if n == r"\N" else int(n)) for sku, n, _ in csv.reader(source)]
        assert actual == rows
        db = sqlite3.connect(":memory:")
        try:
            db.execute("CREATE TABLE stock(sku TEXT, qty INTEGER)")
            db.executemany("INSERT INTO stock VALUES (?,?)", actual)
            totals = list(db.execute("SELECT sku, SUM(qty) FROM stock GROUP BY sku ORDER BY sku"))
        finally:
            db.close()
        out = "".join(line("ORIGIN", "jan", 1, f"B{i}", *row) for i, row in enumerate(totals, 1))
        data = ("IMPORT,1\n99\nSET,0,A1,88\nORIGIN,jan,2\nORIGIN,feb,1\n"
                "ORIGIN,jan,1\nCSV,A1\nUNDO,1\nCSV,A1\n")
        expected = "OK,0\nOK,1\nERR,STALE\nERR,STALE\n" + out + "88\nOK,2\n99\n"
        return count + assert_equal(expected, execute(ir, engine, data, root))


# Case IDs are the original generator name and one-based yield number.
# Freeze the old population independently of the generators' current lengths.
GENERATORS = [
    (1, first, 13), (2, second, 3), (3, third, 4), (4, fourth, 18), (4, limits, 2),
    (5, fifth, 4), (6, sixth, 3), (7, seventh, 2), (8, eighth, 2), (9, ninth, 1),
    (10, tenth, 1), (11, eleventh, 2), (12, twelfth, 2), (13, thirteenth, 2),
    (14, fourteenth, 4), (15, fifteenth, 3), (16, stage16, 2), (17, stage17, 2),
    (18, stage18, 2), (19, stage19, 2), (20, stage20, 6), (21, stage21, 1),
    (22, stage22, 3), (23, stage23, 1), (24, stage24, 1), (25, stage25, 1),
    (26, stage26, 2), (27, stage27, 2), (28, stage28, 2),
]
SAMPLE = ("first:03", "first:11", "first:04")


def sample():
    return [("IMPORT,1\n=1+2*3-8/4/2,= - -2,=CLAMP(501)\nCSV,A1:C1\n", "OK,0\n6,2,100\n"),
            (f"IMPORT,1\n{','*52}\n", "ERR,WIDTH\n"),
            ("IMPORT,1\n=1+\n", "ERR,PARSE,A1,3\n")]


def account(expected, completed):
    assert len(completed) == len(set(completed)), "duplicate ID"
    assert expected == set(completed), (expected - set(completed), set(completed) - expected)


def inventory(stages):
    cases = {f"{gen.__name__}:{n:02}" for stage, gen, size in GENERATORS
             if stage in stages for n in range(1, size + 1)}
    return cases | {fn.__name__ for stage, fn in CONTROLS if stage in stages}


def selection(ir, engine):
    old = inventory(range(1, 29))
    assert len(old) == 93 + 19
    expected = ("selection restart_feed opening range_delta shared_groups period_rules "
                "resume_cells close_errors workers seal contracts allocations interrupt_selection origins").split()
    assert [(n, fn.__name__) for n, fn in CONTROLS if n >= 29] == list(enumerate(expected, 29))
    assert inventory(range(1, LAST + 1)) == old | set(expected)
    before = list(first())
    assert sample() == [before[i-1] for i in (3, 11, 4)]
    try:
        account(set(SAMPLE), SAMPLE[:-1])
    except AssertionError as exc:
        assert exc.args[0] == ({"first:04"}, set())
    else:
        raise AssertionError("missed omission")
    for n in range(1, LAST + 1):
        assert inventory(range(1, n+1)) == inventory(range(1, n)) | inventory([n])
    print("inventory and deliberate omission checked")


CONTROLS = [
    (1, brand), (2, mutation), (4, history_runs), (6, movement), (8, named_brand),
    (9, recovery), (10, peer_export), (12, paired_width), (16, adjacency),
    (17, subtotal_brand), (19, restore_rules), (20, paired_summary), (21, ledgers),
    (23, competing), (24, power), (25, closed), (26, reverse_control),
    (27, feed_control), (28, check_file), (29, selection),
    (30, restart_feed),
    (31, opening),
    (32, range_delta),
    (33, shared_groups),
    (34, period_rules),
    (35, resume_cells),
    (36, close_errors),
    (37, workers),
    (38, seal),
    (39, contracts),
    (40, allocations),
    (41, interrupt_selection),
    (42, origins),
]
LAST = 42


def batches(stages, focused):
    if focused and 1 not in stages:
        yield list(zip(SAMPLE, sample()))
    for stage, gen, size in GENERATORS:
        if stage not in stages:
            continue
        items = [(f"{gen.__name__}:{i:02}", case) for i, case in enumerate(gen(), 1)]
        width = 5 if stage <= 3 else size if gen in (
            fourth, sixth, seventh, eighth, eleventh, twelfth, thirteenth, fourteenth,
            fifteenth, stage16, stage18, stage20, stage22, stage26) else 1
        for start in range(0, len(items), width):
            yield items[start:start+width]


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("engine", choices=("interpreter", "native"))
    mode = cli.add_mutually_exclusive_group(required=True)
    for flag in ("--stage", "--through"):
        mode.add_argument(flag, type=int, choices=range(1, LAST + 1))
    args = cli.parse_args()
    if not __debug__:
        cli.error("the checker requires Python assertions")
    stages = [args.stage] if args.stage else range(1, args.through + 1)
    scope = f"{args.engine} stage {args.stage}" if args.stage else f"{args.engine} through {args.through}"
    expected = inventory(stages) | set(SAMPLE)
    completed = []
    count = 0
    try:
        TARGET.mkdir(exist_ok=True, parents=True)
        ir = emit(HERE, "recalc")
        for batch in batches(stages, args.stage):
            count += compare(ir, args.engine, [pair for _, pair in batch])
            completed.extend(key for key, _ in batch)
        for stage, fn in CONTROLS:
            if stage in stages:
                if fn in (brand, named_brand):
                    fn(args.engine)
                else:
                    count += fn(ir, args.engine) or 0
                completed.append(fn.__name__)
        account(expected, completed)
        assert count > 0
    except Exception as exc:
        print(f"FAILED {scope}, {len(completed)}/{len(expected)} IDs, {count} records, "
              f"pending {sorted(expected - set(completed))}, {type(exc).__name__} {str(exc)[:500]!r}", flush=True)
        raise
    print(f"PASS {scope}, {len(completed)}/{len(expected)} IDs, {count} counted records, complete")


if __name__ == "__main__":
    main()
