"""One source edit per rejected program. Generate all files in target."""
import os
from pathlib import Path
import subprocess

# name, good source, edit, valvalia diagnostic, Rust diagnostic
PAIRS = [
    ("local", """struct Segment { col: usize }
fn pick(map: &[Segment]) -> &Segment {
    let local = vec![Segment { col: 3 }];
    &map[0]
}
pub fn main() -> usize { pick(&[Segment { col: 3 }]).col }
""", ("&map[0]", "&local[0]"), "E_BORROW", "E0515"),
    ("grow", """struct Segment { col: usize }
pub fn main() -> usize {
    let mut line = vec![Segment { col: 3 }];
    let s = &line[0];
    let value = s.col;
    line.push(Segment { col: 4 });
    value
}
""", ("    value\n", "    s.col\n"), "E_BORROW", "E0502"),
    ("table", """fn labels(table: &[String]) -> Vec<&str> { vec![table[0].as_str()] }
pub fn main() -> usize {
    let table = vec![String::from("foo")];
    let result = labels(&table);
    let value = result[0].len();
    drop(table);
    value
}
""", ("    value\n", "    result[0].len()\n"), "E_BORROW", "E0505"),
    ("temporary", """fn decode() -> String { String::from("foo") }
pub fn main() -> usize {
    let s = decode();
    let mut names = Vec::new();
    names.push(s.as_str());
    names[0].len()
}
""", ("s.as_str()", "decode().as_str()"), "E_BORROW", "E0716"),
    ("chunk", """fn consume(chunk: Vec<u8>) -> usize { chunk.len() }
pub fn main() -> usize {
    let chunk = vec![1u8, 2, 3];
    let n = consume(chunk);
    n
}
""", ("    n\n", "    chunk.len()\n"), "E_MOVE", "E0382"),
    ("join", """pub fn main() -> usize {
    let (worker, local) = std::task::spawn(|| 2usize, || 1usize);
    worker.join() + local
}
""", ("worker.join() + local", "local"), "E_OBLIGATION", None),
]


SITES = {
    "local": ("2:1", "local conflicts"),
    "grow": ("6:5", "line conflicts"),
    "table": ("6:10", "table conflicts"),
    "temporary": ("2:5", "a temporary value conflicts"),
    "chunk": ("5:5", "chunk is uninitialized or moved"),
    "join": ("1:5", "cannot drop worker"),
}


def check(engine, work):
    compiler = Path(os.environ["VALVALIA_COMPILER"])
    folder = work / "ownership"
    folder.mkdir(exist_ok=True)
    for name, good, (before, after), diagnostic, rust_code in PAIRS:
        assert good.count(before) == 1
        for valid, body in [(True, good), (False, good.replace(before, after))]:
            src = folder / (name + ("_ok" if valid else "_bad") + ".vva")
            src.write_text(body)
            cmd = [compiler, "run", src, "--no-store", "--library-dir", compiler.parent / "library",
                   "--engine", engine]
            result = subprocess.run(cmd, text=True, capture_output=True, timeout=15)
            message = result.stderr + result.stdout
            print(engine, src.name, message.splitlines()[0], flush=True)
            if valid:
                assert result.returncode == 0 and result.stdout.strip() == "3", message
            else:
                site, reason = SITES[name]
                expected = f"{src.name}:{site}: {diagnostic} {reason}"
                assert result.returncode == 1 and expected in message.splitlines()[0], message
            if rust_code is not None:
                rs = src.with_suffix(".rs")
                exe = src.with_suffix("")
                rs.write_text(body.replace("pub fn main", "fn run") +
                              'fn main() { println!("{}", run()); }\n')
                rust = subprocess.run(["rustc", "--edition=2021", rs, "-o", exe],
                                      capture_output=True, timeout=15, text=True)
                if valid:
                    assert rust.returncode == 0, rust.stderr
                    assert subprocess.check_output([exe], timeout=5).strip() == b"3"
                else:
                    assert rust.returncode == 1 and rust_code in rust.stderr, rust.stderr
    print(f"PASS {engine} 6 refusal pairs, Rust 5 shared pairs")
