"""Run the same level witness against the working source and one scratch edit."""
from pathlib import Path
import shutil
import sys
import tempfile

from check import HERE, TARGET, command, compare
from oracle import inference_cases


def mutation(engine, tmp):
    mode, source, answer = next(inference_cases())
    data = mode + "\n" + source
    want = answer + "\n"
    compare(command(engine), data, want, "original")
    for file in HERE.glob("*.vva"):
        shutil.copyfile(file, tmp / file.name)
    path = tmp / "scheme.vva"
    guard = "arena.level(id) > depth"
    text = path.read_text()
    assert text.count(guard) == 1
    path.write_text(text.replace(guard, "true"))
    wrong = command(engine, tmp / "main.vva")
    try:
        compare(wrong, data, want, "overgeneralized")
    except AssertionError as exc:
        assert str(exc) == "overgeneralized"
    else:
        raise AssertionError("wrong program accepted by oracle")
    compare(wrong, data, "(a -> (b -> (c, d)))\n", "specific wrong result")
    print(f"complete {engine} 1/1 wrong version caught")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=TARGET) as directory:
        mutation(sys.argv[1], Path(directory))
