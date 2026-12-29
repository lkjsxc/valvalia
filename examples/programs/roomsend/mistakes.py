"""Pin the reason for each valvalia refusal and exercise the nearby passing program."""
from pathlib import Path
import subprocess

CASES = {
    "local": ("1:1: E_BORROW temporary conflicts with shared borrow", "E0515"),
    "grow": ("5:5: E_BORROW table conflicts with shared borrow held by taps", "E0502"),
    "expired": ("4:5: E_BORROW block conflicts with shared borrow held by view", "E0597"),
    "slot": ("4:13: E_BORROW ring[0] conflicts with exclusive borrow held by a", "E0499"),
    "publish": ("6:14: E_MOVE block is uninitialized or moved", "E0382"),
    "shared": ("8:46: E_BORROW left.* conflicts with exclusive borrow", "E0499"),
}
HERE = Path(__file__).resolve().parent / "mistakes"


def rust_source(source):
    # Keep all places, types, mutations and return values. Adapt the scalar
    # entry and the one valvalia-specific parallel expression.
    s = source.replace("fn main()", "fn observe()")
    if "par {" in s:
        start = s.index("par {")
        stop = s.index(" };", start)
        first, second = s[start+6:stop].split("), ")
        s = s[:start] + f"""std::thread::scope(|scope| {{
        let x = scope.spawn(|| {first}));
        let y = scope.spawn(|| {second});
        (x.join().unwrap(), y.join().unwrap())
    }})""" + s[stop+2:]
    return s + '\nfn main() { println!("{}", observe()); }\n'


def run(cmd):
    return subprocess.run(cmd, capture_output=True, timeout=30)


def rust(path, tmp, bad):
    src = tmp / "twin.rs"
    src.write_text(rust_source(path.read_text()))
    binary = tmp / "twin"
    result = run(["rustc", "--edition=2021", "-Awarnings", src, "-o", binary])
    if bad:
        assert result.returncode == 1 and f"error[{bad}]" in result.stderr.decode(), result.stderr
    else:
        result.check_returncode()
        test = run([binary])
        test.check_returncode()
        assert test.stdout == b"7\n", test


def verify(v, flags, engine, tmp):
    for name, (finding, code) in CASES.items():
        for bad in (True, False):
            path = HERE / (name + (".vva" if bad else "_ok.vva"))
            rust(path, tmp, code if bad else None)
            result = run([v, "run", path, *flags, "--engine", engine])
            if bad:
                first = result.stderr.decode().splitlines()[0] if result.stderr else ""
                assert result.returncode > 0 and not result.stdout, result
                assert f"{path.name}:{finding}" in first, first
            else:
                assert result.returncode == 0 and result.stdout == b"7\n", result
        print(engine, name, finding, code, "twin 7", flush=True)
    print(engine, "mistakes complete 6/6 pairs", flush=True)
