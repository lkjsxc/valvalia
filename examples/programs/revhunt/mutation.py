"""Check one deliberate defect with a same-output control."""
import shutil


def check_skip(run, cmd, work, here, fixture):
    copy = work / "mutant"
    copy.mkdir(exist_ok=True)
    for source in here.glob("*.vva"):
        shutil.copyfile(source, copy / source.name)
    target = copy / "evidence.vva"
    text = target.read_text()
    assert text.count("Outcome::Skip => old,") == 1
    target.write_text(text.replace("Outcome::Skip => old,", "Outcome::Skip => old & !ancestors,"))
    bad = cmd.copy()
    bad[2] = copy / "main.vva"
    a, correct = fixture("skip")
    b, control = fixture("pass")
    got = run(bad, f"{a}\n{b}\n".encode())
    if correct == control or got != f"{control}\n{control}\n".encode():
        raise ValueError(f"unexpected mutant result {got!r}")
    print(f"mutant 2/2 skip expected {correct!r} observed {control!r}, pass unchanged")
