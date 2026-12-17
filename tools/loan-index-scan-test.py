#!/usr/bin/env python3
"""Compare the kernel's loan candidates with a scan of every stored loan.

Run separately from the gate. Each invocation builds once from the stored seed.

    python3 tools/loan-index-scan-test.py
    python3 tools/loan-index-scan-test.py --control carrier-kind
    python3 tools/loan-index-scan-test.py --control carrier-kind-no-scan
    python3 tools/loan-index-scan-test.py --control no-crossed

The root filter in formal/referent-cut assumes the index reflects the loans.
This checks the unions at exercised queries only. One bucket can mask another.
The scan trusts Loans.values, resolution and view_owner. The original ordered
loops still apply activity, projection and permission checks and issue errors.
"""

import argparse
import gzip
import shutil
import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
KERNEL = Path("src/check/kernel.vva")
CASES = Path("tests/conformance/loan_ancestry")
RETAINED = CASES / "origin_parameter_retained_crossed.vva"
RELEASED = CASES / "origin_parameter_released_crossed.vva"
ZOMBIE = CASES / "zombie_read.vva"

# A crossed storage shares the root of its path's source. Include it explicitly
# so the scan does not depend on source_origins keeping that root.
SCAN = """
fn scan_candidates(
    loans: &Loans, sources: &[SourceBound], parents: &[Parent],
    crossed: &[(SourceBound, SourceBound)], write: bool, view_owner: bool,
) -> BTreeSet<Place> {
    let mut roots = Vec::new();
    for source in sources { roots.push(source.origin.root.clone()); }
    for parent in parents {
        if parent.retired.is_none() { roots.push(Root::Local(parent.holder.local)); }
    }
    for (_, storage) in crossed { roots.push(storage.origin.root.clone()); }
    let mut expected = BTreeSet::new();
    for (holder, item) in &loans.values {
        if (write || item.mutable) && item.sources.iter().any(|s| roots.contains(&s.origin.root)) {
            expected.insert(holder.clone());
        }
        for link in &item.parents {
            if let Some(old) = &link.retired {
                if (write || old.mutable) && old.sources.iter().any(|s| roots.contains(&s.origin.root)) {
                    expected.insert(holder.clone());
                }
            } else if write && view_owner && sources.iter().any(|s| s.origin.root == Root::Local(link.holder.local)) {
                expected.insert(holder.clone());
            }
        }
    }
    expected
}
"""

# A trap names the compiler line, not the input. Give the two reads distinct
# assertion sites so an earlier mismatch or an unrelated trap fails the control.
READ_SITES = """
    if !write && scanned.len() == candidates.len() + 1 {
        if state.site == Some((13, 13)) && !resolved.crossed.is_empty() {
            assert!(candidates == scanned); // retained_crossed
        }
        if state.site == Some((9, 13)) {
            assert!(candidates == scanned); // zombie_read
        }
    }
"""


def replace_once(text, needle, replacement):
    if text.count(needle) != 1:
        raise SystemExit(f"kernel drift at {needle!r}")
    return text.replace(needle, replacement)


def instrument(text, control):
    if control in ("carrier-kind", "carrier-kind-no-scan"):
        text = replace_once(text, "self.index_sources(&holder, &old.sources, old.mutable);",
                            "self.index_sources(&holder, &old.sources, loan.mutable);")
        if control == "carrier-kind-no-scan":
            return text
    if control == "no-crossed":
        text = replace_once(text, "            || crossed_conflicts(loan, &parents, &resolved.crossed, write)\n", "")

    text = replace_once(text, "fn loan_use(", SCAN + "fn loan_use(")
    for var, check in [
        ("other", """    let no_parents: Vec<Parent> = Vec::new();
    let no_crossings: Vec<(SourceBound, SourceBound)> = Vec::new();
    let scanned = scan_candidates(&state.loans, &loan.sources, &no_parents, &no_crossings, mutable, false);
"""),
        ("loan", """    let scanned = scan_candidates(&state.loans, &resolved.sources, &parents,
                                  &resolved.crossed, write, view_owner);
""" + (READ_SITES if control == "carrier-kind" else "")),
    ]:
        anchor = f"    for holder in candidates {{\n        let {var} = state.loans.get(&holder).unwrap();"
        text = replace_once(text, anchor, check + "    assert!(candidates == scanned);\n" + anchor)
    return text


def build(work, control):
    for folder in ("src", "library"):
        shutil.copytree(ROOT / folder, work / folder)
    kernel = work / KERNEL
    kernel.write_text(instrument(kernel.read_text(), control))
    seed = work / "seed"
    with gzip.open(ROOT / "seed/velvalia.gz") as data, seed.open("wb") as out:
        shutil.copyfileobj(data, out)
    seed.chmod(0o700)
    compiler = work / "probe"
    subprocess.run([seed, "build", "src/main.vva", "--runtime-source", "library/runtime.vva",
                    "--inline-limit", "64", "--no-store", "-o", compiler], cwd=work, check=True)
    return compiler


def expect(compiler, *args, status=0, error=""):
    result = subprocess.run([compiler, *args, "--library-dir", "library", "--no-store"],
                            cwd=ROOT, capture_output=True, text=True)
    if (result.returncode, result.stdout, result.stderr) != (status, "", error):
        raise SystemExit(f"expected status {status} and stderr {error!r}, got {result!r}")


def run(work, control):
    compiler = build(work, control)
    if not control:
        subprocess.run(["bash", "tools/origin-rule-test.sh", compiler], cwd=ROOT, check=True)
        for source in (ZOMBIE, CASES / "shared_siblings.vva"):
            subprocess.run([compiler, "test", source, "--library-dir", "library", "--no-store"],
                           cwd=ROOT, check=True)
        print("ok loan index agrees with the scan")
        return

    expect(compiler, "check", RELEASED)
    print(f"ok {control} accepted {RELEASED.name}")
    if control == "carrier-kind":
        lines = (work / KERNEL).read_text().splitlines()
        for case, marker in [(RETAINED, "retained_crossed"), (ZOMBIE, "zombie_read")]:
            site = lines.index(f"            assert!(candidates == scanned); // {marker}") + 1
            error = f"{KERNEL}:{site}: R0005 assertion failed\n"
            expect(compiler, "check", case, status=1, error=error)
            print(f"ok {control} caught on {case.name} at {error.strip()}")
    else:
        # The crossed test runs after candidate selection. Only a verdict
        # comparison can catch its removal, even when the sets agree.
        expect(compiler, "check", RETAINED)
        error = (f"FAIL {RETAINED} interpreter: expected E_BORROW, checker accepted\n"
                 f"E_TEST {RETAINED}: 1 failures, 0 passed, 0 pending\n")
        expect(compiler, "test", RETAINED, "--engine", "interpreter", status=1, error=error)
        print(f"ok {control} caught by conformance on {RETAINED.name}: expected E_BORROW, checker accepted")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--control", choices=("carrier-kind", "carrier-kind-no-scan", "no-crossed"))
    args = parser.parse_args()
    target = ROOT / "target"
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="loan-index-scan.", dir=target) as name:
        run(Path(name), args.control)
