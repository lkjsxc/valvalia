"""Admit each fixture, compare predictions with independent expected outcomes,
and run those entries from the same .vvair on both valvalia engines.
"""

import argparse
from collections import Counter
import hashlib
from pathlib import Path
import re
import subprocess
import tempfile

from reserve import Compiler, analyze, report


HERE = Path(__file__).resolve().parent
ENGINES = ("interpreter", "native")


def same(actual, expected):
    if actual != expected:
        raise AssertionError(f"expected {expected!r}, observed {actual!r}")


def change(text, old, new):
    same(text.count(old), 1)
    return text.replace(old, new)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def variants():
    base = (HERE / "plans.vva").read_text()
    nested = change(base, "// nested save",
                    'if !pool.push(1) { panic!("save"); } pool.pop(1);')
    sequential = change(nested, "save(pool);\n                pool.pop(extra);",
                        "pool.pop(extra);\n                save(pool);")
    guard = change(base, "next > self.cap", "next >= self.cap")
    return {"base": base, "nested": nested, "sequential": sequential, "guard": guard}


# Independent oracle of observable transitions. At each stop, the first
# threshold strictly above cap names the expected panic, else return the
# final threshold. This table is never imported by the advisor.
A = (4, "hold A")
B = (1, "hold B")
AB = (5, "hold B")
BA = (5, "hold A")
UA = (7, "undo A")
UB = (8, "undo A")
PNG = [(65552, "zlib stream"), (131185, "PNG container")]
PAGES = [(2, "stage pages"), (3, "stage pages"), (6, "stage pages")]
BASE = {
    "package": ("accepted", [[A, AB], [A, UA], [A, AB, UA]]),
    "reversed": ("refused", [[B, BA], [B], [B, BA, UB]]),
    "extend_files": ("accepted", [PAGES, PAGES[:1], PAGES[:2],
                                  PAGES + [(7, "zero tail"), (8, "copy page")]]),
    "encode": ("accepted", [PNG, PNG[:1], PNG]),
    "short_png": ("refused", [PNG, PNG[:1], PNG]),
}
NEW = (8, "save")
NESTED = {
    "package": ("refused", [[A, AB], [A, UA, NEW], [A, AB, UA, NEW]]),
    "reversed": ("refused", [[B, BA], [B], [B, BA, UB, (9, "save")]]),
}
MATRICES = {"base": BASE, "nested": NESTED, "sequential": {"package": BASE["package"]},
            "guard": {}}
# For a protocol failure or unknown we still require concrete engine
# observations. No interval prediction should be issued for these.
CONTROLS = {
    "base": {
        "wrong_exit": ("refused", "owner #1 cancel=False at stop=2",
                       [(0, 7, 5), (1, 7, 7), (2, 7, 5)]),
        "wrong_order": ("refused", "settled #1 before #2",
                        [(0, 8, 5), (1, 8, 7), (2, 8, 8)]),
        "repeated": ("unknown", "unsupported instruction loop",
                     [(0, 2, 2), (1, 2, "undo item"), (1, 3, 3)]),
    },
    "guard": {
        "package": ("unknown", "unsupported comparison or calculation >=",
                    [(0, 5, "hold B"), (1, 7, "undo A"), (2, 8, 7)]),
    },
}


def cases(stem):
    trials = {}
    for name, (_, paths) in MATRICES[stem].items():
        for stop, thresholds in enumerate(paths):
            if name in ("encode", "short_png"):
                caps = {0, 131173, 131185}
                for limit, _ in thresholds:
                    caps.update((limit - 1, limit))
            else:
                caps = range(10 if stem == "nested" else 9)
            for cap in sorted(caps):
                trials[name, stop, cap] = next((message for limit, message in thresholds
                                                if cap < limit), thresholds[-1][0])
    for name, (_, _, controls) in CONTROLS.get(stem, {}).items():
        for stop, cap, observation in controls:
            trials[name, stop, cap] = observation
    return trials


def driver(keys):
    # Identical wrappers in all units so a nested edit can be isolated to
    # one emitted function, including numeric targets, source sites and locals.
    entries = {}
    chunks = []
    for name in sorted({key[0] for key in keys}):
        chunks.append(f"""
fn run_{name}(stop: usize, cap: usize) -> usize {{
    let mut pool = Pool {{ cap, live: 0, peak: 0 }};
    {name}(&mut pool, stop);
    if pool.live != 0 {{ panic!("debt"); }}
    pool.peak
}}
""")
    for name, stop, cap in sorted(keys):
        entry = f"{name}_{stop}_{cap}"
        entries[name, stop, cap] = entry
        chunks.append(f"fn {entry}() -> usize {{ run_{name}({stop}, {cap}) }}\n")
    chunks.append("""
fn profile() -> usize {
    let ab = run_package(0, 7) * 100 + run_package(1, 7) * 10 + run_package(2, 7);
    let ba = run_reversed(0, 8) * 100 + run_reversed(1, 8) * 10 + run_reversed(2, 8);
    ab * 1000 + ba
}
""")
    return entries, "".join(chunks)


def check_answers(stem, source, ir, functions):
    matrix = MATRICES[stem]
    controls = CONTROLS.get(stem, {})
    names = matrix.keys() | controls.keys()
    results = analyze(source, ir, None if stem == "base" else names)
    same({r.name for r in results}, names)
    for req, answer in results.items():
        name = req.name
        report(req, answer)
        if name in controls:
            verdict, reason, _ = controls[name]
            same((answer.verdict, answer.minimum, answer.paths), (verdict, None, []))
            same(reason in answer.reason, True)
            continue
        verdict, thresholds = matrix[name]
        peaks = [row[-1][0] for row in thresholds]
        same((answer.verdict, answer.minimum), (verdict, max(peaks)))
        same([p.peak for p in answer.paths], peaks)
        for path, row in zip(answer.paths, thresholds):
            actual = [(f.low, f.high, f.trap) for f in path.failures]
            low = 0
            expected = []
            for need, label in row:
                expected.append((low, need - 1, label))
                low = need
            same(actual, expected)
        same(answer.first(answer.minimum), None)
        for low, high, stop, failure in answer.frontier():
            for cap in (low, high):
                earliest = next(i for i, peak in enumerate(peaks[1:], 1) if peak > cap)
                label = next(label for need, label in thresholds[earliest] if need > cap)
                same((stop, failure.trap), (earliest, label))
        if name == "package":
            same(answer.recipes, [(4, 4 if stem == "nested" else 3), (1, 0)])
            same(req.slots, 7)
        if name == "reversed":
            same(answer.recipes, [(1, 0), (4, 4 if stem == "nested" else 3)])
        if name == "extend_files":
            same(answer.recipes, [(2, 0), (1, 0), (3, 2)])
        if name == "short_png":
            same("short=12" in answer.reason, True)
        if stem == "nested":
            _, failure = answer.first(answer.minimum - 1)
            same(failure.trap, "save")
            same(f" / f{functions.index('save')}." in failure.attempt.path, True)
            same(failure.attempt.live, answer.minimum - 1)
        if req.slots is not None and req.slots < answer.minimum:
            first = next(i for i, peak in enumerate(peaks[1:], 1) if peak > req.slots)
            same(answer.first(req.slots)[0], first)
    return Counter(a.verdict for a in results.values())


# Bind representative success and trap paths to standalone native bytes.
BUILDS = {
    ("base", "profile"), ("base", "reversed_2_7"),
    ("base", "extend_files_3_7"), ("base", "short_png_2_131173"),
    ("nested", "package_1_7"), ("nested", "package_1_8"),
    ("sequential", "package_1_7"), ("guard", "package_1_7"),
}


def execute(compiler, stem, source, entry, expected, counts):
    args = ["run", stem + ".vvair", "--entry", entry, "--no-opt", "--inline-limit", "0"]
    if isinstance(expected, int):
        wanted = (0, f"{expected}\n", "")
    else:
        labels = re.findall(r'panic!\("([^"]+)"\)', source)
        same(labels.count(expected), 1)
        line = source[:source.index(f'panic!("{expected}")')].count("\n") + 1
        code = 16 + sorted(set(labels)).index(expected)
        wanted = (1, "", f"{stem}.vva:{line}: R{code:04d} {expected}\n")
    for engine in ENGINES:
        result = compiler.invoke(*args, "--engine", engine, check=False)
        same((result.returncode, result.stdout, result.stderr), wanted)
        counts[engine] += 1
        counts["traps"] += wanted[0]
    print(stem, entry, *ENGINES, (wanted[1] or wanted[2]).strip())
    if (stem, entry) in BUILDS:
        output = compiler.directory / f"{stem}-{entry}.elf"
        compiler.invoke("build", *args[1:], "-o", output.name)
        run = subprocess.run([output.resolve()], capture_output=True)
        same((run.returncode, run.stdout, run.stderr), (wanted[0], b"", b""))
        print(output.name, digest(output), "exit", run.returncode)
        counts["standalone"] += 1


def replay(args):
    sources = variants()
    trials = {stem: cases(stem) for stem in sources}
    entries, addition = driver(set().union(*trials.values()))
    expected = sum(map(len, trials.values())) + 1
    counts = Counter()
    completed = []
    state = "failed"
    try:
        compiler = Compiler(args.compiler, args.out, args.pace)
        print("artifacts", args.out, "compiler", digest(args.compiler))
        for filename in ("plans.vva", "reader.py", "reserve.py", "replay.py"):
            print(filename, digest(HERE / filename))
        for stem, template in sources.items():
            source = template + addition
            ir = compiler.admit(stem, source)
            for ext in (".vva", ".vvair"):
                print(stem + ext, digest(args.out / (stem + ext)))
            functions = re.findall(r'^fn "([^"]+)".*?^endfn$', ir, re.M | re.S)
            bodies = re.findall(r'^fn "[^"]+".*?^endfn$', ir, re.M | re.S)
            if stem == "base":
                baseline = ir.replace('source "base.vva"', 'source "nested.vva"')
                old_save = bodies[functions.index("save")]
            if stem == "nested":
                new_save = bodies[functions.index("save")]
                same(new_save != old_save, True)
                same(change(ir, new_save, old_save) == baseline, True)
                print("only save changed out of", len(bodies), "functions")
            counts.update(check_answers(stem, source, ir, functions))
            for key, expected_value in trials[stem].items():
                execute(compiler, stem, source, entries[key], expected_value, counts)
            if stem == "base":
                execute(compiler, stem, source, "profile", 577518, counts)
            completed.append(stem)
        same(completed, list(sources))
        for engine in ENGINES:
            same(counts[engine], expected)
        same(counts["standalone"], len(BUILDS))
        state = "complete"
    except BaseException as err:
        state = "partial: deferred" if isinstance(err, SystemExit) and err.code == 75 else (
            f"failed: {type(err).__name__} {err}")
        raise
    finally:
        print("expected units", list(sources), "completed", completed,
              "expected per engine", expected, "standalone", len(BUILDS),
              "observed", dict(counts), state, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--pace", type=Path)
    parser.add_argument("--out", type=Path, help="new directory for source and admitted IR")
    options = parser.parse_args()
    if options.out:
        options.out.mkdir(parents=True)
    else:
        Path("target").mkdir(exist_ok=True)
        options.out = Path(tempfile.mkdtemp(prefix="reserve-", dir="target"))
    replay(options)
