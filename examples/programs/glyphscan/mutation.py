"""Run an isolated hole through the ordinary mask function and one mutant."""
import sys
import fixtures
from check import HERE, ROOT, WORK, COMPILER, run

engine = sys.argv[1]
folder = WORK / "mutation"
folder.mkdir(parents=True, exist_ok=True)
for module in HERE.glob("*.vva"):
    (folder / module.name).write_bytes(module.read_bytes())
entry = folder / "main.vva"
entry.write_text(entry.read_text().split("pub fn main")[0] + """
pub fn main(mut input: Stdin, mut out: Stdout) {
    let data = input.read_to_end().unwrap();
    let face = font::read(&data).unwrap();
    let lines = outline::flatten(&face.glyphs[1]);
    out.write(&bitmap::mask(&lines, 5, 3).unwrap().pixels);
}
""")
expected = bytes(fixtures.cover())[24:42]
expected = b"".join(expected[i:i+5] for i in range(0, 18, 6))
source = folder / "scan.vva"
original = source.read_text()
assert original.count("sums[col] = next;") == 1
for mutant in [False, True]:
    if mutant:
        source.write_text(original.replace("sums[col] = next;", "sums[col] = next.clamp();"))
    actual = run([COMPILER, "run", entry.relative_to(ROOT), "--engine", engine,
                  "--grant", "input", "--grant", "out"], input=fixtures.font())
    delta = [(i,x,y) for i,(x,y) in enumerate(zip(expected,actual)) if x != y]
    print(engine, "mutant" if mutant else "original", delta)
    if len(actual) != 15 or delta != ([(i,0,255) for i in (6,7,8)] if mutant else []):
        raise ValueError("unexpected hole result")
print("complete 2/2")
