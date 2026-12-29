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


def ownership(engine, here, work, compiler, flags, run):
    rust_cases(here, work, run)
    output = run([compiler, "test", here / "ownership", "--engine", engine,
                  "--jobs", "1", *flags]).decode()
    assert re.search(r"12 cases, 12 route checks, 0 pending", output), output
    print(f"{engine} and Rust matched six errors and six working twins")
