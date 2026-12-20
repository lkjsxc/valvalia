"""Reproduce the scoped census and run the interval experiment from the repo root."""
import hashlib
import itertools
import operator
import os
import re
import subprocess
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

HERE = Path("formal/interval")
COMPILER = Path(os.getenv("VALVALIA_COMPILER", "target/valvalia"))
LEAN = os.getenv("LEAN", "lean")
JOBS = int(os.getenv("VALVALIA_INTERVAL_JOBS", "2"))
MAX = 2**64 - 1
OPS = {'"+"': ("add", operator.add), '"-"': ("sub", operator.sub), '"*"': ("mul", operator.mul)}


def invoke(*args, data=None, trap=None):
    p = subprocess.run(args, input=data, capture_output=True)
    if trap is not None:
        expected = (1, b"", f"{trap}: R0001 integer overflow\n".encode())
        if (p.returncode, p.stdout, p.stderr) != expected:
            raise RuntimeError(f"expected {expected}, got {p}")
    elif p.returncode or p.stderr:
        raise RuntimeError(f"{args}: {p.stdout!r} {p.stderr!r}")
    return p.stdout


@dataclass
class Body:
    source: str
    raw: str
    arity: int
    code: list
    result: int

    def sites(self):
        return sum(op in OPS for op, *_ in self.code)


def decode(source, raw, arity):
    """Select one-definition bodies for the census and the untrusted producer.
    Lean rechecks liveness from the row text; this projection is not its input."""
    live = set(range(arity))
    code = []
    rows = raw.splitlines()[1:-1]
    n = 0
    while rows and re.fullmatch(r'local "[^" ]+" 7 (let|mut)', rows[0]):
        n += 1
        rows.pop(0)
    for i, row in enumerate(rows):
        if not re.match(r"^@\d+:\d+ ", row):
            return None
        match row.split()[1:]:
            case ["int", d, literal]:
                rhs = ("lit", int(literal) & MAX)
            case ["read", d, mode, a] if mode in ("copy", "move"):
                if int(a) not in live:
                    return None
                if mode == "move":
                    live.remove(int(a))
                rhs = ("read", int(a))
            case ["assign", a, d] if int(a) in live:
                live.remove(int(a))
                rhs = ("read", int(a))
            case ["binary", d, op, a, b] if op in OPS:
                if a == b or not {int(a), int(b)} <= live:
                    return None
                live.difference_update([int(a), int(b)])
                rhs = (op, int(a), int(b))
            case ["drop", a] if int(a) in live:
                live.remove(int(a))
                continue
            case ["return", a] if i == len(rows) - 1 and live == {int(a)} and n == arity + len(code):
                return Body(source, raw, arity, code, int(a))
            case _:
                return None
        if int(d) != arity + len(code):
            return None
        live.add(int(d))
        code.append(rhs)
    return None


def bodies(text, counts):
    lines = text.splitlines()
    if lines[0] != "valvalia-ir 1" or [s for s in lines if s.startswith("type ")][7] != 'type "u64" int 64 unsigned':
        raise ValueError("unexpected IR or type table")
    for m in re.finditer(r'^fn "[^"]+" (\d+) 7\n(?:.*\n)*?endfn$', text, re.M):
        counts["returns_u64"] += 1
        body = decode(lines[1], m[0], int(m[1]))
        if body:
            yield body
            continue
        # First exclusion only, with signature and local types taking priority.
        local_types = [row.split()[-2] for row in m[0].splitlines() if row.startswith("local ")]
        if any(t != "7" for t in local_types[:int(m[1])]):
            counts["non_u64_parameter"] += 1
        elif any(t != "7" for t in local_types):
            counts["non_u64_local"] += 1
        elif re.search(r"^(requires|ensures) ", m[0], re.M):
            counts["contract"] += 1
        elif re.search(r' binary [0-9]+ "(<<|>>)" ', m[0]):
            counts["shift"] += 1
        elif " call " in m[0]:
            counts["call"] += 1
        else:
            counts["other"] += 1


def census(tmp, directory):
    files = subprocess.check_output(["git", "ls-files", f"{directory}/*.vva"]).decode().splitlines()
    roots = [f for f in files if re.search(rb"->\s*u64\b", Path(f).read_bytes())]

    def emit(item):
        i, path = item
        dst = tmp / f"{directory}{i}.vvair"
        p = subprocess.run([COMPILER, "ir", path, "--no-store", "-o", dst], capture_output=True)
        if p.returncode == 1 and re.search(rb": E_(?!IO)\w+ ", p.stderr):
            return None
        p.check_returncode()
        return dst.read_text()

    counts = Counter(files=len(files), candidates=len(roots))
    found = []
    with ThreadPoolExecutor(JOBS) as pool:
        for text in pool.map(emit, enumerate(roots)):
            if text is not None:
                counts["emitted"] += 1
                found.extend(bodies(text, counts))
    counts.update(eligible=len(found), sites=sum(b.sites() for b in found))
    print(directory, "census", dict(counts), flush=True)
    for b in found:
        print(b.source, b.raw.splitlines()[0], flush=True)
    return found


def fixtures(tmp):
    # Distinct near-limit and small boxes. Keep the two arithmetic sites on
    # separate source lines so a trap at the wrong instruction cannot pass.
    rows, boxes = [], []
    for i, (pair, k) in enumerate(itertools.product(["++", "--", "*-", "+*", "-*"], range(2, 6))):
        y = (2, 7 + k)
        x = {"++": (0, MAX - y[1] - k), "--": (y[1] + k, MAX),
             "*-": (k, MAX // y[1]), "+*": (0, MAX // k - y[1]),
             "-*": (y[1], MAX // k + y[0])}[pair]
        rows.append(f"fn case{i}(x: u64, y: u64) -> u64 {{\n    let t = x {pair[0]} y;\n    t {pair[1]} {k}\n}}\n")
        boxes.append([x, y])
    src = tmp / "cases.vva"
    src.write_text("".join(rows))
    ir = tmp / "cases.vvair"
    invoke(COMPILER, "ir", src, "-o", ir, "--no-store")
    text = ir.read_text()
    cases = list(bodies(text, Counter()))
    if len(cases) != 20 or any(not b.raw.startswith(f'fn "case{i}" ') or b.sites() != 2
                               for i, b in enumerate(cases)):
        raise ValueError("unexpected emitted arithmetic bodies")
    return text.split('\nfn "', 1)[0].splitlines(), list(zip(cases, boxes, strict=True))


def derive(b, box, allow_trap=False):
    # Untrusted producer uses Cartesian products with unbounded Python ints.
    proof = box.copy()
    for op, a, *rest in b.code:
        if op == "read":
            span = proof[a]
        elif op == "lit":
            span = (a, a)
        else:
            values = [OPS[op][1](x, y) for x, y in itertools.product(proof[a], proof[rest[0]])]
            span = min(values), max(values)
            if allow_trap and not (0 <= span[0] <= span[1] <= MAX):
                span = (0, MAX)
        proof.append(span)
    return proof


def exercise(tmp, header, b, values, expected=None, trap=None):
    # The IR driver bypasses source-level direct-call diagnostics. Its callee
    # is the same checked function, with exactly the rows sent to check.vva.
    n = len(values)
    driver = ['fn "driver" 0 7'] + ['local "$" 7 let'] * (n + 1)
    for i, v in enumerate(values):
        driver.append(f"@1:1 int {i} {v if v < 2**63 else v - 2**64}")
    driver += [f"@1:1 call {n} 0" + "".join(f" {i}" for i in range(n)), f"@1:1 return {n}", "endfn"]
    ir = tmp / "corner.vvair"
    ir.write_text("\n".join([header[0], b.source, *header[2:], b.raw, *driver]) + "\n")
    for engine in ("native", "interpreter"):
        out = invoke(COMPILER, "run", ir, "--entry", "driver", "--engine", engine, "--no-store", trap=trap)
        if trap is None and out != f"{expected}\n".encode():
            raise ValueError((engine, b.raw, values, out, expected))
    return ir


def term(b, proof):
    return "\n".join([*(f"bound {l} {h}" for l, h in proof), b.raw])


def lean_call(text):
    """Transcribe the exact term text sent to check.vva, row by row, without
    checking liveness. Slots.decode in Lean decides lifetimes and projection."""
    lines = text.splitlines()
    bounds = [tuple(int(x) for x in line.split()[1:]) for line in lines if line.startswith("bound ")]
    arity = int(next(line for line in lines if line.startswith("fn ")).split()[2])
    declared = sum(line.startswith("local ") for line in lines)
    rows = []
    for line in lines:
        if not line.startswith("@"):
            continue
        match line.split()[1:]:
            case ["int", d, n]:
                rows.append(f".int {d} {int(n) & MAX}")
            case ["read", d, "copy", a]:
                rows.append(f".copy {d} {a}")
            case ["read", d, "move", a]:
                rows.append(f".move {d} {a}")
            case ["assign", a, d]:
                rows.append(f".assign {a} {d}")
            case ["binary", d, op, a, b] if op in OPS:
                rows.append(f".bin {d} .{OPS[op][0]} {a} {b}")
            case ["drop", a]:
                rows.append(f".drop {a}")
            case ["return", a]:
                rows.append(f".ret {a}")
            case _:
                raise ValueError(line)
    proof = ", ".join(f"({lo}, {hi})" for lo, hi in bounds)
    return f"acceptRows {arity} {declared} [{', '.join(rows)}] [{proof}]"


THEOREMS = ["accept_sound", "exec_project", "acceptRows_sound", "second_use_refused",
            "acceptRows_second_use", "case0_projection", "case0_accepted",
            "case0_move_then_drop_refused", "case0_same_operand_refused",
            "case0_dead_return_refused", "case0_move_then_drop_faults", "case0_exec"]


def audit(tmp, terms, expected):
    os.environ.update(LEAN_PATH=str(tmp), LEAN=LEAN)
    for module in ("Interval", "Slots"):
        invoke(LEAN, "-DwarningAsError=true", "-o", tmp / f"{module}.olean", HERE / f"{module}.lean")
    (tmp / "imports").write_text("Interval\nSlots\n")
    (tmp / "names").write_text("".join(f"Interval.{name}\n" for name in THEOREMS))
    print(invoke("sh", "formal/check-axioms.sh", tmp / "imports", tmp / "names", tmp / "audit").decode().strip())
    src = tmp / "Verdicts.lean"
    src.write_text("import Slots\nopen Interval\n" + "".join(f"#eval if {call} then 1 else 0\n" for call in terms))
    if invoke(LEAN, "-DwarningAsError=true", src) != expected:
        raise ValueError("Lean verdict mismatch")


def verify_sites(ir, body, status="residual"):
    report = invoke(COMPILER, "residual", ir, "--entry", "driver", "--no-store").decode()
    rows = [line for line in body.raw.splitlines() if line.startswith("@")]
    expected = []
    for i, line in enumerate(rows):
        if " binary " in line:
            loc = line.split()[0][1:].replace(":", "\t")
            expected.append(f'site\t0\t{i}\tchecked-arithmetic\t{status}\t0\t{loc}\t{body.source[7:]}')
    if [r for r in report.splitlines() if r.startswith("site\t")] != expected:
        raise ValueError(report)


def verdicts(tmp, terms, expected):
    ir = tmp / "check.vvair"
    invoke(COMPILER, "ir", HERE / "check.vva", "-o", ir, "--no-store")

    def run(engine, batch):
        data = ("\n\n".join(batch) + "\n").encode()
        return invoke(COMPILER, "run", ir, "--no-store", "--engine", engine,
                      "--grant", "input", "--grant", "output", data=data)

    for engine in ("native", "interpreter"):
        batches = [terms[i:i+16] for i in range(0, len(terms), 16)]
        with ThreadPoolExecutor(JOBS) as pool:
            actual = b"".join(pool.map(lambda batch: run(engine, batch), batches))
        if actual != expected:
            raise ValueError((engine, "verdict mismatch", actual, expected))
        print(engine, len(terms), "verdicts", flush=True)


def replay(tmp, found):
    header, cases = fixtures(tmp)
    terms, calls, expected, modeled = [], [], bytearray(), bytearray()

    def add(text, ok, lean=True):
        terms.append(text)
        expected.extend(b"1\n" if ok else b"0\n")
        if lean:
            calls.append(lean_call(text))
            modeled.extend(b"1\n" if ok else b"0\n")

    edge, = bodies((HERE / "edge.vvair").read_text(), Counter())
    corners = 0
    for b, box in cases + [(b, [(0, MAX)] * b.arity) for b in [*found, edge]]:
        proof = derive(b, box)
        add(term(b, proof), True)
        for values in itertools.product(*box):
            point = derive(b, [(v, v) for v in values])[b.result]
            lo, hi = proof[b.result]
            if not lo <= point[0] == point[1] <= hi:
                raise ValueError((b, proof, point))
            ir = exercise(tmp, header, b, values, expected=point[0])
            corners += 1
        # The residual report bounds checked u64 operands: x * 0 is [0, 0] and
        # 0 + u64::MAX cannot overflow, so only the edge control is discharged.
        verify_sites(ir, b, "discharged" if b is edge else "residual")

    for i, (b, box) in enumerate(cases):
        proof = derive(b, box)
        # Tighten one endpoint on each of two copies, the first binary,
        # its assignment and the final result. Each edited box stays inhabited.
        for slot in [2, 3, 4, 5, b.result]:
            lo, hi = proof[slot]
            if lo >= hi:
                raise ValueError((b, slot))
            for bad in [(lo + 1, hi), (lo, hi - 1)]:
                changed = proof.copy()
                changed[slot] = bad
                add(term(b, changed), False)

        # Move one input endpoint past the exact arithmetic threshold.
        # Recompute descendants, giving any overflowing step the full u64
        # interval so an earlier stale copy cannot explain the rejection.
        (lo, hi), y = box
        x = (lo - 1, hi) if 4 <= i < 8 else (lo, hi + 1)
        add(term(b, derive(b, [x, y], allow_trap=True)), False)
        corner = (x[0] if 4 <= i < 8 else x[1], y[0] if i >= 16 else y[1])
        line = 4 * i + (2 if 8 <= i < 12 else 3)
        exercise(tmp, header, b, corner, trap=f"{tmp}/cases.vva:{line}")
    if len(set(terms)) != len(terms) or len(terms) != 241 + len(found) or corners != 87:
        raise ValueError("incomplete or duplicate proof inventory")
    print(corners, "accepted corners and 20 located trap corners per engine", flush=True)

    # Structural controls. The move makes the final `drop 0` a second use after
    # consumption. The last two edit the local table and framing, which the
    # Lean rows do not model, so only valvalia decides them.
    b, box = cases[0]
    good = term(b, derive(b, box))
    for old, new, lean in [('read 2 copy 0', 'read 2 move 0', True), ('binary 4 "+" 2 3', 'binary 4 "+" 2 2', True),
                           ('bound 2 9', 'bound 10 9', True), ('return 8', 'return 5', True),
                           ('local "x" 7 let', 'local "x" 4 let', False), ('endfn', 'endfn\n@1:1 return 8', False)]:
        if old not in good:
            raise ValueError(old)
        add(good.replace(old, new, 1), False, lean)
    if len(calls) != 249:
        raise ValueError("incomplete Lean inventory")
    audit(tmp, calls, bytes(modeled))
    verdicts(tmp, terms, bytes(expected))
    return len(terms)


def main():
    print("compiler", hashlib.sha256(COMPILER.read_bytes()).hexdigest(), flush=True)
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target") as directory:
        tmp = Path(directory)
        found = census(tmp, "tests") + census(tmp, "examples")
        if len(found) != 4 or sum(b.sites() for b in found):
            raise ValueError("review changed census")
        count = replay(tmp, found)
    print(f"complete: {count}/251 verdicts per engine, 249 Lean comparisons, 20 generated functions, 40 sites")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"failed before completion of 251 verdicts per engine: {exc}")
        raise
