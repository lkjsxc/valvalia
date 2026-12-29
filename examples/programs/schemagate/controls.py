"""Compiler boundaries, separate from Schema Gate's runtime refusals."""
from pathlib import Path
import shutil
import subprocess


def rust_twin(source):
    body = source.replace("fn main()", "fn test_case()")
    if "use std::task;" in body:
        body = body.replace("use std::task;", "")
        body = body.replace("let (job, local) = task::spawn(|| 21usize, || 21usize);",
                            "std::thread::scope(|scope| { let job = scope.spawn(|| 21usize); let local=21usize;")
        body = body.replace("job.join()", "job.join().unwrap()")
        body = body.rstrip()[:-1] + "})\n}"
    return body + '\nfn main() { println!("{}", test_case()); }\n'


def controls(engine, tmp, v, flags):
    root = Path(__file__).resolve().parent
    shutil.copytree(root/"mistakes", tmp/"mistakes")
    diagnostics = {"local": "E0515", "reason": "lifetime may not live long enough", "lent": "E0506",
                   "option": "E0308", "moved": "E0382", "join": "E0382"}
    for name, diagnostic in diagnostics.items():
        for positive in (True, False):
            leaf = name + ("_ok" if positive else "")
            source = (tmp/"mistakes"/(leaf+".vva")).read_text()
            (tmp/"case.rs").write_text(rust_twin(source))
            result = subprocess.run(["rustc", "--edition=2021", "-Awarnings", "case.rs"],
                                    cwd=tmp, capture_output=True, text=True, timeout=15)
            if positive:
                assert result.returncode == 0, result.stderr
                wanted = source.splitlines()[0].split()[-1]
                assert subprocess.check_output([tmp/"case"], timeout=5).decode() == wanted+"\n"
            else:
                assert result.returncode != 0 and diagnostic in result.stderr, (name, result.stderr)
    result = subprocess.check_output([v, "test", "mistakes", *flags, "--jobs", "1", "--engine", engine],
                                     cwd=tmp, timeout=55, stderr=subprocess.STDOUT).decode()
    assert "12 cases, 12 route checks, 0 pending" in result, result
    print(engine, "and Rust compiler controls expected=12 completed=12 verified=12 missing=0 complete")
