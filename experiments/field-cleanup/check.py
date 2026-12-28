"""Check the source transformation and its boundaries on both engines."""
import argparse
from collections import Counter
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

import cases
import reader
import split

# For each take/keep pair, the final four digits follow the caller's drop.
# Scan entries also put the final slot count in the hundred-thousands place.
RUNS = {
    "paired": {
        "flat_frame": 1234, "frame_keep": 12341234, "frame_take": 1241243,
        "flat_net": 56, "net_keep": 560056, "net_take": 50056,
        "flat_scan": 27, "scan_keep": 270007, "scan_take": 200007, "scan_tie": 400007,
        "whole_keep": 1234, "regroup_keep": 12431243, "regroup_take": 1241243,
        "tail_take": 1231234,
    },
    "isolated": {
        "changed": 2234, "required": 1234, "ends": 1234, "layout": 1,
        "invariant": 3, "alias": 3, "partial": 2, "helper": 1234,
    },
    "swap": {"frame_keep": 12431243, "frame_take": 1231234},
    "move": {"frame_take": 1231234},
    "effect": {"frame_keep": 22342234},
    "missing": {"net_keep": 560056, "net_take": 50056},
}

# Each change is in the printed IR alone. Keep the source, numeric site
# and unchanged surrounding instructions as controls.
EDITS = {
    "swap": ("@37:5 struct 7 4 5 6", "@37:5 struct 7 4 6 5",
             "refused constructor f4@36:1 gives ((0,), 2, 1), expected ((0,), 1, 2)"),
    "move": ("@124:27 read 3 move 0 field 1", "@124:27 read 3 move 0 field 2",
             "refused takes tail instead of data at f13@124:27"),
    "effect": ("@33:84 int 7 1", "@33:84 int 7 0", "refused cleanup f37 differs from f36"),
    "missing": ("destructor 30 39\n", "", "refused missing destructor on t30"),
}

CLIENTS = {
    "frame": ("Frame", ("key",), "data", "send"),
    "network": ("Network", ("broker",), "sleeper", "detach"),
    "scan": ("ExtractIf", ("map", "index", "left"), "predicate", "recover"),
}
ENGINES = ("interpreter", "native")


def same(got, expected):
    if got != expected:
        raise AssertionError(f"expected {expected!r}, got {got!r}")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verdict(counts, label, action, expected):
    try:
        result = action()
    except (split.Stop, reader.Stop) as exc:
        result = str(exc)
    print(label, result)
    same(result.split()[0] if expected == "accepted" else result, expected)
    counts[result.split()[0]] += 1


def compare(unit, name, hand=None):
    r = split.read(cases.source(name))
    owner, prefix, take, client = CLIENTS[name]
    same((r.name, r.prefix, r.take, r.factory), (owner, prefix, take, name))
    return unit.compare("Flat" + owner, owner, prefix, take,
                        "flat_" + name + "_new", name, hand or client)


def advise(units, counts):
    unit = units["paired"]
    for name in CLIENTS:
        verdict(counts, name, lambda: compare(unit, name), "accepted")
    verdict(counts, "hand regrouped",
            lambda: unit.compare("Whole", "Regrouped", ("key", "tail"), "data",
                                 "whole", "regroup", "send_regrouped"),
            "refused declaration order/types [('key', 23), ('tail', 23), ('data', 23)]"
            " != [('key', 23), ('data', 23), ('tail', 23)]")
    verdict(counts, "hand tail", lambda: compare(unit, "frame", "send_tail"),
            "refused takes tail instead of data at f32@199:27")
    for name, text, expected in cases.blocked():
        verdict(counts, name, lambda: split.generate(split.read(text)), expected)
    isolated = units["isolated"]
    for owner, reason in [("Changed", "refused cleanup uses data at f25@24:53"),
                          ("Helper", "unknown indirect or whole receiver at f31@150:16")]:
        verdict(counts, "IR " + owner,
                lambda: isolated.footprint(isolated.type_id(owner), ("key",)), reason)
    for name, (_, _, expected) in EDITS.items():
        target = "network" if name == "missing" else "frame"
        verdict(counts, name, lambda: compare(units[name], target), expected)


def move_errors(paired):
    whole = cases.change(paired, "fn send<'a>(f: Frame", "fn send<'a>(f: FlatFrame")
    whole = cases.change(whole, "let f = frame(piece(&log, 2), piece(&log, 3), piece(&log, 4));\n"
                         "    observe(&log, send(f, take))",
                         "let f = flat_frame_new(piece(&log, 2), piece(&log, 3), piece(&log, 4));\n"
                         "    observe(&log, send(f, take))")
    key = cases.change(paired, "fn send<'a>(f: Frame<'a>, take: bool) -> Option<Piece<'a>> {\n"
                       "    if take { return Some(f.data); }",
                       "fn send<'a>(f: Frame<'a>, take: bool) -> Option<Piece<'a>> {\n"
                       "    if take { return Some(f.cleanup.key); }")
    return {"whole": whole, "key": key}


def verify(compiler, out, counts):
    def run(*args, error=False):
        p = subprocess.run([compiler, *args, "--no-store"], cwd=out, capture_output=True)
        if error:
            same(p.stdout, b"")
            same(p.returncode, 1)
            return p.stderr.decode().splitlines()[0]
        if p.returncode or p.stderr:
            raise RuntimeError(f"{args} exit {p.returncode} {p.stderr.decode()}")
        return p.stdout

    print("artifacts", out, "compiler", digest(compiler))
    for path in sorted(cases.HERE.iterdir()):
        if path.suffix in (".py", ".vva"):
            print(path.name, digest(path))

    paired = cases.paired()
    for name, source in [("paired", paired), ("isolated", cases.isolated())]:
        src = out / (name + ".vva")
        src.write_text(source)
        print(src.name, digest(src))
        (out / (name + ".vvair")).write_bytes(run("ir", src.name))

    original = (out / "paired.vvair").read_text()
    for name, (old, new, _) in EDITS.items():
        (out / (name + ".vvair")).write_text(cases.change(original, old, new))

    units = {}
    for name, entries in RUNS.items():
        ir = out / (name + ".vvair")
        same(run("check", ir.name, "--no-library"), b"")
        print("admitted", ir.name, digest(ir))
        units[name] = reader.Unit(ir.read_text())
        for entry, expected in entries.items():
            args = (ir.name, "--entry", entry, "--no-library", "--no-opt", "--inline-limit", "0")
            for engine in ENGINES:
                got = run("run", *args, "--engine", engine)
                same(got, f"{expected}\n".encode())
                counts["runs"] += 1
            # Standalone executables do not print a scalar return. Bind the
            # exact native artifacts separately from the two driver results.
            elf = out / f"{name}-{entry}.elf"
            same(run("build", *args, "-o", elf.name), b"")
            program = subprocess.run([elf], cwd=out, capture_output=True)
            same((program.returncode, program.stdout, program.stderr), (0, b"", b""))
            counts["builds"] += 1
            print(name, entry, "interpreter=native", expected, "elf", digest(elf))
    advise(units, counts)

    for name, source in move_errors(paired).items():
        path = out / (name + ".vva")
        path.write_text(source)
        for engine in ENGINES:
            diagnostic = run("run", path.name, "--entry", "frame_take", "--engine", engine,
                             error=True)
            print(engine, diagnostic)
            same(diagnostic, f"{path.name}:124:27: E_MOVE cannot partially move a type with custom Drop")
            counts["diagnostics"] += 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    args = parser.parse_args()
    counts = Counter()
    expected = dict(runs=56, builds=28, diagnostics=4, accepted=3, refused=14, unknown=2)
    try:
        target = Path("target")
        target.mkdir(exist_ok=True)
        out = Path(tempfile.mkdtemp(dir=target, prefix="field-cleanup-")).resolve()
        verify(args.compiler.resolve(), out, counts)
        same(dict(counts), expected)
    except Exception as error:
        print("failed", "expected", expected, "observed", dict(counts), "reason", error,
              file=sys.stderr)
        raise
    print("complete", "expected", expected, "observed", dict(counts))


if __name__ == "__main__":
    main()
