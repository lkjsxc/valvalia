"""Single-operation mutations and their passing twins, all on local synthetic data."""

import subprocess

# Each block contains exactly one marked line. A variant replaces that line.
FORMS = {
    "name": ("""
struct Map { name: String }
fn name() -> usize {
    let map = Map { name: String::from("parse") };
    let text = map.name.as_str();
    @
}
""", "let n = text.len(); drop(map); n",
      "drop(map); text.len()", "E0505"),

    "stack": ("""
fn stack() -> usize {
    let mut bytes = vec![1u8, 2u8];
    let stack = &bytes[..];
    @
}
""", "let n = stack.len(); bytes.push(3); n",
      "bytes.push(3); stack.len()", "E0502"),

    "claim": ("""
linear struct Claim { id: usize }
impl Claim {
    fn new() -> Claim { Claim { id: 7 } }
    fn settle(self) -> usize { let Claim { id } = self; id }
}
fn cancel(claim: Claim, remove: bool) -> usize {
    if remove {
        @
    }
    claim.settle()
}
fn claim() -> usize { cancel(Claim::new(), true) }
""", "return claim.settle();", "return 0;", None),

    "batch": ("""
struct Batch { stack: Vec<u8> }
fn deliver(b: Batch) -> usize { b.stack.len() }
fn batch() -> usize {
    let b = Batch { stack: vec![1u8, 2u8] };
    let first = deliver(b);
    @
}
""", "first", "first + deliver(b)", "E0382"),

    "edit": ("""
struct Range { name: String }
fn edit() -> usize {
    let mut range = Range { name: String::from("draw") };
    let name = range.name.as_str();
    @
}
""", 'let n = name.len(); range.name.push_str("_v2"); n',
      'range.name.push_str("_v2"); name.len()', "E0502"),

    "arms": ("""
fn take(queue: &mut Vec<usize>) -> usize { queue.pop().unwrap() }
fn arms() -> usize {
    let mut left = vec![1usize, 2usize];
    let mut right = vec![3usize];
    let (a, b) = par { take(&mut left), take(&mut @) };
    a + b
}
""", "right", "left", "E0499"),
}


# Match the offending expression and cause. A syntax error or trap would
# otherwise make a broken fixture look like an ownership rejection.
EXPECTED = {
    "name": "6:10: E_BORROW map conflicts with shared borrow held by text",
    "stack": "13:5: E_BORROW bytes conflicts with shared borrow held by stack",
    "claim": "24:9: E_OBLIGATION cannot drop claim: live must-consume obligation",
    "batch": "36:21: E_MOVE b is uninitialized or moved",
    "edit": "44:5: E_BORROW range.name conflicts with shared borrow held by name",
    "arms": "52:46: E_BORROW left conflicts with exclusive borrow",
}


def source(broken, rust):
    blocks = []
    for name, (template, good, bad, rust_code) in FORMS.items():
        if rust and rust_code is None:
            continue
        if rust and name == "arms":
            template = template.replace("par { take(&mut left), take(&mut @) }", """std::thread::scope(|scope| {
        let a = scope.spawn(|| take(&mut left));
        let b = scope.spawn(|| take(&mut @));
        (a.join().unwrap(), b.join().unwrap())
    })""")
        blocks.append(template.replace("@", bad if broken == name else good))
    if rust:
        blocks.append('fn main() { assert_eq!([name(), stack(), batch(), edit(), arms()], [5,2,2,4,5]); }')
    else:
        blocks.append('''pub fn main(mut out: Stdout) {
    out.write(format!("{} {} {} {} {} {}\\n", name(), stack(), claim(), batch(), edit(), arms()).as_bytes());
}''')
    return "\n".join(blocks) + "\n"


def invoke(command):
    return subprocess.run(command, capture_output=True, timeout=25)


def check(tmp, compiler, options, engine):
    val = tmp / "cases.vva"
    rust = tmp / "cases.rs"
    val.write_text(source(None, False))
    rust.write_text(source(None, True))
    command = [compiler, "run", val, *options, "--engine", engine, "--grant", "out"]
    good = invoke(command)
    if good.returncode or good.stdout != b"5 2 7 2 4 5\n":
        raise AssertionError((good.stdout, good.stderr.decode()))
    binary = tmp / "controls"
    subprocess.run(["rustc", "--edition=2024", rust, "-o", binary], check=True, timeout=20)
    subprocess.run([binary], check=True, timeout=5)
    for name, (_, _, _, code) in FORMS.items():
        val.write_text(source(name, False))
        bad = invoke([compiler, "check", val, *options])
        diagnostic = bad.stderr.decode()
        if bad.returncode != 1 or f"{val.name}:{EXPECTED[name]}" not in diagnostic:
            raise AssertionError((name, bad.returncode, diagnostic))
        if code is not None:
            rust.write_text(source(name, True))
            result = invoke(["rustc", "--edition=2024", rust, "--emit=metadata",
                             "-o", tmp / "refused.rmeta"])
            if result.returncode != 1 or f"error[{code}]" not in result.stderr.decode():
                raise AssertionError((name, result.stderr.decode()))
        print(name, EXPECTED[name], code or "valvalia only")
    print("ownership complete | 6/6 twins and refusals | Rust 5/5 shared")
