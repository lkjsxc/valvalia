"""Replace just the representative generator in a scratch source tree."""
import shutil


def mutation(here, work, engine, cmd, run, expected):
    sample = (here / "fixtures/exception.txt").read_bytes()
    scratch = work / "wrong"
    scratch.mkdir(exist_ok=True)
    for path in here.glob("*.vva"):
        shutil.copy(path, scratch)
    cover = scratch / "cover.vva"
    before, marker, _ = cover.read_text().partition("    let mut cover = empty();")
    assert marker and before.endswith("-> Vec<usize> {\n")
    cover.write_text(before + """    let mut points = Vec::new();
    for n in 0..60 {
        if n <= max { points.push(n); }
    }
    points
}
""")
    wrong = list(cmd)
    wrong[2] = scratch / "main.vva"
    got = run(wrong, sample)
    (work / f"mutant-{engine}").write_bytes(got)
    assert expected.startswith(b"fr K pass\n.\nfr K fail 61\n")
    assert expected.endswith(b"missing file 1\nextra item 1\n.\n")
    assert got == b"fr K pass\n.\n" * 2 and got != expected, got
    print(f"{engine} mutation caught at 61 only, both pass through 60")
