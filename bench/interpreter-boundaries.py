"""Compare two interpreter source trees on stack, cleanup and scalar read boundaries."""

import argparse
import difflib
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import tempfile


FIXTURES = Path(__file__).with_suffix("")
EXPECTED = 32 + 85 + 170
# The module under test stays unmodified. Reuse its byte buffer host defaults
# for unused effects and expose two controls that the CLI cannot set.
DRIVER = r'''pub mod diagnostic;
pub mod ir;
pub mod ir_text;
pub mod runtime_memory;
pub mod interpreter;
use std::cell::Cell;

struct Probe { remaining: Cell<usize>, ceiling: usize, bytes: Vec<u8> }
impl interpreter::Host for Probe {
    fn stack_bytes(&self) -> usize { self.ceiling }
    fn interrupted(&self) -> bool {
        let n = self.remaining.get();
        if n == 0usize { return true; }
        self.remaining.set(n - 1usize);
        false
    }
    // HOST DEFAULTS
}
fn check(name: &str, text: &str, leaf: bool, out: &mut Stdout) {
    let mut program = ir_text::read(text).unwrap();
    if name == "unknown" { program.functions[1].locals[1].ty = 99usize; }
    if name == "width" {
        program.functions[1].locals[1].ty = 2usize;
        program.types[2].kind = ir::TypeKind::Int { bits: 13, signed: true };
    }
    let cases = if leaf { 17usize } else { 4usize };
    let limits = [287usize, 288usize, 351usize, 352usize];
    for i in 0usize..cases {
        let budget = if leaf && i < 16usize { i } else { 5000usize };
        let ceiling = if leaf { 4096usize } else { limits[i] };
        let mut host = Probe { remaining: Cell::new(budget), ceiling, bytes: Vec::new() };
        let result = match interpreter::run(&program, 0usize, &[], &mut host) {
            Ok(r) => match r.value {
                interpreter::Scalar::Int { value, bits, signed } =>
                    format!("peak {} {} integer {value} {bits} {signed}", r.peak_frames, r.peak_cells),
                _ => panic!("expected integer"),
            },
            Err(e) => format!("{} {} {} {} {}", e.code(), e.function, e.file, e.line, e.message),
        };
        assert!(host.bytes.is_empty());
        let polls = budget - host.remaining.get();
        out.write(format!("{name} {ceiling} {budget} {polls} {result}\n").as_bytes());
    }
}
pub fn main(mut out: Stdout) {
    // CASES
}
'''


def prepare(work):
    frame = (FIXTURES / "frame.vvair").read_text()
    drop = (FIXTURES / "drop.vvair").read_text()
    custom = drop.replace('fn "probe"', 'destructor 3 1\nfn "probe"') + '''fn "bad" 1 0
local "arg" 8 let
local "result" 0 let
@71 trap "custom-drop"
@72 drop 0
@73 unit 1
@74 return 1
endfn
'''
    frames = {
        "wide": frame,
        "narrow": frame.replace("@3 array 2 0 1", "@3 drop 0\n@3 drop 1").replace("@7 drop 2\n", ""),
        "leak": frame.replace("@62 drop 0\n", ""),
        "escape": (FIXTURES / "escape.vvair").read_text(),
        "unknown": frame, "width": frame,
        "arity": frame.replace('fn "pass" 1', 'fn "pass" 2'),
        "mismatch": frame.replace('local "value" 3', 'local "value" 4'),
    }
    drops = {
        "ready": drop, "held": drop.replace("@4 drop 1\n", ""),
        "repeat": drop.replace("@6 drop-if 0", "@6 drop 0"),
        "custom": custom, "undeclared": drop.replace("@5 drop 0", "@5 drop 6"),
    }
    local = drop[:drop.index("@2 borrow")] + "@3 read 2 copy 0\n@5 drop 0\n@7 return 2\nendfn\n"
    shared = drop.replace("@3 read 2 copy 1 deref", "@3 read 2 copy 0")
    exclusive = drop.replace('local "ref" 7', 'local "ref" 8').replace("borrow 1 shared", "borrow 1 mut")
    reads = {
        "local": local,
        "reuse": local.replace("@3 read", "@2 read 2 copy 0\n@2 drop 2\n@3 read"),
        "shared": shared,
        "exclusive": exclusive,
        "conflict": exclusive.replace("@3 read 2 copy 1 deref", "@3 read 2 copy 0"),
        "alias": local.replace("@3 read 2", "@3 read 0"),
        "occupied": local.replace("@3 read", "@2 int 2 8\n@3 read"),
        "moved": local.replace("@3 read", "@2 drop 0\n@3 read"),
        "type": local.replace('local "result" 3', 'local "result" 2').replace("@1 int 0 7\n", ""),
        "destination": local.replace("@3 read 2", "@3 read 9"),
    }
    calls = []
    for name, text in {**frames, **drops, **reads}.items():
        (work / f"{name}.vvair").write_text(text)
        leaf = "false" if name in frames else "true"
        calls.append(f'check("{name}", include_str!("{name}.vvair"), {leaf}, &mut out);')
    return DRIVER.replace("// CASES", "\n    ".join(calls))


def observe(compiler, root, timeout):
    with tempfile.TemporaryDirectory(dir="target") as directory:
        work = Path(directory)
        for name in ("diagnostic", "ir", "ir_text", "runtime_memory", "interpreter"):
            shutil.copy(root / "src" / f"{name}.vva", work)
        shutil.copytree(root / "src/interpreter", work / "interpreter")
        source = (work / "interpreter.vva").read_text()
        header = "impl Host for Vec<u8> {"
        first = source.index(header) + len(header)
        defaults = source[first:source.index("\n}", first)]
        defaults = defaults.replace("self.extend_from_slice", "self.bytes.extend_from_slice")
        (work / "main.vva").write_text(prepare(work).replace("// HOST DEFAULTS", defaults))
        exe = work / "probe"
        subprocess.run([compiler, "build", work / "main.vva", "--library-dir", compiler.parent / "library",
                        "--no-store", "--inline-limit", "64", "--grant", "out", "-o", exe],
                       check=True, timeout=timeout)
        raw = subprocess.check_output([exe], timeout=timeout)
        print(root, sha256(raw).hexdigest())
        return raw.decode().splitlines()


def validate(rows):
    if len(rows) != EXPECTED or len(set(rows)) != EXPECTED:
        raise SystemExit("expected 32 frame, 85 cleanup and 170 scalar read observations")
    # Detect accidental changes to the test inputs even when both trees agree.
    controls = {
        "wide 351 5000 5 R0008 1 0 61 stack exhausted",
        "wide 352 5000 24 peak 2 10 integer 42 64 true",
        "narrow 287 5000 8 R0008 1 0 61 stack exhausted",
        "narrow 288 5000 23 peak 2 8 integer 42 64 true",
        "ready 4096 5000 10 peak 1 4 integer 7 64 true",
        "custom 4096 5000 8 R0016 1 0 71 custom-drop",
        "undeclared 4096 5000 0 M_INVALID_IR 0 0 1 unknown authority cleanup local",
    }
    missing = controls.difference(rows)
    if missing:
        raise SystemExit(f"missing baseline observations {sorted(missing)}")
    # Exercise the scratch slot on both first use and reuse, then compare
    # errors on the same read line, including type mismatch before access.
    results = {}
    for row in rows:
        name, _, budget, _, outcome = row.split(maxsplit=4)
        if budget == "5000":
            results[name] = outcome
    for name in ("local", "reuse", "shared", "exclusive"):
        if results[name] != "peak 1 4 integer 7 64 true":
            raise SystemExit(f"{name} unexpected result {results[name]}")
    refusals = {
        "alias": "M_MISSING_DROP", "occupied": "M_MISSING_DROP",
        "moved": "M_USE_AFTER_MOVE", "conflict": "M_CONFLICTING_ACCESS",
        "type": "M_INVALID_IR", "destination": "M_INVALID_IR",
    }
    for name, code in refusals.items():
        if not results[name].startswith(f"{code} 0 0 3 "):
            raise SystemExit(f"{name} unexpected refusal {results[name]}")
    if not results["type"].endswith("read type differs"):
        raise SystemExit("type mismatch must precede the uninitialized read")
    for row in rows:
        name, _, budget, calls, outcome = row.split(maxsplit=4)
        if name == "ready" and int(budget) < 10:
            if budget != calls or not outcome.endswith("host interrupted"):
                raise SystemExit(f"unexpected interruption {row}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("baseline_root", type=Path)
    parser.add_argument("candidate_root", type=Path)
    parser.add_argument("--timeout", type=int, default=360, help="seconds per process")
    args = parser.parse_args()
    Path("target").mkdir(exist_ok=True)
    done = 0
    try:
        a, b = [observe(args.compiler.resolve(), tree, args.timeout)
                for tree in (args.baseline_root, args.candidate_root)]
        if a != b:
            raise SystemExit("\n".join(difflib.unified_diff(a, b, lineterm="")))
        validate(a)
        done = len(a)
    finally:
        print(f"expected={EXPECTED}", f"completed={done}", f"results={done}",
              "complete" if done == EXPECTED else "failed, see diagnostic")


if __name__ == "__main__":
    main()
