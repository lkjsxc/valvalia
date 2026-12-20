"""Test check.vva on u64 shifts and bitwise OR from the repository root.

check.vva models only checked +, - and *. This harness records every term
with <<, >> or | as unsupported, expects check.vva to refuse it on both
engines, and pairs constant-count cases with accepted multiplication twins.
Both engines run all-u64 bodies at their corners and must match Python.
The candidate interval rules below are untrusted test oracles. Neither Lean
nor the compiler consults them.
"""
import itertools
import os
import random
import re
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

from replay import COMPILER, HERE, MAX, invoke

ARITH = {'"+"', '"-"', '"*"'}
BITS = {'"<<"', '">>"', '"|"'}
# Override only to run a mutant of the checker through this harness.
CHECKER = Path(os.getenv("VALVALIA_INTERVAL_CHECKER", HERE / "check.vva"))
CORPUS = Path("tests/conformance/pass/native_u32_selection.vva")
TERMS = 72
ROTATIONS = ["rotate_right64", "rotate_left64", "rotate_edge64", "reference64"]


def step(op, a, b):
    """Checked u64 semantics. None is the R0001 trap."""
    if op in ('"<<"', '">>"'):
        if b > 63:
            return None
        return (a << b) & MAX if op == '"<<"' else a >> b
    if op == '"|"':
        return a | b
    v = {'"+"': a + b, '"-"': a - b, '"*"': a * b}[op]
    return v if 0 <= v <= MAX else None


def span(op, x, y):
    """Candidate sound interval of op over boxes x and y, or None when a trap is possible."""
    if op in ARITH:
        corners = [step(op, a, b) for a, b in itertools.product(x, y)]
        return None if None in corners else (min(corners), max(corners))
    if op != '"|"' and y[1] > 63:
        return None
    if op == '">>"':
        return x[0] >> y[1], x[1] >> y[0]
    if op == '"<<"':
        # A lost high bit wraps, so endpoint images are not monotone.
        return (x[0] << y[0], x[1] << y[1]) if x[1] << y[1] <= MAX else (0, MAX)
    top = max(x[1], y[1])
    return max(x[0], y[0]), min(MAX, x[1] + y[1], (1 << top.bit_length()) - 1)


def naive(op, x, y):
    """Plausible unsound rules: endpoint images that ignore wrapping and bit carries."""
    if op == '"<<"':
        images = [(x[0] << y[0]) & MAX, (x[1] << y[1]) & MAX]
        return min(images), max(images)
    if op == '">>"':
        return x[0] >> y[0], x[1] >> y[1]
    if op == '"|"':
        return x[0] | y[0], x[1] | y[1]
    return span(op, x, y)


def oracle_controls():
    # Exhaustive values in small boxes near zero, a power of two and u64::MAX.
    rng = random.Random(1219)
    count = 0
    for op in sorted(BITS):
        for _ in range(300):
            base = rng.choice([0, 2**32 - 40, 2**63 - 40, MAX - 80])
            lo = base + rng.randrange(40)
            x = (lo, min(MAX, lo + rng.randrange(40)))
            if op == '"|"':
                lo = base + rng.randrange(40)
                y = (lo, min(MAX, lo + rng.randrange(40)))
            else:
                lo = rng.randrange(64)
                y = (lo, min(63, lo + rng.randrange(8)))
            lo, hi = span(op, x, y)
            for a, b in itertools.product(range(x[0], x[1] + 1), range(y[0], y[1] + 1)):
                if not lo <= step(op, a, b) <= hi:
                    raise ValueError(("unsound oracle", op, x, y, a, b))
            count += 1
    return count


class Body:
    def __init__(self, name, source, raw, arity, code, rows):
        self.name, self.source, self.raw, self.arity = name, source, raw, arity
        self.code, self.rows = code, rows

    def unsupported(self):
        return [(op, loc) for op, a, b, loc in self.code if op in BITS]


def decode(source, raw):
    head = raw.splitlines()[0].split()
    name, arity = head[1].strip('"'), int(head[2])
    rows = raw.splitlines()[1:-1]
    if any(r.startswith("local ") and r.split()[-2] != "7" for r in rows):
        return None
    rows = [r for r in rows if not r.startswith("local ")]
    code = []
    for r in rows:
        match r.split():
            case [_, "int", _, _] | [_, "read", _, "copy" | "move", _] | [_, "assign", _, _]:
                pass
            case [loc, "binary", d, op, a, b] if op in ARITH | BITS:
                code.append((op, int(a), int(b), loc[1:]))
            case [loc, "drop", _] | [loc, "return", _]:
                pass
            case _:
                return None
    return Body(name, source, raw, arity, code, rows)


def bodies(text):
    lines = text.splitlines()
    if lines[0] != "valvalia-ir 1" or [s for s in lines if s.startswith("type ")][7] != 'type "u64" int 64 unsigned':
        raise ValueError("unexpected IR or type table")
    source = re.fullmatch(r'source "([^"]+)"', lines[1])[1]
    found = {}
    for m in re.finditer(r'^fn "[^"]+" \d+ 7\n(?:.*\n)*?endfn$', text, re.M):
        b = decode(source, m[0])
        if b:
            found[b.name] = b
    return text.split('\nfn "', 1)[0].splitlines(), found


def evaluate(b, values):
    """Return (value, location of first trap)."""
    env = dict(enumerate(values))
    for r in b.rows:
        f = r.split()
        if f[1] == "int":
            env[int(f[2])] = int(f[3]) & MAX
        elif f[1] == "read":
            env[int(f[2])] = env[int(f[4])]
        elif f[1] == "assign":
            env[int(f[3])] = env[int(f[2])]
        elif f[1] == "binary":
            v = step(f[3], env[int(f[4])], env[int(f[5])])
            if v is None:
                return None, f[0][1:].split(":")[0]
            env[int(f[2])] = v
        elif f[1] == "return":
            return env[int(f[2])], None
    raise ValueError(b.raw)


def derive(b, box, rule=span):
    """One bound per slot in slot order, as check.vva expects."""
    proof = list(box)
    for r in b.rows:
        f = r.split()
        if f[1] == "int":
            v = int(f[3]) & MAX
            proof.append((v, v))
        elif f[1] == "read":
            proof.append(proof[int(f[4])])
        elif f[1] == "assign":
            proof.append(proof[int(f[2])])
        elif f[1] == "binary":
            s = rule(f[3], proof[int(f[4])], proof[int(f[5])])
            if s is None:
                raise ValueError(("box admits a trap", b.name, r))
            proof.append(s)
    return proof


def term(b, proof):
    return "\n".join([*(f"bound {lo} {hi}" for lo, hi in proof), b.raw])


def run_corner(tmp, header, b, values):
    n = len(values)
    driver = ['fn "driver" 0 7'] + ['local "$" 7 let'] * (n + 1)
    driver += [f"@1:1 int {i} {v if v < 2**63 else v - 2**64}" for i, v in enumerate(values)]
    driver += [f"@1:1 call {n} 0" + "".join(f" {i}" for i in range(n)), f"@1:1 return {n}", "endfn"]
    ir = tmp / f"corner-{b.name}.vvair"
    ir.write_text("\n".join([header[0], f'source "{b.source}"', *header[2:], b.raw, *driver]) + "\n")
    want, trap = evaluate(b, values)
    for engine in ("native", "interpreter"):
        p = subprocess.run([COMPILER, "run", ir, "--entry", "driver", "--engine", engine, "--no-store"],
                           capture_output=True)
        got = (p.returncode, p.stdout, p.stderr)
        expected = (1, b"", f"{b.source}:{trap}: R0001 integer overflow\n".encode()) if trap \
            else (0, f"{want}\n".encode(), b"")
        if got != expected:
            raise ValueError((engine, b.name, values, got, expected))
    return ir, want, trap


def verify_sites(ir, b):
    # The residual report discharges a u64 shift whose count is a literal below 64.
    # Other shifts and checked arithmetic stay residual sites; OR has no trap site.
    report = invoke(COMPILER, "residual", ir, "--entry", "driver", "--no-store").decode()
    literal = {f[2]: int(f[3]) for f in (r.split() for r in b.rows) if f[1] == "int"}
    expected = []
    for i, r in enumerate(b.rows):
        f = r.split()
        if f[1] == "binary" and f[3] != '"|"':
            shift = f[3] in ('"<<"', '">>"')
            kind = "shift" if shift else "checked-arithmetic"
            status = "discharged" if shift and literal.get(f[5], 64) < 64 else "residual"
            line, col = f[0][1:].split(":")
            expected.append(f'site\t0\t{i}\t{kind}\t{status}\t0\t{line}\t{col}\t"{b.source}"')
    if [r for r in report.splitlines() if r.startswith("site\t")] != expected:
        raise ValueError((b.name, report))


# name, source line, box, extra trap corners, accepted multiplication twin.
# Generated lines are distinct so a trap at the wrong site cannot pass.
H = 2**32 - 1
CASES = [
    ("shl1", "x << 1u64", [(0, MAX >> 1)], [], "x * 2u64"),
    ("shl32", "x << 32u64", [(0, H)], [], "x * 4294967296u64"),
    ("shl63", "x << 63u64", [(0, 1)], [], "x * 9223372036854775808u64"),
    ("shl1_wrap", "x << 1u64", [(0, MAX)], [], None),
    ("shl1_cross", "x << 1u64", [(2**63 - 2, 2**63 + 1)], [], None),
    ("shr1", "x >> 1u64", [(0, MAX)], [], None),
    ("shr63", "x >> 63u64", [(0, MAX)], [], None),
    ("shl_var", "x << c", [(0, 1), (0, 63)], [(1, 64), (1, MAX)], None),
    ("shr_var", "x >> c", [(0, MAX), (0, 63)], [(MAX, 64), (MAX, MAX)], None),
    ("or_full", "x | y", [(0, MAX), (0, MAX)], [], None),
    ("or_small", "x | y", [(5, 9), (2, 3)], [], None),
    ("or_carry", "x | y", [(3, 4), (0, 4)], [], None),
    ("pack", "(x << 32u64) | y", [(0, H), (0, H)], [], "(x * 4294967296u64) + y"),
    ("shr_add", "(x >> 3u64) + y", [(0, MAX), (0, MAX - (MAX >> 3))], [(MAX, MAX - (MAX >> 3) + 1)], None),
    ("shl_add", "(x << 3u64) + 1u64", [(0, (MAX >> 3) - 1)], [], "(x * 8u64) + 1u64"),
]


def fixtures(tmp):
    rows = []
    for name, expr, box, _, twin in CASES:
        params = ", ".join(f"{p}: u64" for p in ["x", "y" if "y" in expr else "c"][:len(box)])
        rows.append(f"fn {name}({params}) -> u64 {{\n    {expr}\n}}\n")
        if twin:
            rows.append(f"fn {name}_twin({params}) -> u64 {{\n    {twin}\n}}\n")
    src = tmp / "bits.vva"
    src.write_text("".join(rows))
    ir = tmp / "bits.vvair"
    invoke(COMPILER, "ir", src, "-o", ir, "--no-store")
    header, found = bodies(ir.read_text())
    if len(found) != len(rows):
        raise ValueError(("unexpected emitted bodies", sorted(found)))
    return header, found


def checker(tmp, terms):
    ir = tmp / "check.vvair"
    invoke(COMPILER, "ir", CHECKER, "-o", ir, "--no-store")
    data = ("\n\n".join(terms) + "\n").encode()
    out = {}
    for engine in ("native", "interpreter"):
        out[engine] = invoke(COMPILER, "run", ir, "--no-store", "--engine", engine,
                             "--grant", "input", "--grant", "output", data=data).decode().split()
    return out


def main():
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target") as directory:
        tmp = Path(directory)
        controls = oracle_controls()
        print("oracle", controls, "exhaustive small-box controls", flush=True)

        corpus_ir = tmp / "corpus.vvair"
        invoke(COMPILER, "ir", CORPUS, "-o", corpus_ir, "--no-store")
        corpus_header, corpus = bodies(corpus_ir.read_text())
        if sorted(n for n, b in corpus.items() if b.unsupported()) != sorted(ROTATIONS):
            raise ValueError(("corpus shift bodies changed", sorted(corpus)))
        header, generated = fixtures(tmp)

        # (body, header, box, extra corners, expected checker verdict, kind)
        plan = []
        for name in ROTATIONS:
            b = corpus[name]
            box = [(0, MAX), (1, 63)][:b.arity]
            extra = [(1, 0), (1, 64)] if name == "reference64" else []
            plan.append((b, corpus_header, box, extra, "0", "corpus"))
        for name, _, box, extra, twin in CASES:
            plan.append((generated[name], header, box, extra, "0", "generated"))
            if twin:
                plan.append((generated[name + "_twin"], header, box, [], "1", "twin"))

        terms, expected, labels, corners, traps = [], [], [], 0, Counter()
        for b, hdr, box, extra, verdict, kind in plan:
            if (verdict == "1") == bool(b.unsupported()):
                raise ValueError(("twin or unsupported classification", b.name))
            proof = derive(b, box)
            result = int(b.rows[-1].split()[-1])
            lo, hi = proof[result]
            points = list(itertools.product(*box))
            if b.arity == 1:
                points += [(v,) for v in (0x8123456789ABCDEF, 2**63 - 1, 2**63, 3) if box[0][0] <= v <= box[0][1]]
            seen = set()
            for values in points:
                ir, value, trap = run_corner(tmp, hdr, b, values)
                if trap or not lo <= value <= hi:
                    raise ValueError(("accepted corner outside oracle", b.name, values, value, (lo, hi)))
                seen.add(value)
                corners += 1
            for values in extra:
                _, _, trap = run_corner(tmp, hdr, b, values)
                if not trap:
                    raise ValueError(("expected trap", b.name, values))
                traps[b.name] += 1
                print("trap", b.name, values, f"{Path(b.source).name}:{trap}", flush=True)
            verify_sites(ir, b)
            terms.append(term(b, proof))
            expected.append(verdict)
            why = ", ".join(f"{op} at {loc}" for op, loc in b.unsupported()) or "supported"
            labels.append(f"{kind}\t{b.name}\t{verdict}\t[{lo}, {hi}]\t{why}")
            # Tighten one result endpoint. A value both engines returned outside
            # the claim refutes it, so any sound checker must refuse it, including
            # one that later admits these operators. Twins also check that
            # their acceptance is not vacuous.
            for bad in [(lo + 1, hi), (lo, hi - 1)]:
                outside = sorted(v for v in seen if not bad[0] <= v <= bad[1])
                if bad[0] <= bad[1] and (outside or verdict == "1"):
                    changed = proof.copy()
                    changed[result] = bad
                    terms.append(term(b, changed))
                    expected.append("0")
                    reason = f"refuted by returned {outside[0]}" if outside else "tightened result"
                    labels.append(f"control\t{b.name}\t0\t[{bad[0]}, {bad[1]}]\t{reason}")
            if b.unsupported():
                # A claim from the plausible unsound rules, kept only when refuted.
                weak = derive(b, box, naive)
                bad = weak[result]
                outside = sorted(v for v in seen if not bad[0] <= v <= bad[1])
                if outside:
                    terms.append(term(b, weak))
                    expected.append("0")
                    labels.append(f"control\t{b.name}\t0\t[{bad[0]}, {bad[1]}]\tnaive rule refuted by returned {outside[0]}")

        if (len(set(terms)), len(terms), corners, sum(traps.values())) != (TERMS, TERMS, 100, 7):
            raise ValueError(("incomplete or duplicate inventory", len(terms), corners, dict(traps)))
        actual = checker(tmp, terms)
        for engine, got in actual.items():
            if got != expected:
                for line, verdict in zip(labels, got):
                    if verdict != line.split("\t")[2]:
                        print("mismatch", engine, verdict, line, flush=True)
                raise ValueError((engine, "checker verdict mismatch"))
        for line in labels:
            print(line, flush=True)
        kinds = Counter(line.split("\t")[0] for line in labels)
        unsupported = kinds["corpus"] + kinds["generated"]
        print(f"complete: {len(terms)}/{len(terms)} checker verdicts per engine "
              f"({unsupported} unsupported refusals, {kinds['twin']} twin acceptances, "
              f"{kinds['control']} claim-control refusals), "
              f"{corners} value corners and {sum(traps.values())} located R0001 traps per engine, "
              f"{controls} oracle controls")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"failed before completion of {TERMS} checker verdicts per engine: {exc}")
        raise
