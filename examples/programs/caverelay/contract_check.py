import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from season_check import SOURCE, compare, levels, trace


def spend_checks(here, target, compiler, emit, engine, timeout, invoke):
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        (root / "pack").write_text(SOURCE)
        # Exhaust an actual transfer sender, then try another transfer.
        start = levels()[44][2]
        final, expected = trace(start, [(7, 0)] * 4)
        assert final.robots[0].energy == 0 and expected[-2].startswith("T 7 0 2 ")
        compare(invoke(root, ["play 44 7777 0000", "play 44 c 0"]),
                expected + ["E play 2 order"])
        charge = root / "charge.vva"
        shutil.copyfile(here / charge.name, charge)
        source = root / "main.vva"
        twin = (here / "fixtures/spend.vva").read_text()

        def run(text, want, failure=""):
            source.write_text(text)
            proc = subprocess.run([compiler, "run", source, "--engine", engine, "--grant", "out"],
                                  capture_output=True, text=True, timeout=timeout)
            assert proc.stdout == want, proc
            if failure:
                assert proc.returncode != 0 and failure in proc.stderr, proc
                print(failure)
            else:
                assert not proc.returncode, proc

        run(twin, "0\n")
        source.write_text(twin.replace("(5, 5)", "(5, 6)"))
        proc = subprocess.run([compiler, "check", source], capture_output=True, text=True, timeout=timeout)
        site = "main.vva:3:31: E_CONTRACT cannot prove precondition of `charge::spend`: arg1 <= arg0"
        assert proc.returncode == 1 and site in proc.stderr and "charge.vva:1:1)" in proc.stderr, proc
        print(site)
        one = twin.replace("(5, 5)", "(5, 1)")
        run(one, "4\n")
        charge.write_text(charge.read_text().replace("    charge - cost\n", "    charge\n"))
        run(one, "", "charge.vva:2: R0010 postcondition failed")
