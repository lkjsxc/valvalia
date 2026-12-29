"""Refusal and value pairs, with Rust's thread::scope as task::spawn."""
import subprocess
import re


ADAPTER = """
mod task {
    pub struct Done<T>(T);
    impl<T> Done<T> { pub fn join(self) -> T { self.0 } }
    pub fn spawn<T: Send, U, F: FnOnce() -> T + Send, G: FnOnce() -> U>(
        worker: F, local: G,
    ) -> (Done<T>, U) {
        std::thread::scope(|s| {
            let child = s.spawn(worker);
            let here = local();
            (Done(child.join().unwrap()), here)
        })
    }
}
"""

RUST_ERRORS = {"expired": "E0597", "edit": "E0502", "local": "E0515",
               "branch": "E0382", "joined": "E0382", "counter": "E0499"}


def rust_cases(here, work, run):
    for key, code in RUST_ERRORS.items():
        for passing in [True, False]:
            name = key + ("_ok" if passing else "")
            text = (here / "ownership" / (name + ".vva")).read_text()
            text = text.replace("use std::task;", ADAPTER).replace("fn main()", "fn example()")
            text += '\nfn main() { println!("{}", example()); }\n'
            source = work / (name + ".rs")
            source.write_text(text)
            binary = work / name
            cmd = ["rustc", "--edition=2021", "-Awarnings", source, "-o", binary]
            if passing:
                run(cmd)
                expected = text.splitlines()[0].split()[-1]
                assert run([binary]).decode().strip() == expected
            else:
                result = subprocess.run(cmd, capture_output=True, timeout=20)
                errors = result.stderr.decode()
                (work / f"{name}.err").write_text(errors)
                assert result.returncode == 1 and f"error[{code}]" in errors, errors


# Relative locations in the original fixtures. An unrelated diagnostic in a
# library (or in a different example) must never satisfy a negative control.
SITES = {"branch": (5, 26), "counter": (6, 65), "edit": (5, 5),
         "expired": (5, 5), "joined": (5, 21), "local": (3, 1)}


def suite(here, work, passing):
    # Each function is checked separately. Share the embedded library and
    # entry point to avoid loading them once per snippet.
    source = "use std::task;\n"
    checks, sites = [], set()
    path = work / ("twins.vva" if passing else "refusals.vva")
    for key in RUST_ERRORS:
        name = key + ("_ok" if passing else "")
        case = (here / "ownership" / f"{name}.vva").read_text()
        expected = case.splitlines()[0].split()[-1]
        if not passing:
            line, col = SITES[key]
            sites.add((source.count("\n") + line, col, expected))
        source += case.replace("use std::task;", "").replace("fn main()", f"fn test_{key}()")
        checks.append(f"test_{key}() == {expected if passing else 0}")
    source += "pub fn main() -> bool {\n    " + " &&\n    ".join(checks) + "\n}\n"
    path.write_text(source)
    return path, sites


def ownership(engine, here, work, compiler, flags, run):
    rust_cases(here, work, run)
    good, _ = suite(here, work, True)
    bad, wanted = suite(here, work, False)
    route = [*flags, "--engine", engine]
    assert run([compiler, "run", good, *route]) == b"true\n"
    result = subprocess.run([compiler, "run", bad, *route], capture_output=True, timeout=20)
    errors = result.stderr.decode()
    (work / f"refusals-{engine}.err").write_text(errors)
    pattern = rf"^{re.escape(str(bad))}:(\d+):(\d+): (E_\w+)"
    actual = {(int(line), int(col), code)
              for line, col, code in re.findall(pattern, errors, re.MULTILINE)
              if code != "E_BLOCKED"}
    assert result.returncode == 1 and not result.stdout and actual == wanted, errors
    print(f"{engine} and Rust matched six errors and six working twins")
