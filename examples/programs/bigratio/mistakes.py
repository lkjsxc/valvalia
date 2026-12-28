"""Single-edit borrow, move and conversion controls shared with Rust."""
import os
import subprocess

from speed import RUSTC, WORK

CASES = {
    "halves": ("""pub fn main() {
    let mut n = [1u32, 2, 3, 4];
    let (left, right) = n.split_at_mut(2);
    left[0] += right[0];
    assert!(left[0] == 4);
}
""", "let (left, right) = n.split_at_mut(2);",
        "let left = &mut n[..3];\n    let right = &mut n[2..];", "E0499"),
    "digits": ("""fn digits(n: &[u32]) -> impl Iterator<Item = &u32> + '_ {
    n.iter().rev()
}
pub fn main() {
    let n = vec![1u32, 2];
    let mut iter = digits(&n);
    assert!(iter.next() == Some(&2));
}
""", "let n = vec![1u32, 2];\n    let mut iter = digits(&n);",
        "let mut iter = { let n = vec![1u32, 2]; digits(&n) };", "E0597"),
    "moved": ("""use std::ops::Add;
struct N(Vec<u32>);
impl Add for N {
    type Output = N;
    fn add(self, b: N) -> N { N(vec![self.0[0] + b.0[0]]) }
}
pub fn main() {
    let a = N(vec![2]);
    let c = a + N(vec![3]);
    assert!(c.0[0] == 5);
}
""", "c.0[0] == 5", "a.0[0] == 2", "E0382"),
    "escape": ("""fn high(n: &[u32]) -> &u32 {
    let local = vec![42u32];
    &n[0]
}
pub fn main() { assert!(*high(&[42]) == 42); }
""", "&n[0]", "&local[0]", "E0515"),
    "width": ("""pub fn main() {
    let n = 42u64;
    let digit: u32 = u32::try_from(n).unwrap();
    assert!(digit == 42);
}
""", "u32::try_from(n).unwrap()", "u32::from(n)", "E0277"),
}


EXPECTED = {
    "halves": ":4:17: E_BORROW n conflicts with exclusive borrow",
    "digits": ":5:20: E_BORROW n conflicts with shared borrow",
    "moved": ":10:13: E_MOVE ",
    "escape": ":1:1: E_BORROW local conflicts with shared borrow",
    "width": ":3:22: E_TYPE unknown function u32::from",
}


def verify(cmd, errors):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    diagnostic = p.stdout+p.stderr
    if not errors and p.returncode == 0:
        return
    if errors and p.returncode == 1 and all(e in diagnostic for e in errors):
        return
    raise ValueError((cmd, errors, diagnostic))


def verdicts(engine):
    directory = WORK / "mistakes"
    directory.mkdir(parents=True, exist_ok=True)
    compiler = os.environ["VALVALIA_COMPILER"]
    for valid in [True, False]:
        modules = []
        errors = []
        for name, (source, old, new, rust_code) in CASES.items():
            assert source.count(old) == 1
            path = directory / (name + ("_ok" if valid else "_bad") + ".vva")
            path.write_text(source if valid else source.replace(old, new))
            exe = directory / "case"
            rust = [RUSTC, "--edition=2021", str(path), "-o", str(exe)]
            verify(rust, [] if valid else [f"error[{rust_code}]"])
            if valid:
                verify([str(exe)], [])
            elif name == "width":
                # A type error can block the subsequent borrow analysis.
                verify([compiler, "check", str(path)], [path.name+EXPECTED[name]])
                continue
            else:
                errors.append(path.name+EXPECTED[name])
            modules.append(path.stem)
        # One driver shares the library load. Require every individual
        # diagnostic at its source module, even when another case fails.
        driver = directory / ("valid.vva" if valid else "invalid.vva")
        driver.write_text("".join(f"mod {m};\n" for m in modules)
                          + "pub fn main() {\n"
                          + "".join(f"    {m}::main();\n" for m in modules)
                          + "}\n")
        args = ["run", str(driver), "--engine", engine] if valid else ["check", str(driver)]
        verify([compiler, *args], errors)
    print(engine, "complete 5/5 Rust and valvalia pairs", flush=True)


if __name__ == "__main__":
    import sys
    verdicts(sys.argv[1])
