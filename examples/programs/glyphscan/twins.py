"""Shared-source ownership controls. Replace one statement or expression per twin."""
from pathlib import Path
import subprocess

CASES = {
    "rows": ("""pub fn main() {
    let mut page = [0u8; 12];
    let a = &mut page[..8];
    let b = &mut page[4..];
    a[0] = 1;
    b[0] = 2;
}
""", "let a = &mut page[..8];\n    let b = &mut page[4..];",
             "let (a,b) = page.split_at_mut(8);", "E0499"),
    "evict": ("""struct Cache { masks: Vec<Vec<u8>> }
fn evict(c: &mut Cache) { c.masks.pop(); }
pub fn main() {
    let mut c = Cache { masks: vec![vec![1u8], vec![2u8]] };
    let mask = &c.masks[1];
    evict(&mut c);
    assert!(mask[0] == 2);
}
""", "evict(&mut c);\n    assert!(mask[0] == 2);",
             "assert!(mask[0] == 2);\n    evict(&mut c);", "E0502"),
    "iterator": ("""struct Glyph { points: Vec<u8> }
struct Edges<'a> { points: &'a [u8], pos: usize }
impl<'a> Iterator for Edges<'a> {
    type Item = u8;
    fn next(&mut self) -> Option<u8> {
        if self.pos == self.points.len() { return None; }
        self.pos += 1;
        Some(self.points[self.pos-1])
    }
}
fn edges(g: &Glyph) -> Edges<'_> { Edges { points: &g.points, pos: 0 } }
pub fn main() {
    let mut it = { let g = Glyph { points: vec![1u8] }; edges(&g) };
    assert!(it.next() == Some(1));
}
""", "let mut it = { let g = Glyph { points: vec![1u8] }; edges(&g) };",
             "let g = Glyph { points: vec![1u8] }; let mut it = edges(&g);", "E0597"),
    "sink": ("""struct Sink { bytes: Vec<u8> }
fn finish(s: Sink) -> usize { s.bytes.len() }
pub fn main() {
    let s = Sink { bytes: vec![1u8] };
    let n = finish(s);
    assert!(s.bytes.len() == n);
}
""", "s.bytes.len() == n", "n == 1", "E0382"),
    "units": ("""use std::ops::Add;
struct Dot(i32);
struct Factor(i32);
impl Add for Dot {
    type Output = Dot;
    fn add(self, b: Dot) -> Dot { Dot(self.0 + b.0) }
}
pub fn main() {
    let scale = Factor(65536);
    let pos = Dot(64) + scale;
    assert!(pos.0 == 128);
}
""", " + scale;", " + Dot(scale.0 / 1024);", "E0308"),
}


SITES = {
    "rows": "4:13: E_BORROW",
    "evict": "6:11: E_BORROW",
    "iterator": "13:18: E_BORROW",
    "sink": "6:13: E_MOVE",
    "units": "10:15: E_TYPE",
}


def controls(work, compiler, engine):
    folder = work / "twins"
    folder.mkdir(exist_ok=True)
    for name, (src, bad, good, rust_code) in CASES.items():
        assert src.count(bad) == 1
        for passes, text in [(False, src), (True, src.replace(bad, good))]:
            file = folder / (name + ("_ok" if passes else "_bad") + ".vva")
            site, _, code = SITES[name].split(":")
            outcome = "output" if passes else f"reject {code.strip()} {site}"
            file.write_text(text + "// expect: " + outcome + "\n")
            cmd = ["rustc", "--edition=2021", "--emit=metadata", "--out-dir", work, file]
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            if (p.returncode == 0) != passes or (not passes and rust_code not in p.stderr):
                raise ValueError(p.stderr)
    cmd = [compiler, "test", folder, "--jobs", "1", "--engine", engine]
    subprocess.run(cmd, timeout=25, check=True)
    print("complete 5/5 twins on both compilers")


if __name__ == "__main__":
    from check import WORK, COMPILER
    WORK.mkdir(parents=True, exist_ok=True)
    controls(WORK, COMPILER, "interpreter")
