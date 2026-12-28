"""Verify the exact effect of deleting Algorithm D's add-back step."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import sys

from check import BASE, HERE, ROOT, WORK


def verify(engine):
    WORK.mkdir(parents=True, exist_ok=True)
    a, b = map(int, (HERE / "fixtures/correction.txt").read_text().split())
    q, r = divmod(a, b)
    expected = f"{q} {r}\n".encode()
    wrapped = f"{q+1} {(r-b) % BASE**3}\n".encode()
    data = f":divrem {a} {b}\n".encode()
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        scratch = Path(tmp)
        for path in HERE.glob("*.vva"):
            shutil.copy(path, scratch)
        path = scratch / "division.vva"
        source = path.read_text()
        assert source.count("if negative {") == 1
        for mutant in (False, True):
            if mutant:
                path.write_text(source.replace("if negative {", "if negative && false {"))
            cmd = [os.environ["VALVALIA_COMPILER"], "run", str(scratch / "main.vva"),
                   "--engine", engine, "--grant", "input", "--grant", "out"]
            output = subprocess.check_output(cmd, cwd=ROOT, input=data, timeout=45)
            match = output == expected
            print(engine, "mutant" if mutant else "control", output.decode().strip(),
                  "PASS" if match else "FAIL", "oracle", expected.decode().strip())
            if match == mutant or (mutant and output != wrapped):
                raise ValueError("control mismatch or wrong mutation effect")
    print(engine, "complete 2/2")


if __name__ == "__main__":
    verify(sys.argv[1])
