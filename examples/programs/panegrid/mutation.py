"""Run the same two-frame oracle against the original and a scratch copy."""
import shutil
import sys
import os
from check import HERE, WORK, run
from replay import verify

def main(engine):
    scratch = WORK / ("mutant-" + engine)
    scratch.mkdir(parents=True, exist_ok=True)
    for src in HERE.glob("*.vva"):
        shutil.copy(src, scratch)
    shutil.copytree(HERE/"fixtures", scratch/"fixtures", dirs_exist_ok=True)
    source = scratch/"dirty.vva"
    body = source.read_text()
    assert body.count("now != old") == 1
    source.write_text(body.replace("now != old", "((now ^ old) & !(255u64 << 48)) != 0"))
    data = (HERE/"fixtures/style.log").read_bytes()
    run(["rustc", "--edition=2021", HERE/"reference.rs", "-o", WORK/"reference"])
    expected = run([WORK/"reference"], data)
    for root in [HERE, scratch]:
        actual = run([os.environ["VALVALIA_COMPILER"], "run", root/"main.vva",
                      "--engine", engine, "--grant", "input", "--grant", "out"], data)
        if root == HERE:
            verify(data, actual)
            assert expected == actual
            print(engine, "original matches both frames")
        else:
            old = (1 << 56) + (1 << 48) + 65
            new = (1 << 56) + (2 << 48) + 65
            missing = f"R 0 0 1 {new}\n".encode()
            assert expected.count(missing) == 1 and actual == expected.replace(missing, b"")
            try:
                verify(data, actual)
            except AssertionError as e:
                assert str(e) == f"frame 2 cell 0 got {old} expected {new}"
                print(engine, "mutant rejected", e, "missing", missing.strip())
            else:
                raise AssertionError("style mutation survived")

if __name__ == "__main__":
    main(sys.argv[1])
