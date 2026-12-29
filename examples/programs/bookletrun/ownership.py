"""Each invalid example differs from a checked executable twin in one place."""
import re
import subprocess

TICKET = """linear struct Ticket { serial: usize }
impl Ticket {
    fn new() -> Self { Self { serial: 7 } }
    fn file(self) -> usize { let Ticket { serial } = self; serial }
}
"""

# Name, supporting declarations, body prefix, good expression, mistake,
# expected value, valvalia refusal, Rust refusal (None means Rust accepts).
CASES = [
    ("twice", TICKET, "let t = Ticket::new();",
     "t.file()", "t.file() + t.file()", 7, "E_MOVE", "E0382"),
    ("cancel", TICKET, "let t = Ticket::new();",
     "t.file()", "7usize", 7, "E_OBLIGATION", None),
    ("after_push", TICKET, """let mut tray = Vec::new();
    let t = Ticket::new();
    tray.push(t);
    let mut n = 0usize;
    while let Some(saved) = tray.pop() { n += saved.file(); }""",
     "n", "n + t.file()", 7, "E_MOVE", "E0382"),
    ("live_top", "", """let mut tray = vec![7usize];
    let top = &tray[0];""",
     "let n = *top; tray.push(9); n", "tray.push(9); *top", 7, "E_BORROW", "E0502"),
    ("batch", "fn deliver(backs: Vec<usize>) -> usize { backs.len() }\n",
     "let batch = vec![1usize, 2];",
     "deliver(batch)", "deliver(batch) + deliver(batch)", 2, "E_MOVE", "E0382"),
    ("section", """fn assign(a: &mut usize, b: &mut usize) -> usize {
    *a += 1;
    *b += 2;
    *a + *b
}
""", "let mut section = 1usize; let mut other = 1usize;",
     "assign(&mut section, &mut other)", "assign(&mut section, &mut section)",
     5, "E_BORROW", "E0499"),
]


def invoke(cmd):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)


def check(engine, compiler, flags, work):
    path = work / "ownership"
    path.mkdir(parents=True, exist_ok=True)
    count = 0
    for name, support, prefix, good, bad, value, vcode, rcode in CASES:
        for problem, body in [(False, good), (True, bad)]:
            base = path / (name + ("_bad" if problem else "_ok"))
            code = support + "fn main() -> usize {\n    " + prefix + "\n    " + body + "\n}\n"
            src = base.with_suffix(".vva")
            src.write_text(code)
            result = invoke([compiler, "run", src, *flags, "--engine", engine])
            msg = result.stderr.decode()
            if problem:
                line = code[:code.index(body)].count("\n") + 1
                if name == "cancel":
                    line = code[:code.index("fn main")].count("\n") + 1
                pattern = rf"{src.name}:{line}:[0-9]+: {vcode}\b"
                if result.returncode == 0 or result.stdout or not re.search(pattern, msg):
                    raise AssertionError((name, pattern, msg, result.stdout))
            elif result.returncode != 0 or result.stdout != f"{value}\n".encode():
                raise AssertionError((name, msg, result.stdout))
            rs = base.with_suffix(".rs")
            rust = code.replace("linear struct", "struct").replace("fn main()", "fn probe()")
            rs.write_text(rust + 'fn main() { println!("{}", probe()); }\n')
            result = invoke(["rustc", "--edition=2021", rs, "-o", base])
            if problem and rcode:
                assert result.returncode and rcode.encode() in result.stderr, result.stderr
            else:
                result.check_returncode()
                assert subprocess.check_output([base], timeout=5) == f"{value}\n".encode()
            count += 1
        print("ownership", name, vcode, rcode or "Rust accepts", flush=True)
    return count
