"""Run the same missing-middle fixture and oracle before and after a one-line deletion."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from check import HERE, ROOT, FIX, compare
from delivery import verify


def exercise(engine):
    script = (FIX / "07-gap.sw").read_text()
    expected = (FIX / "07-gap.txt").read_text()
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as tmp:
        folder = Path(tmp)
        for module in HERE.glob("*.vva"):
            shutil.copyfile(module, folder / module.name)
        receiver = folder / "receive.vva"
        text = receiver.read_text()
        guard = "            if segment.start != end { break; }\n"
        if text.count(guard) != 1:
            raise SystemExit("missing cumulative ACK guard")
        for mutant in (False, True):
            if mutant:
                receiver.write_text(text.replace(guard, ""))
            output = subprocess.check_output([
                os.environ["VALVALIA_COMPILER"], "run", folder / "main.vva",
                "--engine", engine, "--grant", "input", "--grant", "out"],
                text=True, input=script, timeout=45)
            try:
                verify(script, output)
                compare(engine, expected, output)
            except SystemExit as error:
                if (not mutant or "unordered delivery" not in str(error)
                        or not output.endswith("bytes A= B=4141414143434343\n")
                        or "retry " in output or "tx 3 B 3 4 18 9 " not in output):
                    raise
                print(engine, "highest-seen ACK 9, no retry, received AAAACCCC", error)
            else:
                if mutant:
                    raise SystemExit("mutant survived")
                print(engine, "correct ACK 1, retry, received AAAABBBBCCCC PASS")


if __name__ == "__main__":
    exercise(sys.argv[1])
