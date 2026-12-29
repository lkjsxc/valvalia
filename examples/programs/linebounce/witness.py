"""Mirror each checked ownership case with only the Rust boundary adapted."""
from pathlib import Path
import subprocess

EXPECTED = {
    "twice": "E0382", "early": None, "view": "E0502",
    "private": "E0616", "jobs": "E0382", "results": "E0382",
}

PAIR = """
struct Joined(usize);
impl Joined { fn join(self) -> usize { self.0 } }
fn pair<F: FnOnce() -> usize + Send, G: FnOnce() -> usize>(f: F, g: G) -> (Joined, usize) {
    std::thread::scope(|scope| {
        let handle = scope.spawn(f);
        let local = g();
        (Joined(handle.join().unwrap()), local)
    })
}
"""


def check_rust(root: Path, work: Path):
    completed = 0
    for case, code in EXPECTED.items():
        for suffix in ("", "_ok"):
            name = case + suffix
            source = (root / "mistakes" / (name + ".vva")).read_text()
            source = source.replace("linear struct", "struct").replace("sealed struct", "struct")
            source = source.replace("fn main()", "fn probe()")
            if case == "jobs":
                source = source.replace("std::task::spawn(", "pair(") + PAIR
            value = 0 if name == "early" else 2
            source += f"fn main() {{ assert_eq!(probe(), {value}); }}\n"
            rs = work / (name + ".rs")
            exe = work / name
            rs.write_text(source)
            p = subprocess.run(["rustc", "--edition=2021", rs, "-o", exe],
                               capture_output=True, timeout=15)
            if code and not suffix:
                assert p.returncode != 0 and f"error[{code}]".encode() in p.stderr, p.stderr
            else:
                assert p.returncode == 0, p.stderr
                subprocess.run([exe], check=True, timeout=5)
            completed += 1
    print("Rust ownership cases", completed, "/ 12 complete")
