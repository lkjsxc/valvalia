"""Run exactly one cascade through the unchanged register oracle and a source mutant."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
from check import fixture, ROOT, HERE
from oracle import simulate

engine = sys.argv[1]
src = fixture("cascade.asm")
expected = simulate(src)
with tempfile.TemporaryDirectory(dir=ROOT / "target") as folder:
    scratch = Path(folder)
    for file in HERE.glob("*.vva"):
        (scratch / file.name).write_text(file.read_text())
    path = scratch / "assemble.vva"
    code = path.read_text()
    assert code.count("if !changed { break; }") == 1
    path.write_text(code.replace("if !changed { break; }", "if rounds == 1 { break; }"))
    for root in (HERE, scratch):
        cmd = [os.environ["VALVALIA_COMPILER"], "run", root / "main.vva", "--no-store",
               "--engine", engine, "--grant", "input", "--grant", "out"]
        output = subprocess.run(cmd, cwd=ROOT, text=True, input=f"asm {src}\nrun {src}\n",
                                stdout=subprocess.PIPE, check=True, timeout=120)
        line, actual = output.stdout.splitlines()
        rounds, payload = line.split()
        branch = bytes.fromhex(payload)[126:131]
        if root == HERE:
            assert rounds == "3" and branch == bytes.fromhex("e982000000")
            assert actual == expected
        else:
            assert rounds == "1" and branch[:2] == bytes.fromhex("eb82")
            wrong = expected.split()
            assert wrong[3] == "2"
            wrong[3] = "1"
            assert actual != expected and actual == " ".join(wrong)
        print(engine, rounds, branch.hex(), "expected", expected, "got", actual)
    print("complete 2/2, only RAX differs in the one-pass version")
