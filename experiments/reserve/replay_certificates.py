"""Replay advisory reserve certificates and their negative controls on both engines."""

import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import re
import tempfile

from certificate import inventory, produce
from reader import Unit, Unknown
from replay import (A, AB, BASE, BUILDS, ENGINES, HERE, NESTED, UA, UB, change,
                    digest, driver, execute, same, variants)
from reserve import Compiler, requests
from verify import verify


# These expectations depend only on the chosen source edits.
NORMAL = BASE["package"][1]
FIRST = [A, UA]
LAST = [A, AB, UA]
COPY = (8, "copy page")
CASES = {
    "base": {"package": NORMAL, "reversed": BASE["reversed"][1],
             "extend_files": BASE["extend_files"][1],
             "wrong_exit": [[A, AB], FIRST, [A, AB]],
             "wrong_order": [[A, AB], FIRST, [A, AB, UB]]},
    "nested": {"package": NESTED["package"][1], "reversed": NESTED["reversed"][1]},
    "redirect": {"package": [[A, AB], FIRST + [COPY], LAST + [COPY]]},
    "alias": {"package": NORMAL},
    "overdraw": {"package": NORMAL},
    "loan": {"package": NORMAL},
}
VIOLATIONS = {"wrong_exit": "wrong disposition", "wrong_order": "settlement order",
              "overdraw": "unguarded charge"}
ALIAS = """let first = &mut *pool;
    let second = &mut *first;
    second.peak = second.peak;"""
LOAN = """let mut other = Pool { cap: 0, live: 0, peak: 0 };
    let selected = choose(pool, &mut other, true);
    selected.peak = selected.peak;"""
CHOOSE = """
fn choose<'a>(x: &'a mut Pool, y: &'a mut Pool, use_x: bool) -> &'a mut Pool {
    if use_x { x } else { y }
}
"""


def sources():
    # Keep an alternate same-signature target in the original unit.
    base = variants()["base"] + "\nfn fill(pool: &mut Pool) { replace_page(pool); }\n"
    nested = change(base, "// nested save", 'if !pool.push(1) { panic!("save"); } pool.pop(1);')
    alias = change(base, "// nested save", ALIAS)
    return {"base": base, "nested": nested,
            "redirect": change(base, "save(pool);", "fill(pool);"),
            "alias": alias, "overdraw": change(alias, "second.peak = second.peak;",
                                                "second.live += 1; second.live -= 1;"),
            "loan": change(base, "// nested save", LOAN) + CHOOSE}


def boundaries(stem):
    trials = {}
    for name, paths in CASES[stem].items():
        for stop, row in enumerate(paths):
            for limit, _ in row:
                for cap in (limit - 1, limit):
                    trials[name, stop, cap] = next((label for n, label in row if cap < n),
                                                   row[-1][0])
    return trials


def isolate(base, stem, ir):
    expected = change(base, 'source "base.vva"', f'source "{stem}.vva"')
    unit = Unit(base)
    save, fill = unit.by_name["save"], unit.by_name["fill"]
    if stem == "nested":
        bodies = [re.findall(r'^fn .*?^endfn$', s, re.M | re.S) for s in (expected, ir)]
        before, after = (b[save] for b in bodies)
        same(change(expected, before, after) == ir and before != after, True)
        print("only save changed", f"f{save}", "of", len(bodies[0]))
    if stem == "redirect":
        a, b = unit.functions[save], unit.functions[fill]
        same((a.arity, a.result, a.locals[:a.arity]), (b.arity, b.result, b.locals[:b.arity]))
        call, = re.findall(rf'^@.* call [0-9]+ {save} [0-9]+$', expected, re.M)
        same(change(expected, call, change(call, f" {save} ", f" {fill} ")) == ir, True)
        print("only call target changed", f"f{save} -> f{fill}", call)


def match_exits(paths, oracle, source, unit):
    same(len(paths), len(oracle))
    for stop, row in enumerate(oracle):
        path = paths[stop]
        same((path["stop"], path["peak"]), (stop, row[-1][0]))
        same(len(path["failures"]), len(row))
        low = 0
        for failure, (limit, label) in zip(path["failures"], row):
            lo, hi, guard, trap, message, live, peak, stack = failure
            same((lo, hi, message), (low, limit - 1, label))
            for site, opcode in ((guard, "binary"), (trap, "trap")):
                fn, pc = map(int, site.split("/")[-1][1:].split("."))
                loc, op, w = unit.functions[fn].code[pc]
                same(op, opcode)
                if op == "trap":
                    same(w, [label])
                    same(int(loc[1:].split(":")[0]),
                         source[:source.index(f'panic!("{label}")')].count("\n") + 1)
                else:
                    same(w[1], ">")
            print("stop", stop, "cap", lo, hi, guard, "->", trap, label,
                  "live", live, "peak", peak, "owners", stack)
            low = limit


def attacks(stem, name, cert, original, unit):
    if stem == "base" and name == "package":
        bad = deepcopy(cert)
        bad["provider"][1] = 1
        yield "origin", bad, "provider origin"
        bad = deepcopy(cert)
        bad["sites"].append(bad["sites"][-1])
        yield "extra", bad, "extra site"
        root = cert["provider"][0]
        guard = cert["paths"][0]["guards"][0][0].split("/")[-1]
        for label, op, index in (("early", "return", root), ("guard", "binary", None),
                                 ("move", "read", root), ("trap", "trap", None)):
            bad = deepcopy(cert)
            row = next(r for r in bad["sites"] if r[2] == op and
                       (index is None or r[0] == index) and
                       (op != "binary" or f"f{r[0]}.{r[1]}" == guard) and
                       (op != "read" or r[4] == "move"))
            bad["sites"].remove(row)
            yield label, bad, f"site f{row[0]}.{row[1]} {op} missing or changed"
        bad = deepcopy(cert)
        del bad["paths"][1]
        yield "checkpoint", bad, "exit inventory"
        bad = deepcopy(cert)
        bad["paths"][2]["settlements"][0][0] = bad["paths"][2]["owners"][0][0]
        yield "owner", bad, "stop 2 settlements"
        bad = deepcopy(cert)
        bad["paths"][1]["failures"][-1][-1].clear()
        yield "trap-state", bad, "stop 1 failures"
    if stem == "nested" and name == "package":
        yield "stale", original, "stale IR"
        bad = deepcopy(original)
        bad["ir"] = cert["ir"]
        yield "rebound", bad, f"site f{unit.by_name['save']}."
        bad = dict(bad, sites=cert["sites"])
        yield "old-costs", bad, "stop 1 peak"
        bad = deepcopy(cert)
        bad["paths"][1]["settlements"][0][-1] -= 1
        yield "scratch", bad, "stop 1 settlements"
        bad = deepcopy(cert)
        bad["minimum"] -= 1
        yield "minimum", bad, "minimum"
    if stem == "redirect":
        bad = deepcopy(cert)
        row, = [r for r in bad["sites"] if r[2] == "call" and int(r[4]) == unit.by_name["fill"]]
        row[4] = str(unit.by_name["save"])
        yield "old-target", bad, f"site f{row[0]}.{row[1]} call missing or changed"
    if stem == "alias":
        bad = deepcopy(cert)
        helper = unit.by_name["save"]
        rows = [r for r in bad["sites"] if r[0] == helper]
        same(sum(r[2] == "borrow" for r in rows), 2)
        row, = [r for r in rows if r[2] == "assign" and "deref" in r]
        bad["sites"].remove(row)
        yield "omit-write", bad, f"site f{helper}.{row[1]} assign missing or changed"
        bad = deepcopy(cert)
        write, = [r for r in bad["paths"][1]["writes"] if f"/f{helper}." in r[0]]
        write[2] = 1
        yield "wrong-root", bad, "stop 1 writes"


def replay(args):
    trials = {stem: boundaries(stem) for stem in CASES}
    entries, suffix = driver(set().union(*trials.values()))
    total = sum(map(len, trials.values()))
    expected_builds = sum((stem, entries[key]) in BUILDS for stem in trials for key in trials[stem])
    counts, done, state = Counter(), [], "failed"
    try:
        compiler = Compiler(args.compiler, args.out, args.pace)
        print("artifacts", args.out, "compiler", digest(args.compiler))
        for file in sorted([HERE / "plans.vva", *HERE.glob("*.py")]):
            print(file.name, digest(file))
        units = sources()
        claims = {r.name: r for r in requests(units["base"])}
        original = None
        for stem, template in units.items():
            source = template + suffix
            ir = compiler.admit(stem, source)
            for ext in (".vva", ".vvair"):
                print(stem + ext, digest(args.out / (stem + ext)))
            if stem == "base":
                baseline = ir
            if stem in ("nested", "redirect"):
                isolate(baseline, stem, ir)

            for name, oracle in CASES[stem].items():
                # The external requests stay fixed even for the loan helper
                # whose lifetime annotations exceed the source adapter.
                req = claims[name]
                header = next(line for line in units["base"].splitlines()
                              if line.startswith(f"fn {name}("))
                position = units["base"].index(header)
                same(units["base"][units["base"].rindex("#[", 0, position):position] +
                     header in template, True)

                def test(label, evidence):
                    path = args.out / f"{stem}-{name}-{label}.json"
                    path.write_text(json.dumps(evidence, indent=1) + "\n")
                    result = verify(ir, name, req.param, req.slots, json.loads(path.read_text()))
                    print(stem, name, label, digest(path), result.verdict, result.minimum,
                          result.reason)
                    counts[result.verdict] += 1
                    return result

                problem = VIOLATIONS.get(name, VIOLATIONS.get(stem))
                if problem or stem == "loan":
                    try:
                        produce(ir, req)
                    except Unknown as err:
                        print("reader withheld", stem, name, err)
                    else:
                        raise AssertionError("unexpected candidate")
                    # Give the verifier a current inventory and invented good
                    # outcomes. It must find the body error for itself.
                    bad = deepcopy(original)
                    if problem:
                        bad.update(inventory(ir, req, Unit(ir)))
                    else:
                        same("return-leaf 0 bound 0 or 1" in ir, True)
                        bad["ir"] = digest(args.out / "loan.vvair")
                    result = test("control", bad)
                    same(result.verdict, "refused" if problem else "unknown")
                    same((problem or "returned loan") in result.reason, True)
                    same((result.minimum, result.paths), (None, []))
                    continue

                unit = Unit(ir)
                cert = produce(ir, req)
                if stem == "base" and name == "package":
                    original = cert
                result = test("current", cert)
                minimum = max(row[-1][0] for row in oracle)
                verdict = "accepted" if req.slots >= minimum else "refused"
                same((result.verdict, result.minimum), (verdict, minimum))
                match_exits(result.paths, oracle, source, unit)
                for label, bad, reason in attacks(stem, name, cert, original, unit):
                    result = test(label, bad)
                    same((result.verdict, result.minimum, result.paths), ("refused", None, []))
                    same(result.reason.startswith(reason), True)
            for key, expected in trials[stem].items():
                execute(compiler, stem, source, entries[key], expected, counts)
            done.append(stem)
        same(done, list(CASES))
        for engine in ENGINES:
            same(counts[engine], total)
        same(counts["standalone"], expected_builds)
        same([counts[k] for k in ("accepted", "refused", "unknown")], [3, 24, 1])
        state = "complete"
    except BaseException as err:
        state = "partial: deferred" if isinstance(err, SystemExit) and err.code == 75 else (
            f"failed: {type(err).__name__} {err}")
        raise
    finally:
        print("expected units", list(CASES), "completed", done, "per engine", total,
              "standalone", expected_builds, "decisions", 28, "observed", dict(counts), state)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--out", type=Path, help="fresh artifact directory")
    parser.add_argument("--pace", type=Path)
    options = parser.parse_args()
    if options.out:
        options.out.mkdir(parents=True)
    else:
        Path("target").mkdir(exist_ok=True)
        options.out = Path(tempfile.mkdtemp(prefix="reserve-cert-", dir="target"))
    replay(options)
