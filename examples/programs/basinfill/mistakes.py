"""Check the first diagnostic, then execute the working neighbor."""
import subprocess

# valvalia line, column, category, reason, rustc line, column, category, good result
PAIRS = {
    "directions": ("3:5", "E_TYPE", "array lengths", "3:10", "E0308", 4),
    "escape": ("1:1", "E_BORROW", "local conflicts", "3:5", "E0515", 7),
    "clear": ("4:5", "E_BORROW", "grid conflicts", "4:5", "E0502", 7),
    "overlap": ("8:18", "E_BORROW", "west.* conflicts", "8:18", "E0499", 4),
    "moved": ("5:12", "E_MOVE", "offers is uninitialized or moved", "5:12", "E0382", 4),
    "neighbor": ("2:5", "E_BORROW", "immutable place", "2:5", "E0594", 4),
}


def refused(argv, needle, reason):
    result = subprocess.run(argv, capture_output=True, timeout=90)
    first = result.stderr.decode().splitlines()[:1]
    assert result.returncode == 1 and not result.stdout, (argv, result)
    assert first and needle in first[0] and reason in first[0], (needle, reason, first)


def witness(path, directory):
    # Preserve all six disputed expressions. Replace only the entry ABI
    # and scoped task adapter. No rewriting above the failing statement.
    body = path.read_text().replace("fn main()", "fn sample()")
    if path.stem.startswith("neighbor"):
        body = body[:body.index("    let (job, other)")] + """    std::thread::scope(|scope| {
        let job = scope.spawn(|| compute(&shared));
        let other = 0usize;
        job.join().unwrap() + other
    })
}
"""
    source = directory / (path.stem + ".rs")
    source.write_text(body + 'fn main() { println!("{}",sample()); }\n')
    return source


def check(engine, compiler, flags, fixtures, tmp, call, same):
    for name, (site, code, reason, rsite, rcode, answer) in PAIRS.items():
        root = fixtures / "mistakes"
        executable = tmp / name
        for good in (False, True):
            path = root / (name + ("_ok" if good else "") + ".vva")
            v = [compiler, "run", path, *flags, "--engine", engine]
            r = ["rustc", "--edition=2021", "-Awarnings", "--error-format=short",
                 witness(path, tmp), "-o", executable]
            if good:
                expected = f"{answer}\n".encode()
                same(name, call(v), expected)
                call(r)
                same(name, call([executable]), expected)
            else:
                refused(v, f"{path.name}:{site}: {code} ", reason)
                refused(r, f"{path.stem}.rs:{rsite}: error[{rcode}]", "")
        print("pair", name, code, site, rcode, rsite, answer)
    print("mistakes complete 6/6 diagnostic pairs and 6/6 value pairs")
