"""Replace only row-wide pairing, preserving the geometry and the oracle."""
from pathlib import Path
import shutil
from shapes import tube, obj
from oracle import filled, rings, describe


def challenge(tmp, run, program, main):
    input_text = "fill 0 1\n"+obj(tube())
    expected = "".join(filled(tube(), [0])) + ".\n"
    correct = run(program, input_text)
    assert correct == expected
    root = tmp / "mutant"
    root.mkdir()
    for source in main.parent.glob("*.vva"):
        shutil.copy(source, root)
    path = root/"fill.vva"
    body = path.read_text()
    start = body.index("    let mut hits", body.index("fn row("))
    stop = body.index("\n}", start)
    path.write_text(body[:start] + """    for ring in rings {
        let mut hits = Vec::new();
        collect(ring, j, &mut hits);
        pair(j, &hits, runs)?;
    }
    Ok(())""" + body[stop:])
    wrong = run([root/main.name if arg == main else arg for arg in program], input_text)
    prefix = "".join(describe(0, list(rings(tube(), 0))))
    assert wrong.startswith(prefix) and wrong != expected
    def row(text):
        return [line for line in text.splitlines() if line.startswith("span 4 ")]
    assert row(correct) == ["span 4 0 3", "span 4 7 10"]
    assert row(wrong) == ["span 4 0 10", "span 4 3 7"]
    assert wrong == prefix + "".join(
        f"span {j} 0 10\n" + (f"span {j} 3 7\n" if 3 <= j < 7 else "")
        for j in range(10)) + ".\n"
    print("tube z=1/2 y=9/2 contours match, accepted", row(correct), "rejected", row(wrong))
