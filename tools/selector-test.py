#!/usr/bin/env python3
"""The operand selector reads declarations only: changes that must be refused, and changes that must pass.

usage: selector-test.py COMPILER [PART...] [--jobs N]

Parts, independent of each other (all by default):
  doors    list every way to make or use the selector's sealed types and compare it with
           tests/selector/doors.txt; four new doors must change that list. Seconds.
  names    the recorded headers handed to `select`: refused while names are resolved.
  bodies   four changes that reach around the view, together in one copy of src: each has its refusal.
  host     a host write that `select` can reach, under `#[authority()]`: refused.
  allowed  another order inside `select` and one more site, with `#[authority()]` on `select`:
           this copy of src must check, so `select` reaches no host operation.
The last four check a copy of the compiler's source, which takes minutes. The last line is the record.
"""
import re, shutil, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SELECTOR = "src/elaborate/selector.vva"
SOLVER = "src/elaborate/definition_types/numeric_operators.vva"
EXPECTED = ROOT / "tests/selector/doors.txt"

SELECT = "    pub(super) fn select(&self, site: &Site) -> Choice {\n        let operation = site.operation();\n"
# The stored seed refuses the ceiling here, so the source goes without and the copies carry it.
CEILING = (SELECTOR, SELECT, "    #[authority()]\n" + SELECT)
MAKER = "    fn of(source: &'d a::Program, names: &'d Resolver<'d>, implementations: &'d ImplementationIndex, header: Header) -> Declared<'d> {\n"
LITERAL = "        Declared { source, names, implementations, header }\n"
FIELD = "    header: Header,\n}\n"
SITE = "    fn site(&self, operation: Operator, left: Variable, right: Variable, early: &Term) -> Site {\n"
STATED = "        for (target, stated, arguments) in &self.header.bounds {\n            if *stated != declaration { continue; }\n"

# One new door each: (what, old text, new text).
DOORS = [
    ("the record laundered into plain numbers", SELECT, SELECT.replace("site: &Site", "site: &Site, used: &[usize]")),
    ("a maker that takes a record", MAKER, MAKER.replace("header: Header", "header: Header, used: Vec<usize>")),
    ("a member that adds to the view", MAKER, "    pub(super) fn note(&mut self, header: Header) { self.header = header; }\n" + MAKER),
    ("a parameter of another type", MAKER, MAKER.replace("header: Header", "header: Vec<usize>")),
]
# (what, file, old text, new text, code, words of the refusal)
NAMES = [
    ("the recorded headers handed to select", SELECTOR, SELECT,
     SELECT.replace("site: &Site", "site: &Site, _used: &[super::definition_types::Recorded]"), "E_PRIVACY", "Recorded is private"),
]
BODIES = [
    # The fault of 3d24bee1 again: the selector reads what earlier uses recorded.
    ("select loops over the recorded headers", SELECTOR, SELECT,
     SELECT + "        for _used in &self.trait_headers { return Choice::Wait; }\n", "E_TYPE", "unknown field"),
    ("inference makes a second view", SOLVER, SITE,
     "    fn second(&self) { let _view = super::super::selector::Declared::of(self.source, self.names, self.implementations, self.stated((0usize, 0usize))); }\n" + SITE,
     "E_PRIVACY", "method of is private"),
    ("inference reads or writes a field of the view", SOLVER, SITE,
     "    fn reach(&self) { if let Some(declared) = self.declared { let _header = &declared.header; } }\n" + SITE,
     "E_PRIVACY", "header is private"),
    ("a cell in the view", SELECTOR, FIELD, "    header: Header,\n    used: std::cell::Cell<usize>,\n}\n", "E_TRAIT", "does not implement Sync"),
]
# Alone in its copy: the ceiling is compared only when every body below select is accepted.
HOST = [("select reaches a host write", SELECTOR, SELECT, SELECT + "        told(None);\n", "E_AUTHORITY", "select")]
HOST_SUPPORT = [CEILING, (SELECTOR, "enum Fit {", "fn told(out: Option<&mut Stdout>) { if let Some(out) = out { let _ = out.write(b\"x\"); } }\nenum Fit {")]
SUPPORT = [(SELECTOR, LITERAL, "        Declared { source, names, implementations, header, used: std::cell::Cell::new(0usize) }\n")]
ALLOWED = [
    CEILING,
    (SELECTOR, 'Literal::Float => "f64 f32"', 'Literal::Float => "f32 f64"'),
    (SELECTOR, STATED, "        for back in 1usize..self.header.bounds.len() + 1usize {\n            let (target, stated, arguments) = &self.header.bounds[self.header.bounds.len() - back];\n"
     "            if *stated != declaration { continue; }\n"),
    (SOLVER, SITE, "    fn elsewhere(&self, left: Variable, right: Variable) -> bool {\n        match self.declared {\n"
     "            Some(declared) => declared.select(&self.site(Operator::Index, left, right, &self.early(left))).ambiguous(),\n            None => false,\n        }\n    }\n" + SITE),
    (SOLVER, "        if operation.regional_rhs() { self.ambiguous_operators.remove(&id); }\n",
     "        if operation.regional_rhs() { self.ambiguous_operators.remove(&id); }\n        let _asked = self.elsewhere(left, right);\n"),
]

# What the signatures of the selector name, without the compiler behind it.
STUB = """mod generics { pub struct ImplementationIndex { pub n: usize } }
mod resolve { pub struct Resolver<'a> { pub source: &'a super::elaborate::a::Program } }
mod elaborate {
pub mod a {
    pub struct Program { pub n: usize }
    pub type TypeId = usize;
    pub type ExprId = usize;
    pub type DeclarationId = usize;
    #[derive(Clone, PartialEq, Eq)] pub enum CallableForm { Pointer }
    pub struct Path { pub n: usize }
    pub struct Diagnostic { pub n: usize }
    #[derive(Clone, Copy, PartialEq, Eq)] pub struct Span { pub n: usize }
}
pub type Result<T> = std::result::Result<T, a::Diagnostic>;
pub mod definition_types { pub struct DefinitionTypes { pub n: usize } }
pub mod const_arguments { #[derive(Clone, PartialEq, Eq)] pub enum Dimension { Function(usize) } }
pub mod numeric_operators { #[derive(Clone, Copy, PartialEq, Eq)] pub enum Operator { Add } }
pub mod selector {
%s
    fn listed<comptime T: type>() -> String {
        let mut text = String::new();
        comptime for op in T.operations() { text.push_str(op.signature); text.push_str("\\n"); }
        text
    }
    pub(super) fn doors() -> String {
        format!("Declared\\n{}Site\\n{}Choice\\n{}", listed::<Declared>(), listed::<Site>(), listed::<Choice>())
    }
}
pub fn text() -> String { selector::doors() }
}
fn main(mut out: Stdout) { let _ = out.write(elaborate::text().as_bytes()); }
"""


def once(text, old, new):
    if text.count(old) != 1:
        sys.exit(f"selector-test: {text.count(old)} places instead of 1 for this change, update it here:\n{old}")
    return text.replace(old, new)


def signatures(text):
    """The file with every function body emptied. A misread body does not compile, so this fails closed."""
    text = re.sub(r"^//!.*\n", "", text, flags=re.M)
    out, at = "", 0
    for found in iter(lambda: re.compile(r"\bfn \w+").search(text, at), None):
        brace = text.index("{", found.end())
        end, depth = brace, 0
        while True:
            depth += {"{": 1, "}": -1}.get(text[end], 0)
            end += 1
            if depth == 0:
                break
        out += text[at:brace] + '{ panic!("stub") }'
        at = end
    return out + text[at:]


def places():
    """Each change must still find its one place, before anything slow starts."""
    together = [[(SELECTOR, old, new)] for _, old, new in DOORS]
    together += [[change[1:4] for change in NAMES], [change[1:4] for change in BODIES] + SUPPORT,
                 [change[1:4] for change in HOST] + HOST_SUPPORT, ALLOWED]
    for edits in together:
        texts = {}
        for path, old, new in edits:
            texts[path] = once(texts.get(path) or (ROOT / path).read_text(), old, new)


def run(compiler, *arguments):
    done = subprocess.run([str(compiler), *map(str, arguments)], capture_output=True, text=True)
    return done.returncode, done.stdout, done.stderr


def refusals(output):
    return [line for line in output.splitlines() if re.search(r": E_", line) and "E_BLOCKED" not in line]


def doors(compiler, work, pool):
    source = (ROOT / SELECTOR).read_text()
    def listing(numbered):
        number, text = numbered
        path = work / f"doors{number}.vva"
        path.write_text(STUB % signatures(text))
        return run(compiler, "run", path, "--library-dir", ROOT / "library", "--engine", "interpreter", "--grant", "out")
    rows = list(pool.map(listing, enumerate([source] + [once(source, old, new) for _, old, new in DOORS])))
    code, actual, errors = rows[0]
    expected = EXPECTED.read_text()
    same = code == 0 and actual == expected
    results = [("the list of doors is the reviewed one", same, errors[:600])]
    if code == 0 and not same:
        old, new = expected.splitlines(), actual.splitlines()
        print("\n".join(["  - " + line for line in old if line not in new] + ["  + " + line for line in new if line not in old]))
    for (what, _, _), (code, listed, errors) in zip(DOORS, rows[1:]):
        results.append((what, code == 0 and listed != actual, errors[:600]))
    return results


def copy(work, name, edits):
    target = work / name
    # The compiler embeds its library; without it a check runs for half an hour and misses the refusals.
    for folder in ("src", "library"):
        shutil.copytree(ROOT / folder, target / folder)
    for path, old, new in edits:
        path = target / path
        path.write_text(once(path.read_text(), old, new))
    return target


def check(compiler, target, command=("check",)):
    # The authored paths stay relative, so that messages do not depend on the copy.
    done = subprocess.run([str(compiler), *command, "src/main.vva", "--library-dir", str(ROOT / "library"), "--no-store"],
                          cwd=target, capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr


def refused(compiler, work, name, changes, support, command=("check",)):
    code, output = check(compiler, copy(work, name, [change[1:4] for change in changes] + support), command)
    lines = refusals(output)
    results = []
    for what, _, _, _, wanted, words in changes:
        met = code == 1 and any(f": {wanted}" in line and words in line for line in lines)
        results.append((what, met, "" if met else f"rc={code}, no {wanted} {words}\n" + "\n".join(lines[:8])[:1500]))
    return results


def allowed(compiler, work):
    code, output = check(compiler, copy(work, "allowed", ALLOWED))
    return [("another order and one more site", code == 0, "" if code == 0 else "\n".join(refusals(output)[:8])[:1500] or output[-600:])]


def main():
    arguments = sys.argv[1:]
    jobs = 2
    if "--jobs" in arguments:
        at = arguments.index("--jobs")
        jobs = int(arguments[at + 1])
        del arguments[at:at + 2]
    counts = {"doors": 1 + len(DOORS), "names": len(NAMES), "bodies": len(BODIES), "host": len(HOST), "allowed": 1}
    if not arguments or any(part not in counts for part in arguments[1:]):
        sys.exit(__doc__)
    compiler = Path(arguments[0]).resolve()
    parts = arguments[1:] or list(counts)
    started = time.time()
    places()
    (ROOT / "target").mkdir(exist_ok=True)
    results = []
    with tempfile.TemporaryDirectory(prefix="selector-test.", dir=ROOT / "target") as work, ThreadPoolExecutor(jobs) as pool:
        work = Path(work)
        if "doors" in parts:
            results += doors(compiler, work, pool)
        waiting = []
        if "names" in parts:
            waiting.append(pool.submit(refused, compiler, work, "names", NAMES, []))
        if "bodies" in parts:
            # After a refused method body `check` replays every other item, for most of an hour here; `ir` refuses the same without that.
            waiting.append(pool.submit(refused, compiler, work, "bodies", BODIES, SUPPORT, ("ir", "-o", str(work / "bodies.vvair"))))
        if "host" in parts:
            waiting.append(pool.submit(refused, compiler, work, "host", HOST, HOST_SUPPORT))
        if "allowed" in parts:
            waiting.append(pool.submit(allowed, compiler, work))
        for item in waiting:
            results += item.result()
    failed = 0
    for what, met, detail in results:
        print(("ok    " if met else "FAIL  ") + what + ("" if met else "\n" + detail))
        failed += not met
    expected = sum(counts[part] for part in parts)
    state = "failed" if failed or len(results) != expected else "complete" if len(parts) == len(counts) else "partial"
    print(f"selector-test: {state}, parts {' '.join(parts)}, expected {expected}, completed {len(results)}, failed {failed}, {time.time() - started:.0f}s")
    sys.exit(1 if state == "failed" else 0)


main()
