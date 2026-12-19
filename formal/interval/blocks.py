"""Measure checked arithmetic inside basic blocks of the interval corpus.

Run from the repository root after building target/valvalia. This is a
measurement only: neither check.vva nor the compiler consults it.
"""
import hashlib
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

COMPILER = Path(os.getenv("VALVALIA_COMPILER", "target/valvalia"))
JOBS = int(os.getenv("VALVALIA_INTERVAL_JOBS", "2"))
OUT = Path(os.getenv("VALVALIA_BLOCKS_DIR", "target/interval-blocks"))
CONTROL = {"if", "else", "end", "loop", "break", "continue", "break-to", "continue-to", "return", "trap"}
DEFINES = {"unit", "int", "float", "text", "read", "borrow", "slice-borrow", "view-range", "array",
           "struct", "variant", "unary", "binary", "call", "bind", "invoke", "dyn-bind", "dyn-call",
           "tag", "tag-test", "tag-test-place", "intrinsic"}
CHECKED = {'"+"', '"-"', '"*"'}
TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|\S+')
FN = re.compile(r'^fn ("(?:[^"\\]|\\.)*") (\d+) (\d+)(.*)\n((?:.*\n)*?)endfn$', re.M)
# Leaf rules the measurement tries one at a time. None is in check.vva.
RULES = ("let-literal", "cast-narrow", "and-literal", "rem-literal", "shr-literal")


def emit(item):
    """Same screen and command as replay.py's census."""
    i, directory, path = item
    dst = OUT / "ir" / f"{directory}{i}.vvair"
    p = subprocess.run([COMPILER, "ir", path, "--no-store", "-o", dst], capture_output=True)
    if p.returncode == 1 and re.search(rb": E_(?!IO)\w+ ", p.stderr):
        return None
    p.check_returncode()
    return path, dst


class Program:
    def __init__(self, root, path):
        self.root, self.path = root, path
        text = path.read_text()
        lines = text.splitlines()
        if lines[0] != "valvalia-ir 1":
            raise ValueError(path)
        self.sources = [json_unquote(t) for t in re.findall(r'^source ("(?:[^"\\]|\\.)*")$', text, re.M)]
        self.types = []
        for row in (s for s in lines if s.startswith("type ")):
            f = TOKEN.findall(row)
            self.types.append((json_unquote(f[1]), f[2], f[3:]))
        if self.types[7] != ("u64", "int", ["64", "unsigned"]):
            raise ValueError("unexpected type table")
        self.functions = [Function(self, i, m) for i, m in enumerate(FN.finditer(text))]

    def int_type(self, t):
        name, kind, rest = self.types[t]
        if kind == "int":
            return int(rest[0]), rest[1] == "signed"
        if kind == "bool":
            return 1, False
        return None


def json_unquote(s):
    return s[1:-1].encode().decode("unicode_escape")


class Function:
    def __init__(self, program, index, m):
        self.program, self.index = program, index
        self.name = json_unquote(m[1])
        self.params, self.result = int(m[2]), int(m[3])
        self.plain = m[4] == ""
        file = re.search(r"\bfile (\d+)", m[4])
        self.source = program.sources[int(file[1]) if file else 0]
        self.digest = hashlib.sha256(m[0].encode()).hexdigest()
        self.locals = []
        self.rows = []
        for line in m[5].splitlines():
            if line.startswith("local "):
                f = TOKEN.findall(line)
                self.locals.append((int(f[2]), f[3]))
            elif line.startswith("@"):
                self.rows.append(TOKEN.findall(line))
        self.blocks = []
        current = []
        for i, row in enumerate(self.rows):
            if row[1] in CONTROL:
                if current:
                    self.blocks.append(current)
                current = []
            else:
                current.append(i)
        if current:
            self.blocks.append(current)
        self.block_of = {i: b for b, block in enumerate(self.blocks) for i in block}
        self.definers = defaultdict(list)
        # Writes through an exclusive loan define no whole local; such locals stay opaque.
        self.mut_borrowed = set()
        for row in self.rows:
            if row[1] in ("borrow", "slice-borrow") and row[3] == "mut":
                self.mut_borrowed.add(int(row[4]))
            elif row[1] == "view-range" and row[3] == "mut":
                self.mut_borrowed.add(int(row[7]))
        for i, row in enumerate(self.rows):
            d = defined(row)
            if d is not None:
                self.definers[d].append(i)

    def ltype(self, local):
        return self.locals[local][0]


def defined(row):
    """Whole local initialized by a row, if any."""
    op, args = row[1], row[2:]
    if op == "assign":
        return int(args[1]) if len(args) == 2 else None
    if op == "tag-test-place" or op in DEFINES:
        return int(args[0])
    return None


def checked_site(fn, row):
    """Residual class checked-arithmetic: integer + - * and integer unary -."""
    if row[1] == "binary" and row[3] in CHECKED:
        return fn.program.int_type(fn.ltype(int(row[2]))) is not None
    if row[1] == "unary" and row[3] == '"-"':
        return fn.program.int_type(fn.ltype(int(row[2]))) is not None
    return False


def other_site(fn, row):
    if row[1] != "binary" or fn.program.int_type(fn.ltype(int(row[2]))) is None:
        return None
    return {'"/"': "division-remainder", '"%"': "division-remainder",
            '"<<"': "shift", '">>"': "shift"}.get(row[3])


def full(bits, signed):
    return (-(1 << (bits - 1)), (1 << (bits - 1)) - 1) if signed else (0, (1 << bits) - 1)


def literal(fn, i):
    row = fn.rows[i]
    bits, signed = fn.program.int_type(fn.ltype(int(row[2])))
    v = int(row[3]) & ((1 << bits) - 1)
    if signed and v >> (bits - 1):
        v -= 1 << bits
    return v


class Slice:
    """Backward slice of one site inside its basic block. Leaves outside the
    check.vva row fragment get an interval from their type, or from one rule."""

    def __init__(self, fn, site):
        self.fn, self.site = fn, site
        self.block = fn.block_of[site]
        self.rows, self.leaves, self.types = [], [], set()

    def last_def(self, local, before):
        for i in reversed([i for i in self.fn.definers[local] if i < before]):
            return i if self.fn.block_of.get(i) == self.block else None
        return None

    def value(self, local, before, rules, bounds):
        fn = self.fn
        self.types.add(fn.ltype(local))
        t = fn.program.int_type(fn.ltype(local))
        if t is None:
            raise ValueError("non-integer operand")
        rng = full(*t)
        if local in fn.mut_borrowed:
            return self.leaf(("borrowed", local, None), rng, bounds)
        i = self.last_def(local, before)
        if i is None:
            leaf = ("entry", local, None)
            if "let-literal" in rules:
                v = self.let_literal(local)
                if v is not None:
                    return (v, v)
            return self.leaf(leaf, rng, bounds)
        row = fn.rows[i]
        op, args = row[1], row[2:]
        self.rows.append(i)
        if op == "int":
            v = literal(fn, i)
            return (v, v)
        if op == "read" and len(args) == 3:
            return self.value(int(args[2]), i, rules, bounds)
        if op == "assign":
            return self.value(int(args[0]), i, rules, bounds)
        if op == "binary" and args[1] in CHECKED:
            x = self.value(int(args[2]), i, rules, bounds)
            y = self.value(int(args[3]), i, rules, bounds)
            lo, hi = apply(args[1], x, y)
            return (max(lo, rng[0]), min(hi, rng[1]))  # normal edge of a checked operation
        kind = op if op not in ("intrinsic", "binary", "unary", "read") else (
            f"{op}:{args[1].strip(chr(34))}" if op != "read" else "read-projection")
        leaf = (kind, local, i)
        r = self.rule(i, rules, rng)
        if r is not None:
            return r
        return self.leaf(leaf, rng, bounds)

    def leaf(self, leaf, rng, bounds):
        self.leaves.append(leaf)
        return bounds.get(leaf, rng)

    def let_literal(self, local):
        fn = self.fn
        if fn.locals[local][1] != "let" or local < fn.params or len(fn.definers[local]) != 1:
            return None
        i = fn.definers[local][0]
        if fn.rows[i][1] == "int":
            return literal(fn, i)
        if fn.rows[i][1] == "assign":
            j = self.fn_def_before(int(fn.rows[i][2]), i)
            if j is not None and fn.rows[j][1] == "int" and fn.block_of.get(j) == fn.block_of.get(i):
                return literal(fn, j)
        return None

    def fn_def_before(self, local, before):
        ds = [i for i in self.fn.definers[local] if i < before]
        return ds[-1] if ds else None

    def rule(self, i, rules, rng):
        fn = self.fn
        row = fn.rows[i]
        op, args = row[1], row[2:]
        dst = fn.program.int_type(fn.ltype(int(args[0])))
        if dst is None or dst[1]:
            return None
        if "cast-narrow" in rules and op == "intrinsic" and args[1] == '"cast"':
            src = fn.program.int_type(fn.ltype(int(args[2])))
            if src and not src[1] and src[0] <= dst[0]:
                return (0, (1 << src[0]) - 1)
        if op == "binary" and args[1] in ('"&"', '"%"', '">>"'):
            j = self.fn_def_before(int(args[3]), i)
            if j is None or fn.rows[j][1] != "int" or fn.block_of.get(j) != fn.block_of.get(i):
                return None
            c = literal(fn, j)
            if "and-literal" in rules and args[1] == '"&"':
                return (0, c)
            if "rem-literal" in rules and args[1] == '"%"' and c > 0:
                return (0, c - 1)
            if "shr-literal" in rules and args[1] == '">>"' and c < dst[0]:
                return (0, rng[1] >> c)
        return None


def apply(op, x, y):
    if op == '"+"':
        return (x[0] + y[0], x[1] + y[1])
    if op == '"-"':
        return (x[0] - y[1], x[1] - y[0])
    corners = [a * b for a in x for b in y]
    return (min(corners), max(corners))


def evaluate(fn, site, rules=(), bounds=None):
    row = fn.rows[site]
    s = Slice(fn, site)
    t = fn.program.int_type(fn.ltype(int(row[2])))
    rng = full(*t)
    if row[1] == "unary":
        x = s.value(int(row[4]), site, rules, bounds or {})
        lo, hi = -x[1], -x[0]
    else:
        x = s.value(int(row[4]), site, rules, bounds or {})
        y = s.value(int(row[5]), site, rules, bounds or {})
        lo, hi = apply(row[3], x, y)
    return s, rng[0] <= lo and hi <= rng[1]


def needed_bound(fn, site, leaf, rng):
    """Widest unsigned box [lo, hi] for one leaf that proves the site."""
    def safe(box):
        return evaluate(fn, site, (), {leaf: box})[1]
    lo, hi = rng
    if rng[0] < 0:
        return None
    if safe((lo, lo)):
        a, b = lo, hi
        while a < b:
            m = (a + b + 1) // 2
            a, b = (m, b) if safe((lo, m)) else (a, m - 1)
        if a < hi:
            return ("<=", a)
    if safe((hi, hi)):
        a, b = lo, hi
        while a < b:
            m = (a + b) // 2
            a, b = (a, m) if safe((m, hi)) else (m + 1, b)
        return (">=", a)
    return None


COMPARE = {'"<"': "<", '"<="': "<=", '">"': ">", '">="': ">=", '"=="': "==", '"!="': "!="}
NEGATE = {"<": ">=", "<=": ">", ">": "<=", ">=": "<", "==": "!=", "!=": "=="}
FLIP = {"<": ">", "<=": ">=", ">": "<", ">=": "<=", "==": "==", "!=": "!="}
TERMINATORS = {"break", "continue", "break-to", "continue-to", "return", "trap"}


def opener(fn, r):
    """Matching if/loop of the else or end at row r, and the else at its depth."""
    depth, other = 0, None
    for k in range(r - 1, -1, -1):
        op = fn.rows[k][1]
        if op == "end":
            depth += 1
        elif op in ("if", "loop"):
            if depth == 0:
                return k, other
            depth -= 1
        elif op == "else" and depth == 0:
            other = k
    return None, None


def falls(fn, first, last):
    """False only when a terminator at the arm's own nesting level ends it."""
    depth = 0
    for k in range(first, last):
        op = fn.rows[k][1]
        if op in ("if", "loop"):
            depth += 1
        elif op == "end":
            depth -= 1
        elif op in TERMINATORS and depth == 0:
            return False
    return True


def edge(fn, b):
    """The branch row and its truth on the block's sole incoming edge, if any."""
    start = fn.blocks[b][0]
    if start == 0:
        return None
    prev = fn.rows[start - 1]
    if prev[1] == "if":
        return start - 1, True
    if prev[1] == "else":
        k, _ = opener(fn, start - 1)
        return (k, False) if k is not None and fn.rows[k][1] == "if" else None
    if prev[1] == "end":
        k, other = opener(fn, start - 1)
        if k is None or fn.rows[k][1] != "if":
            return None
        then_live = falls(fn, k + 1, other if other is not None else start - 1)
        else_live = falls(fn, other + 1, start - 1) if other is not None else True
        if then_live != else_live:
            return k, then_live
    return None


def edge_fact(s, local):
    """Interval for a block-entry local from the guard on the sole incoming edge.
    The guard operands must be copied in the block that ends with the branch,
    and nothing may write the local after that copy."""
    fn = s.fn
    if local in fn.mut_borrowed:
        return None
    e = edge(fn, s.block)
    if e is None:
        return None
    k, truth = e
    cond = s.fn_def_before(int(fn.rows[k][2]), k)
    if cond is None or fn.block_of.get(cond) != fn.block_of.get(k - 1):
        return None
    row = fn.rows[cond]
    if row[1] == "unary" and row[3] == '"!"':
        truth = not truth
        cond = s.fn_def_before(int(row[4]), cond)
        if cond is None or fn.block_of.get(cond) != fn.block_of.get(k - 1):
            return None
        row = fn.rows[cond]
    if row[1] != "binary" or row[3] not in COMPARE:
        return None
    rel = COMPARE[row[3]] if truth else NEGATE[COMPARE[row[3]]]

    def operand(x):
        i = s.fn_def_before(x, cond)
        if i is None or fn.block_of.get(i) != fn.block_of.get(cond):
            return None
        r = fn.rows[i]
        if r[1] == "int":
            return ("value", (literal(fn, i),) * 2, i)
        if r[1] == "read" and len(r) == 5 and r[3] == "copy":
            v = s.let_literal(int(r[4]))
            rng = full(*fn.program.int_type(fn.ltype(int(r[4]))))
            return ("local", int(r[4]), i, (v, v) if v is not None else rng)
        return None
    a, c = operand(int(row[4])), operand(int(row[5]))
    if a and a[0] == "local" and a[1] == local:
        other = c
    elif c and c[0] == "local" and c[1] == local:
        other, rel = a, FLIP[rel]
        a = c
    else:
        return None
    if other is None:
        other = ("value", full(*fn.program.int_type(fn.ltype(int(row[5] if a is not c else row[4])))), None)
    kb = other[1] if other[0] == "value" else other[3]
    if any(i > a[2] and i < fn.blocks[s.block][0] for i in fn.definers[local]):
        return None
    lo, hi = full(*fn.program.int_type(fn.ltype(local)))
    if rel == "<":
        hi = min(hi, kb[1] - 1)
    elif rel == "<=":
        hi = min(hi, kb[1])
    elif rel == ">":
        lo = max(lo, kb[0] + 1)
    elif rel == ">=":
        lo = max(lo, kb[0])
    elif rel == "==":
        lo, hi = max(lo, kb[0]), min(hi, kb[1])
    elif rel == "!=" and kb == (lo, lo):
        lo += 1
    elif rel == "!=" and kb == (hi, hi):
        hi -= 1
    return (lo, hi) if lo <= hi else None


def residual(fn):
    p = subprocess.run([COMPILER, "residual", fn.program.path, "--entry", fn.name, "--no-store"],
                       capture_output=True, check=True)
    sites = {}
    for line in p.stdout.decode().splitlines():
        f = line.split("\t")
        if f[0] == "site" and int(f[1]) == fn.index and f[3] in ("checked-arithmetic", "division-remainder", "shift"):
            sites[(int(f[2]), f[3])] = f[4]
    return sites


def main():
    (OUT / "ir").mkdir(parents=True, exist_ok=True)
    items = []
    for directory in ("tests", "examples"):
        files = subprocess.check_output(["git", "ls-files", f"{directory}/*.vva"]).decode().splitlines()
        roots = [f for f in files if re.search(rb"->\s*u64\b", Path(f).read_bytes())]
        print(f"{directory}: files {len(files)} candidates {len(roots)}")
        items += [(i, directory, r) for i, r in enumerate(roots)]
    with ThreadPoolExecutor(JOBS) as pool:
        emitted = [e for e in pool.map(emit, items) if e]
    programs = [Program(root, path) for root, path in emitted]
    print(f"emitted roots {len(programs)}")

    # Populations. U: every u64-result instance, per root as in replay.py.
    # C: corpus functions outside library/, deduplicated by source and body.
    # L: library functions, first body per name.
    pops = {"U": [], "C": [], "L": []}
    seen_c, seen_l = set(), set()
    for prog in programs:
        for fn in prog.functions:
            if fn.result == 7 and fn.plain:
                pops["U"].append(fn)
            if fn.source.startswith("library/"):
                if fn.name not in seen_l:
                    seen_l.add(fn.name)
                    pops["L"].append(fn)
            elif (fn.source, fn.name, fn.digest) not in seen_c:
                seen_c.add((fn.source, fn.name, fn.digest))
                pops["C"].append(fn)
    every = {id(fn): fn for fns in pops.values() for fn in fns}
    with ThreadPoolExecutor(JOBS) as pool:
        reports = dict(zip(every, pool.map(residual, every.values())))

    tsv = open(OUT / "sites.tsv", "w")
    tsv.write("pop\tsource\tfunction\tsite\tline\tblock\tblock_rows\ttypes\tdisposition\tleaves\t"
              "trivial\trule\tedge_fact\tbound\n")
    examples = defaultdict(list)
    for pop, fns in pops.items():
        c = Counter()
        disp = Counter()
        cover = Counter()
        per_block = defaultdict(list)
        for fn in fns:
            c["functions"] += 1
            larger = len(fn.blocks) > 1
            c["larger"] += larger
            rep = reports[id(fn)]
            mine = {}
            for i, row in enumerate(fn.rows):
                if checked_site(fn, row):
                    mine[(i, "checked-arithmetic")] = None
                elif other_site(fn, row):
                    mine[(i, other_site(fn, row))] = None
            if set(mine) != set(rep):
                raise ValueError(f"site inventory mismatch in {fn.name}: {sorted(set(mine) ^ set(rep))}")
            arith_blocks = {fn.block_of[i] for (i, k) in rep if k == "checked-arithmetic"}
            c["blocks"] += len(fn.blocks)
            c["arith_blocks"] += len(arith_blocks)
            if larger:
                c["larger_arith_blocks"] += len(arith_blocks)
            for (i, kind), d in sorted(rep.items()):
                c[f"{kind}:{d}"] += 1
                if kind != "checked-arithmetic" or not larger:
                    continue
                row = fn.rows[i]
                s, trivial = evaluate(fn, i)
                tname = ",".join(sorted(fn.program.types[t][0] for t in s.types))
                key = "u64" if s.types == {7} else ("unsigned" if all(
                    not fn.program.int_type(t)[1] for t in s.types) else "signed")
                rule = next((r for r in RULES if not trivial and evaluate(fn, i, (r,))[1]), "")
                bound = ""
                leaves = sorted(set(s.leaves), key=str)
                facts = {l: f for l in leaves if l[0] == "entry" for f in [edge_fact(s, l[1])] if f}
                fact = ""
                if not trivial and not rule and facts and evaluate(fn, i, (), facts)[1]:
                    fact = ";".join(f"{l[1]}:[{f[0]},{f[1]}]" for l, f in facts.items())
                if not trivial and not rule and not fact and len(leaves) == 1 and key != "signed":
                    t = fn.program.int_type(fn.ltype(leaves[0][1]))
                    nb = needed_bound(fn, i, leaves[0], full(*t))
                    if nb:
                        bound = f"{leaves[0][0]}:{leaves[0][1]}{nb[0]}{nb[1]}"
                outcome = ("trivial" if trivial else f"rule:{rule}" if rule else
                           "edge-fact" if fact else "one-bound" if bound else "other")
                per_block[(fn.source, fn.name, fn.digest, fn.block_of[i])].append((outcome, key, d))
                disp[(d, key, outcome)] += 1
                cover[(d, outcome)] += 1
                line = row[0][1:].split(":")[0]
                tsv.write(f"{pop}\t{fn.source}\t{fn.name}\t{i}\t{line}\t{fn.block_of[i]}\t"
                          f"{len(fn.blocks[fn.block_of[i]])}\t{tname}\t{d}\t"
                          f"{';'.join(f'{k}:{l}' for k, l, _ in leaves)}\t{int(trivial)}\t{rule}\t{fact}\t{bound}\n")
                if d == "residual" and outcome != "other":
                    examples[(pop, outcome)].append((fn.source, line, fn.name[:60], i, fact or bound or rule))
        print(f"\npopulation {pop}: " + " ".join(f"{k}={v}" for k, v in sorted(c.items())))
        for k, v in sorted(cover.items()):
            print(f"  larger-function checked-arithmetic {k[0]} {k[1]}: {v}")
        for k, v in sorted(disp.items()):
            print(f"    {k[0]} {k[1]} {k[2]}: {v}")
        local = ("trivial", "edge-fact") + tuple(f"rule:{r}" for r in RULES)
        b = Counter()
        for sites in per_block.values():
            b["blocks"] += 1
            b["all_discharged"] += all(d == "discharged" for _, _, d in sites)
            if all(o in local for o, _, _ in sites):
                b["all_block_local"] += 1
                b["all_block_local_u64"] += all(k == "u64" for _, k, _ in sites)
                b["all_block_local_with_residual"] += any(d == "residual" for _, _, d in sites)
        print("  larger-function blocks with checked arithmetic: " + " ".join(f"{k}={v}" for k, v in sorted(b.items())))
    tsv.close()
    print("\nresidual sites in larger functions that one leaf rule or one bound would prove:")
    for (pop, outcome), rows in sorted(examples.items()):
        print(f"  {pop} {outcome}: {len(rows)}")
        for r in rows[:6]:
            print("    " + " ".join(str(x) for x in r))
    print(f"\nsites written to {OUT / 'sites.tsv'}")
    expected = 43
    status = "complete" if len(programs) == expected else f"partial: {len(programs)} of {expected} roots emitted"
    print(f"record: census roots expected {expected}, emitted {len(programs)}; populations "
          + " ".join(f"{k}={len(v)}" for k, v in pops.items())
          + f"; every function's site inventory matched residual; {status}")


if __name__ == "__main__":
    sys.exit(main())
