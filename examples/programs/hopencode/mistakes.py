"""Shared Rust/valvalia compile-time controls. Generate only under target."""
import os
import subprocess
from pathlib import Path

# A single substitution in the passing source produces each mistake.
CONTROLS = [
    ("grow", """fn main() {
    let mut code = vec![144u8, 195];
    let instruction = &code[..1];
    let byte = instruction[0];
    code.push(195);
}
""", "    let byte = instruction[0];\n    code.push(195);",
     "    code.push(195);\n    let byte = instruction[0];", "E0502", "E_BORROW"),
    ("labels", """fn main() {
    let mut labels = vec![0usize, 1];
    let first = &mut labels;
    first.push(2);
    let second = &mut labels;
    second.push(3);
}
""", "    first.push(2);\n    let second = &mut labels;",
     "    let second = &mut labels;\n    first.push(2);", "E0499", "E_BORROW"),
    ("width", Path(__file__).with_name("word.vva").read_text() + """fn main() {
    let literal = 37i32;
    let immediate = field(literal);
}
""", "37i32", "37i64", "E0308", "E_TYPE"),
    ("escape", """fn decode(input: &[u8]) -> &[u8] {
    let local = vec![195u8];
    &input[..1]
}
fn main() {
    let decoded = decode(&[195u8]);
}
""", "&input[..1]", "&local[..1]", "E0515", "E_BORROW"),
    ("move", """struct Program { code: Vec<u8> }
fn consume(program: Program) -> usize { program.code.len() }
fn main() {
    let p = Program { code: vec![195u8] };
    let length = p.code.len();
    let used = consume(p);
}
""", "    let length = p.code.len();\n    let used = consume(p);",
     "    let used = consume(p);\n    let length = p.code.len();", "E0382", "E_MOVE"),
]


def check(tmp):
    passed = 0
    for name, good, old, new, rust, valvalia in CONTROLS:
        assert good.count(old) == 1
        for bad, source in enumerate((good, good.replace(old, new))):
            path = Path(tmp) / f"{name}{bad}.vva"
            path.write_text(source)
            for cmd, expected in [
                (["rustc", "--edition=2021", "-Awarnings", "--emit=metadata",
                  "--out-dir", tmp, path], rust),
                ([os.environ["VALVALIA_COMPILER"], "check", path, "--no-store"], valvalia),
            ]:
                result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        text=True, timeout=45)
                if bad or result.returncode:
                    print(name, cmd[0].split("/")[-1], result.stdout.splitlines()[:1], flush=True)
                accepted = result.returncode == 0
                if accepted == bool(bad) or (bad and expected not in result.stdout):
                    raise AssertionError((name, bad, expected, result.stdout[:300]))
                else:
                    passed += 1
    print(f"compiler results {passed}/20")
