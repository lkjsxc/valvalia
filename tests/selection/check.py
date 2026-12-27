#!/usr/bin/env python3
"""Compare valvalia with the frozen Rust selection table."""

import argparse
from collections import Counter
import hashlib
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from freeze import TABLE, VERSION, digest
from grammar import rows
from model import choose, MUTANTS

SIZES = {"method": 1200, "impl": 4284, "literal": 500, "leak": 4}
ENGINES = ("native", "interpreter")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def changes(prediction, answer):
    return prediction != answer and (prediction.isdigit() or answer.isdigit())


def oracle(cases):
    data = TABLE.read_text().splitlines()
    require(data[:2] == [f"# {VERSION}, edition 2024", "case\tsource_sha256\trustc"], "table header")
    require(len(data) == len(cases)+2, "table length")
    require(Counter(r.grammar for r in cases) == SIZES, "grammar size")
    require(len({r.source for r in cases}) == len(cases), "duplicate program")
    answers, killed, deletions = {}, {}, Counter()
    for row, line in zip(cases, data[2:]):
        name, sha, rust = line.split("\t")
        require(name == row.name and name not in answers and sha == digest(row), f"stale table at {name}")
        require(re.fullmatch(r"(?:E\d{4})(?:,E\d{4})*|\d+", rust), line)
        answers[name] = rust
        value, winner = choose(row)
        require(not changes(value, rust), f"{name} model {value}, rustc {rust}")
        if not rust.isdigit():
            codes = {"overlap": {"E0119"}, "move": {"E0507"}, "absent": {"E0599", "E0689"},
                     "tie": {"E0034"}, "late": {"E0308", "E0277"}, "unresolved": {"E0277"}}
            require(codes[value] & set(rust.split(",")), f"{name} model {value}, rustc {rust}")
        for mutation in MUTANTS:
            if mutation not in killed and changes(choose(row, mutation)[0], rust):
                killed[mutation] = name
        if winner is not None:
            after, other = choose(row, delete=winner)
            require(changes(after, rust), f"deletion survived at {name}")
            if other is not None:
                deletions[row.grammar, winner] += 1
    require(len(killed) == len(MUTANTS), f"mutations survived {set(MUTANTS)-killed.keys()}")
    require(deletions == {("method", 1): 68, ("method", 2): 136, ("impl", 1): 93,
                          ("impl", 2): 81, ("literal", 1): 240}, f"changed alternatives {deletions}")
    print("caught", " ".join(f"{m}={killed[m]}" for m in MUTANTS))
    print(f"model {len(cases)}/{len(cases)}, rule mutants {len(killed)}/{len(MUTANTS)}, "
          f"earlier candidate deletions {sum(deletions.values())}", flush=True)
    return answers


def small(compiler, cases, engine, jobs, work, timeout):
    # Each file is a separate compilation. Request a value outside the
    # grammar so even matching rows must provide a named observation.
    root = work / "cases"
    root.mkdir()
    for row in cases:
        (root / (row.name+".vva")).write_text("// expect: value true\n" + row.source)
    p = subprocess.run([compiler, "test", "cases", "--no-store", "--no-library", "--engine",
                        engine, "--jobs", str(jobs)], cwd=work, text=True, capture_output=True, timeout=timeout)
    result = {}
    for line in p.stderr.splitlines():
        if not line.startswith("FAIL "):
            continue
        m = re.fullmatch(r"FAIL cases/([\w-]+)\.vva " + engine +
                         r": expected value(?: true, got (-?\d+)|, got cases/\1\.vva:\d+:\d+: (E_\w+) .*)", line)
        require(m and m[1] not in result, line)
        result[m[1]] = m[2] or m[3]
    end = f"E_TEST cases: {len(cases)} failures, 0 passed, 0 pending\n"
    require(p.returncode == 1 and not p.stdout and p.stderr.endswith(end) and
            result.keys() == {r.name for r in cases}, f"incomplete {engine} test {p.stderr[-600:]}")
    return result


def library(compiler, cases, engine, work, timeout):
    # Amortize the library over disjoint modules. Discard only diagnosed
    # rows and run the remaining modules again, preserving original order.
    result = {}
    while cases:
        lines, owners, calls = [], {}, []
        for i, row in enumerate(cases):
            lines.append(f"mod m{i} {{")
            for line in row.source.replace("fn probe()", "pub fn probe()").splitlines():
                lines.append(line)
                owners[len(lines)] = row.name
            lines.append("}")
            calls.append(f'out.write(format!("{{}}\\n", m{i}::probe()).as_bytes());')
        lines += ["fn main(mut world: World) { let mut out = world.stdout();", *calls, "}"]
        (work / "group.vva").write_text("\n".join(lines))
        p = subprocess.run([compiler, "run", "group.vva", "--no-store", "--engine", engine],
                           cwd=work, text=True, capture_output=True, timeout=timeout)
        if p.returncode == 0:
            values = p.stdout.splitlines()
            require(not p.stderr and len(values) == len(cases) and all(v.isdecimal() for v in values),
                    f"unexpected output {p.stdout!r} {p.stderr!r}")
            result.update((row.name, v) for row, v in zip(cases, values))
            break
        require(p.returncode == 1 and not p.stdout, f"failed {p.returncode} {p.stderr[:500]}")
        before = len(result)
        for line in p.stderr.splitlines():
            m = re.fullmatch(r"group.vva:(\d+):\d+: (E_\w+) .*", line)
            require(m, line)
            if m[2] != "E_BLOCKED":
                result.setdefault(owners[int(m[1])], m[2])
        require(len(result) > before, p.stderr[:500])
        cases = [r for r in cases if r.name not in result]
    return result


def classify(rust, value):
    if value.startswith("E_"):
        return "both refused" if rust.startswith("E") else "refused valid"
    if rust.startswith("E"):
        return "extra"
    return "right" if value == rust else "WRONG VALUE"


def run(args, cases, answers):
    compiler = Path(args.compiler).resolve()
    print("compiler", hashlib.sha256(compiler.read_bytes()).hexdigest(), flush=True)
    if args.report:
        args.report.mkdir(parents=True)
    observed = {}
    for engine in ENGINES:
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            values = small(compiler, [r for r in cases if not r.library], engine, args.jobs, work, args.timeout)
            print(engine, "without library", len(values), flush=True)
            full = [r for r in cases if r.library]
            for i in range(0, len(full), 116):
                values.update(library(compiler, full[i:i+116], engine, work, args.timeout))
        require(values.keys() == answers.keys(), f"incomplete {engine}")
        observed[engine] = values
        for grammar in dict.fromkeys(r.grammar for r in cases):
            counts = Counter(classify(answers[r.name], values[r.name]) for r in cases if r.grammar == grammar)
            print(grammar, engine, *(f"{kind}={counts[kind]}" for kind in
                  ("right", "refused valid", "both refused", "extra", "WRONG VALUE")), flush=True)
    lines = ["case\trustc\tnative\tinterpreter"]
    failures = 0
    for row in cases:
        rust = answers[row.name]
        a, b = (observed[e][row.name] for e in ENGINES)
        line = "\t".join((row.name, rust, a, b))
        lines.append(line)
        verdicts = {classify(rust, value) for value in (a, b)}
        if verdicts & {"WRONG VALUE", "extra"} or a != b:
            print(line, ", ".join(sorted(verdicts)))
            failures += 1
        if args.report and (verdicts - {"right", "both refused"} or a != b):
            (args.report / (row.name+".vva")).write_text(row.source)
    if args.report:
        (args.report / "results.tsv").write_text("\n".join(lines)+"\n")
    print(f"complete {len(lines)-1}/{len(cases)} rows on both engines, {failures} failing rows")
    return int(failures != 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("compiler", nargs="?")
    action.add_argument("--verify", action="store_true", help="check frozen sources, model and mutants")
    action.add_argument("--show", metavar="CASE", help="print one standalone program")
    parser.add_argument("--grammar", choices=SIZES, help="limit compiler observations to one grammar")
    parser.add_argument("--report", type=Path, help="new directory for observations and differing programs")
    parser.add_argument("--jobs", type=int, default=2, choices=range(1, 9))
    parser.add_argument("--timeout", type=int, default=600, help="seconds per compiler process")
    args = parser.parse_args()
    cases = list(rows())
    if args.show:
        print(next(r.source for r in cases if r.name == args.show), end="")
        return 0
    answers = oracle(cases)
    if args.verify:
        print(f"complete {len(answers)}/{len(cases)} frozen rows")
        return 0
    if args.grammar:
        cases = [r for r in cases if r.grammar == args.grammar]
        answers = {r.name: answers[r.name] for r in cases}
    return run(args, cases, answers)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, StopIteration, subprocess.SubprocessError) as error:
        sys.exit(f"failed to verify {sum(SIZES.values())} rows: {error!r}")
