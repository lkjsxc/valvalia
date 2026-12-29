"""Each bad program has one source change from its runnable twin."""
import subprocess

CASES = {
    "lend": ("&mut right[0]", "&mut left[0]", "E_BORROW"),
    "grow": ("    *edge += 1;\n    runs.push(4);", "    runs.push(4);\n    *edge += 1;", "E_BORROW"),
    "emit": ("    result\n", "    result + group.emit()\n", "E_MOVE"),
    "abandon": ("        group.end();", "        // lost group", "E_OBLIGATION"),
    "move_map": ("group + group", "group + install(m)", "E_MOVE"),
    "workers": ("paint(r)", "paint(l)", "E_BORROW"),
}


def pair(here, case):
    good = (here / f"fixtures/{case}.vva").read_text()
    before, after, _ = CASES[case]
    assert good.count(before) == 1
    return good, good.replace(before, after)

SITES = {
    "lend": ("9:24", "left", "E0499"),
    "grow": ("4:5", "runs", "E0499"),
    "emit": ("9:14", "group", "E0382"),
    "abandon": ("10:9", "cannot drop group", None),
    "move_map": ("6:21", "m is uninitialized", "E0382"),
    "workers": ("8:40", "l.*", "E0499"),
}


def rust_source(source):
    source = source.replace("linear struct", "struct").replace("pub fn main()", "fn value()")
    if "par {" in source:
        for which in "lr":
            arms = "par { paint(l), paint(" + which + ") }"
            block = """std::thread::scope(|scope| {
        let first = scope.spawn(|| paint(l));
        let second = paint(STRIP);
        (first.join().unwrap(), second)
    })"""
            source = source.replace(arms, block.replace("STRIP", which))
    return source + '\nfn main() { println!("{}", value()); }\n'


def rust_twin(check, case, good, bad):
    expected = SITES[case][2]
    path = check.root / "mistake.rs"
    binary = check.root / "rust-twin"
    for source, code in [(good, None), (bad, expected)]:
        path.write_text(rust_source(source))
        result = subprocess.run(["rustc", "--edition=2021", "-Awarnings", path, "-o", binary],
                                capture_output=True, timeout=25)
        if code is None:
            if result.returncode or subprocess.check_output([binary], timeout=5) != b"6\n":
                raise AssertionError(result.stderr.decode())
        elif not result.returncode or f"error[{code}]" not in result.stderr.decode():
            raise AssertionError(result.stderr.decode())


def check_all(check, here, compiler, flags, call, same):
    for case, (_, _, code) in CASES.items():
        good, bad = pair(here, case)
        site, reason, rust = SITES[case]
        source = check.root / (case + ".vva")
        command = [compiler, "run", source, *flags, "--engine", check.engine]
        source.write_text(good)
        same(case + " twin", call(command), b"6\n")
        source.write_text(bad)
        failure = subprocess.run(command, capture_output=True, timeout=40)
        first = failure.stderr.decode().splitlines()[0] if failure.stderr else ""
        if (failure.returncode == 0 or failure.stdout or
                f"{case}.vva:{site}: {code} {reason}" not in first):
            raise AssertionError((case, failure.returncode, first))
        rust_twin(check, case, good, bad)
        print("twin", case, "6", site, code, "Rust", rust or "ordinary drop accepted")
        check.count += 2
